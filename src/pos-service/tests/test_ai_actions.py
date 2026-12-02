"""AI assistant actions: proposals never write, names must be unambiguous, Confirm needs the change's own permission and applies once."""
import os

os.environ.setdefault("ENV", "development")

import uuid
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from fastapi import HTTPException

from app.models.core import AuditLog, Category, InventoryItem, MenuItem, Recipe
from app.services import ai
from app.services import ai_actions as A


def _item(name, base="g", bal="4200"): return NS(id=uuid.uuid4(), name=name, base_unit=base, balance=D(bal), is_active=True)
def _dish(name, price="100.00", cat=None): return NS(id=uuid.uuid4(), name=name, price=D(price), category_id=cat or uuid.uuid4(), is_active=True)
def _cat(name): return NS(id=uuid.uuid4(), name=name)


class Db:
    def __init__(self, items=(), dishes=(), cats=(), recipe=False, applied=False):
        self.m = {InventoryItem: list(items), MenuItem: list(dishes), Category: list(cats)}
        self.recipe, self.applied, self.commits = recipe, applied, 0
    def scalars(self, q): return iter(self.m[q.column_descriptions[0]["entity"]])
    def scalar(self, q):
        ent = q.column_descriptions[0]["entity"]
        return (uuid.uuid4() if self.recipe else None) if ent is Recipe else (uuid.uuid4() if self.applied else None) if ent is AuditLog else None
    def commit(self): self.commits += 1


def P(*perms): return NS(restaurant_id="r1", user_id=uuid.uuid4(), can=lambda x: x in perms)


# ---------------------------------------------------------------- names
def test_pick_exact_partial_ambiguous_missing():
    rows = [_item("Chicken"), _item("Chicken Breast"), _item("Paneer")]
    assert A.pick(rows, "chicken", "stock item").name == "Chicken"           # exact wins over the longer name
    assert A.pick(rows, "pane", "stock item").name == "Paneer"               # unique partial
    with pytest.raises(A.ActionError, match="several"):
        A.pick([_item("Red Onion"), _item("White Onion")], "onion", "stock item")
    with pytest.raises(A.ActionError, match="no stock item"):
        A.pick(rows, "salmon", "stock item")


def test_partial_match_must_start_a_word():
    rows = [_item("Boiled Egg"), _item("Mustard Oil")]
    assert A.pick(rows, "oil", "stock item").name == "Mustard Oil"            # not "Boiled Egg", where oil sits inside a word
    with pytest.raises(A.ActionError, match="no stock item"):
        A.pick([_item("Boiled Egg")], "oil", "stock item")


# ---------------------------------------------------------------- stock
def test_add_stock_proposal_converts_units_and_shows_the_balance():
    chicken = _item("Chicken")
    r = A.run_propose(Db(items=[chicken]), P(), "propose_stock_change", {"item_name": "chicken", "direction": "add", "quantity": "10", "unit": "kg"})
    prop = r["proposal"]
    assert prop["kind"] == "stock_adjust" and "4200 g to 14200 g" in prop["summary"]
    pl = prop["payload"]
    assert (pl["item_id"], pl["quantity"], pl["unit"], pl["kind"]) == (str(chicken.id), "10", "kg", "adjustment")
    assert uuid.UUID(pl["action_id"]) and uuid.UUID(pl["idempotency_key"])
    assert "NOTHING has been changed" in r["note"]


def test_remove_and_wastage_are_negative_and_wastage_is_its_own_kind():
    db = Db(items=[_item("Chicken")])
    rem = A.run_propose(db, P(), "propose_stock_change", {"item_name": "Chicken", "direction": "remove", "quantity": "500", "unit": "g"})["proposal"]["payload"]
    waste = A.run_propose(db, P(), "propose_stock_change", {"item_name": "Chicken", "direction": "wastage", "quantity": "1", "unit": "kg", "reason": "spoilt"})["proposal"]["payload"]
    assert (rem["quantity"], rem["kind"]) == ("-500", "adjustment")
    assert (waste["quantity"], waste["kind"], waste["reason"]) == ("-1", "wastage", "spoilt")


@pytest.mark.parametrize("args, msg", [
    ({"item_name": "Chicken", "direction": "add", "quantity": "ten", "unit": "kg"}, "must be a number"),
    ({"item_name": "Chicken", "direction": "add", "quantity": "-5", "unit": "kg"}, "positive"),
    ({"item_name": "Chicken", "direction": "add", "quantity": "5", "unit": "bunch"}, "Unknown unit"),
    ({"item_name": "Chicken", "direction": "add", "quantity": "5", "unit": "l"}, "Cannot convert"),
    ({"item_name": "Chicken", "direction": "steal", "quantity": "5", "unit": "kg"}, "direction"),
    ({"item_name": "Salmon", "direction": "add", "quantity": "5", "unit": "kg"}, "no stock item"),
])
def test_bad_stock_proposals_return_an_error_for_the_model(args, msg):
    r = A.run_propose(Db(items=[_item("Chicken")]), P(), "propose_stock_change", args)
    assert "proposal" not in r and msg in r["error"]


def test_new_stock_item_rejects_duplicates_and_bad_units():
    db = Db(items=[_item("Chicken")])
    assert "already exists" in A.run_propose(db, P(), "propose_new_stock_item", {"name": "chicken", "base_unit": "g"})["error"]
    assert "base_unit" in A.run_propose(db, P(), "propose_new_stock_item", {"name": "Salt", "base_unit": "kg"})["error"]
    ok = A.run_propose(db, P(), "propose_new_stock_item", {"name": "Salt", "base_unit": "g", "reorder_level": "500"})["proposal"]
    assert ok["kind"] == "stock_item_create" and ok["payload"]["reorder_level"] == "500"


# ---------------------------------------------------------------- recipe
def test_recipe_proposal_and_its_errors():
    chicken, roll = _item("Chicken"), _item("Roll sheet", "pcs", "100")
    dish = _dish("Chicken Roll")
    db = Db(items=[chicken, roll], dishes=[dish])
    ok = A.run_propose(db, P(), "propose_recipe", {"menu_item_name": "Chicken Roll", "ingredients": [
        {"item_name": "Chicken", "quantity": "150", "unit": "g"}, {"item_name": "Roll sheet", "quantity": "1", "unit": "pcs"}]})["proposal"]
    assert ok["kind"] == "recipe_set" and ok["summary"].startswith("Set the recipe of Chicken Roll") and len(ok["payload"]["ingredients"]) == 2
    assert A.run_propose(Db(items=[chicken, roll], dishes=[dish], recipe=True), P(), "propose_recipe",
                         {"menu_item_name": "Chicken Roll", "ingredients": [{"item_name": "Chicken", "quantity": "1", "unit": "kg"}]})["proposal"]["summary"].startswith("Replace")
    miss = A.run_propose(db, P(), "propose_recipe", {"menu_item_name": "Chicken Roll", "ingredients": [{"item_name": "Mayo", "quantity": "10", "unit": "g"}]})
    assert "Add the missing stock items first" in miss["error"] and "Mayo" in miss["error"]
    dup = A.run_propose(db, P(), "propose_recipe", {"menu_item_name": "Chicken Roll", "ingredients": [
        {"item_name": "Chicken", "quantity": "1", "unit": "kg"}, {"item_name": "chicken", "quantity": "2", "unit": "kg"}]})
    assert "twice" in dup["error"]
    assert "Invalid arguments" in A.run_propose(db, P(), "propose_recipe", {"menu_item_name": "Chicken Roll", "ingredients": []})["error"]


# ---------------------------------------------------------------- menu
def test_menu_proposals():
    snacks = _cat("Snacks")
    roll = _dish("Paneer Roll", "90.00", snacks.id)
    db = Db(dishes=[roll], cats=[snacks])
    new = A.run_propose(db, P(), "propose_new_menu_item", {"name": "Egg Roll", "price": "70", "category_name": "snacks", "food_type": "egg"})["proposal"]
    assert new["kind"] == "menu_item_create" and new["payload"]["category_id"] == str(snacks.id) and new["payload"]["food_type"] == "egg"
    assert "already exists" in A.run_propose(db, P(), "propose_new_menu_item", {"name": "paneer roll", "price": "90", "category_name": "Snacks"})["error"]
    assert "2 decimals" in A.run_propose(db, P(), "propose_new_menu_item", {"name": "X", "price": "9.999", "category_name": "Snacks"})["error"]
    price = A.run_propose(db, P(), "propose_price_change", {"item_name": "Paneer Roll", "new_price": "100"})["proposal"]
    assert "from 90 to 100" in price["summary"]
    assert "already priced" in A.run_propose(db, P(), "propose_price_change", {"item_name": "Paneer Roll", "new_price": "90"})["error"]
    so = A.run_propose(db, P(), "propose_sold_out", {"item_name": "Paneer Roll", "sold_out": True})["proposal"]
    assert so["payload"]["sold_out"] is True


# ---------------------------------------------------------------- tools offered to the model
def test_proposal_tools_are_offered_only_with_their_permission():
    names = lambda p: {d["name"] for d in ai.declarations(p)[0]["functionDeclarations"]}
    assert not {n for n in names(P("reports.view")) if n.startswith("propose_")}
    assert {n for n in names(P("inventory.manage")) if n.startswith("propose_")} == {"propose_stock_change", "propose_new_stock_item", "propose_recipe"}
    assert {n for n in names(P("menu.manage")) if n.startswith("propose_")} == {"propose_new_menu_item", "propose_price_change"}
    assert {n for n in names(P("menu.sold_out")) if n.startswith("propose_")} == {"propose_sold_out"}
    assert ai.tool_permitted(P("menu.manage"), "propose_recipe") is False   # a model calling a tool it was not offered is refused


# ---------------------------------------------------------------- confirm
def _payload(kind="menu_sold_out", **extra): return {"action_id": str(uuid.uuid4()), "item_id": str(uuid.uuid4()), "sold_out": True, **extra}


@pytest.fixture
def applied(monkeypatch):
    import contextlib
    monkeypatch.setattr(A, "_action_lock", lambda _id: contextlib.nullcontext())   # the advisory lock needs a real database
    calls = []
    monkeypatch.setattr(A.audit, "record", lambda *a, **k: calls.append(a))
    monkeypatch.setitem(A.KINDS, "menu_sold_out", (A.KINDS["menu_sold_out"][0], A.KINDS["menu_sold_out"][1], lambda db, p, d: calls.append(("apply", d)) or "ok"))
    return calls


def test_confirm_applies_once_with_the_changes_own_permission(applied):
    db, pl = Db(), _payload()
    assert A.confirm(db, P("menu.sold_out"), "menu_sold_out", pl) == {"status": "done", "message": "ok"}
    assert applied[0][0] == "apply" and str(applied[0][1].action_id) == pl["action_id"]   # the change first ...
    assert applied[1][2] == "ai.action.confirm" and str(applied[1][4]) == pl["action_id"]  # ... then the record that makes a repeat a 409
    assert db.commits == 1


def test_confirm_refuses_without_permission_unknown_kind_bad_payload_and_repeat(applied):
    with pytest.raises(HTTPException) as e:
        A.confirm(Db(), P("reports.view"), "menu_sold_out", _payload())
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        A.confirm(Db(), P("menu.sold_out"), "drop_database", {})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        A.confirm(Db(), P("menu.sold_out"), "menu_sold_out", {"item_id": "not-a-uuid"})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        A.confirm(Db(applied=True), P("menu.sold_out"), "menu_sold_out", _payload())
    assert e.value.status_code == 409
    assert not [c for c in applied if c[0] == "apply"]  # none of the refusals wrote anything


def test_every_proposal_kind_can_be_confirmed_by_its_payload():
    """A payload from a proposal must pass the confirm-side validation of its kind (the two halves stay in step)."""
    chicken, roll, snacks = _item("Chicken"), _item("Roll sheet", "pcs", "100"), _cat("Snacks")
    dish = _dish("Chicken Roll", "120.00", snacks.id)
    db = Db(items=[chicken, roll], dishes=[dish], cats=[snacks])
    made = [
        A.run_propose(db, P(), "propose_stock_change", {"item_name": "Chicken", "direction": "add", "quantity": "2", "unit": "kg"}),
        A.run_propose(db, P(), "propose_new_stock_item", {"name": "Salt", "base_unit": "g"}),
        A.run_propose(db, P(), "propose_recipe", {"menu_item_name": "Chicken Roll", "ingredients": [{"item_name": "Chicken", "quantity": "150", "unit": "g"}]}),
        A.run_propose(db, P(), "propose_new_menu_item", {"name": "Egg Roll", "price": "70", "category_name": "Snacks"}),
        A.run_propose(db, P(), "propose_price_change", {"item_name": "Chicken Roll", "new_price": "130"}),
        A.run_propose(db, P(), "propose_sold_out", {"item_name": "Chicken Roll", "sold_out": False}),
    ]
    assert {m["proposal"]["kind"] for m in made} == set(A.KINDS)
    for m in made:
        prop = m["proposal"]
        A.KINDS[prop["kind"]][1].model_validate(prop["payload"])
