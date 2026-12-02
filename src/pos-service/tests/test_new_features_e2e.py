"""End to end on a real Postgres (DATABASE_URL; skipped when none answers), through the real API like tests/test_leave.py:
slip width follows the printer, the excise row on the bill, sales by hour of the day, and the assistant's propose -> Confirm flow."""
import os
import re
import uuid
from datetime import date
from decimal import Decimal

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text

API = "/api/v1"


def _client():
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    from app.main import app
    return TestClient(app)


def _pw(): return "Test-" + uuid.uuid4().hex[:12] + "!aZ9"


@pytest.fixture()
def shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    from app.services import thermal
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    monkeypatch.setattr(thermal.Slip, "COMPRESS", 0)  # drawn text readable in the PDF bytes
    r = c.post(f"{API}/auth/register-restaurant", json={"restaurant_name": "Roll Test", "country": "IN", "owner_email": f"e2e-{uuid.uuid4().hex[:8]}@example.in",
                                                       "owner_name": "Owner", "owner_password": _pw()})
    assert r.status_code == 201, r.text
    owner = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def user(role):
        email, pw = f"e2e-{role}-{uuid.uuid4().hex[:8]}@example.in", _pw()
        assert c.post(f"{API}/auth/users", headers=owner, json={"email": email, "full_name": role.title(), "password": pw, "role": role}).status_code == 201
        return {"Authorization": f"Bearer {c.post(f'{API}/auth/login', json={'email': email, 'password': pw}).json()['access_token']}"}

    cat = c.post(f"{API}/menu/categories", headers=owner, json={"name": "Mains", "sort_order": 0}).json()
    thali = c.post(f"{API}/menu/items", headers=owner, json={"category_id": cat["id"], "name": "Thali", "price": "199.00", "variants": []}).json()
    beer = c.post(f"{API}/menu/items", headers=owner, json={"category_id": cat["id"], "name": "Beer", "price": "600.00", "variants": [], "gst_rate_code": "state_tax"}).json()
    table = c.post(f"{API}/tables", headers=owner, json={"label": "T1", "seats": 4, "area": "indoor"}).json()
    order = c.post(f"{API}/orders", headers=owner, json={"client_uuid": str(uuid.uuid4()), "order_type": "indoor", "table_id": table["id"],
                                                         "lines": [{"item_id": thali["id"], "quantity": 1}, {"item_id": beer["id"], "quantity": 1}]}).json()
    assert c.post(f"{API}/orders/{order['id']}/kot", headers=owner).status_code == 201
    bill = c.post(f"{API}/orders/{order['id']}/bill", headers=owner, json={})
    assert bill.status_code == 201, bill.text
    return NS(c=c, owner=owner, manager=user("manager"), waiter=user("waiter"), bill=bill.json(), cat=cat, thali=thali, beer=beer)


class NS:
    def __init__(self, **kw): self.__dict__.update(kw)


def _rid(s) -> uuid.UUID:
    import jwt
    return uuid.UUID(jwt.decode(s.owner["Authorization"].split()[1], options={"verify_signature": False})["rid"])


def _media_width(pdf: bytes) -> float:
    return float(re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s", pdf).group(1))


def _printer(s, columns):
    r = s.c.post(f"{API}/print/printers", headers=s.owner, json={"name": f"P{columns}", "role": "counter", "connection": "system", "system_name": "USB-X", "columns": columns})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- slip width follows the printer
def test_bill_pdf_is_80mm_without_a_printer_and_58mm_with_a_32_column_printer(shop):
    s = shop
    pdf80 = s.c.get(f"{API}/bills/{s.bill['id']}/receipt.pdf", headers=s.owner)
    assert pdf80.status_code == 200 and _media_width(pdf80.content) == pytest.approx(226.8, abs=0.2)
    pr = _printer(s, 32)
    pdf58 = s.c.get(f"{API}/bills/{s.bill['id']}/receipt.pdf", headers=s.owner)
    assert _media_width(pdf58.content) == pytest.approx(164.4, abs=0.2)           # 58 mm, nothing was set anywhere
    assert s.c.patch(f"{API}/print/printers/{pr['id']}", headers=s.owner, json={"columns": 42}).status_code == 200
    assert _media_width(s.c.get(f"{API}/bills/{s.bill['id']}/receipt.pdf", headers=s.owner).content) == pytest.approx(226.8, abs=0.2)


def test_effective_width_in_restaurant_and_me_and_the_setting_rules(shop):
    s = shop
    assert s.c.get(f"{API}/restaurant", headers=s.owner).json()["slip_width_effective_mm"] == 80
    _printer(s, 32)
    assert s.c.get(f"{API}/restaurant", headers=s.owner).json()["slip_width_effective_mm"] == 58
    assert s.c.get(f"{API}/auth/me", headers=s.owner).json()["slip_width_mm"] == 58
    me = s.c.get(f"{API}/restaurant", headers=s.owner).json()
    body = {"name": me["name"], "trn": me["trn"], "address": me.get("address")}
    assert s.c.put(f"{API}/restaurant", headers=s.owner, json={**body, "slip_width_mm": 70}).status_code == 422
    assert s.c.put(f"{API}/restaurant", headers=s.manager, json={**body, "slip_width_mm": 58}).status_code == 403   # owner only
    ok = s.c.put(f"{API}/restaurant", headers=s.owner, json={**body, "slip_width_mm": 58})
    assert ok.status_code == 200 and ok.json()["slip_width_mm"] == 58


# ---------------------------------------------------------------- excise row on the bill
def test_without_the_gst_engine_an_alcohol_dish_has_no_excise_row_and_nothing_changes(shop):
    """The excise row belongs to GST-engine bills: a plain bill neither taxes differently nor prints the row."""
    s = shop
    assert s.bill["total"] == "799.00"                                            # 199 + 600, nothing added
    pdf = s.c.get(f"{API}/bills/{s.bill['id']}/receipt.pdf", headers=s.owner).content
    assert b"Excise" not in pdf
    from app.core.tenancy import tenant_session
    from app.models.core import Bill
    from app.services import gst
    with tenant_session(_rid(s)) as db:
        assert gst.state_tax_rows(db, db.get(Bill, uuid.UUID(s.bill["id"]))) == []
        db.rollback()


# ---------------------------------------------------------------- sales by hour of the day
def test_hour_of_day_report_matches_the_bill(shop):
    s = shop
    today = date.today().isoformat()
    r = s.c.get(f"{API}/reports/hourly-sales?from_date={today}&to_date={today}", headers=s.owner)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["hours"]) == 24 and body["days"] == 1
    busy = [h for h in body["hours"] if h["bills"]]
    assert len(busy) == 1 and busy[0]["gross_total"] == s.bill["total"] == body["totals"]["gross_total"]
    assert body["peak_hour"] == busy[0]["hour"] and body["totals"]["bills"] == 1
    assert s.c.get(f"{API}/reports/hourly-sales?from_date={today}&to_date={today}", headers=s.waiter).status_code == 403


# ---------------------------------------------------------------- the assistant: propose, then Confirm
class FakeLLM:
    """Plays the model: one scripted tool call, then a text answer. Records what the tools returned to it."""
    def __init__(self, name, args): self.name, self.args, self.seen = name, args, []
    def generate(self, system, contents, tools):
        last = contents[-1]["parts"][0]
        if "functionResponse" in last:
            self.seen.append(last["functionResponse"]["response"]["result"])
            return [{"text": "Prepared; waiting for your confirmation."}]
        return [{"functionCall": {"name": self.name, "args": self.args}}]


def _ask(s, name, args, who=None):
    from app.main import app
    from app.services import ai
    llm = FakeLLM(name, args)
    app.dependency_overrides[ai.get_llm] = lambda: llm
    try:
        r = s.c.post(f"{API}/ai/chat", headers=who or s.owner, json={"message": "do it"})
    finally:
        app.dependency_overrides.pop(ai.get_llm, None)
    assert r.status_code == 200, r.text
    return r.json(), llm


def _stock(s):
    return {i["name"]: i for i in s.c.get(f"{API}/inventory/items", headers=s.owner).json()}


def _make_chicken(s, grams="4200"):
    it = s.c.post(f"{API}/inventory/items", headers=s.owner, json={"name": "Chicken", "base_unit": "g"}).json()
    assert s.c.post(f"{API}/inventory/adjustments", headers=s.owner, json={"idempotency_key": str(uuid.uuid4()), "item_id": it["id"], "kind": "adjustment",
                                                                           "quantity": grams, "unit": "g", "reason": "opening stock"}).status_code == 201
    return it


def test_assistant_stock_proposal_changes_nothing_until_confirmed_and_applies_once(shop):
    s = shop
    _make_chicken(s)
    reply, llm = _ask(s, "propose_stock_change", {"item_name": "chicken", "direction": "add", "quantity": "10", "unit": "kg"})
    (prop,) = reply["proposals"]
    assert prop["kind"] == "stock_adjust" and "4200 g to 14200 g" in prop["summary"]
    assert llm.seen[0]["status"] == "needs_confirmation"
    assert Decimal_eq(_stock(s)["Chicken"]["balance"], 4200)                      # a proposal writes nothing
    ok = s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": prop["kind"], "payload": prop["payload"]})
    assert ok.status_code == 200 and ok.json()["status"] == "done", ok.text
    assert Decimal_eq(_stock(s)["Chicken"]["balance"], 14200)
    again = s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": prop["kind"], "payload": prop["payload"]})
    assert again.status_code == 409 and Decimal_eq(_stock(s)["Chicken"]["balance"], 14200)   # a second Confirm adds nothing


def Decimal_eq(a, b):
    from decimal import Decimal
    return Decimal(str(a)) == Decimal(str(b))


def test_assistant_wastage_and_remove_reduce_stock(shop):
    s = shop
    _make_chicken(s)
    for args, want in (({"direction": "wastage", "quantity": "1", "unit": "kg", "reason": "spoilt"}, 3200), ({"direction": "remove", "quantity": "200", "unit": "g"}, 3000)):
        (prop,) = _ask(s, "propose_stock_change", {"item_name": "Chicken", **args})[0]["proposals"]
        assert s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": prop["kind"], "payload": prop["payload"]}).status_code == 200
        assert Decimal_eq(_stock(s)["Chicken"]["balance"], want)


def test_assistant_asks_instead_of_guessing_names(shop):
    s = shop
    _make_chicken(s)
    reply, llm = _ask(s, "propose_stock_change", {"item_name": "Salmon", "direction": "add", "quantity": "1", "unit": "kg"})
    assert reply["proposals"] == [] and "no stock item" in llm.seen[0]["error"]


def test_assistant_recipe_new_stock_item_and_menu_changes(shop):
    s = shop
    _make_chicken(s)
    def confirm(prop): return s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": prop["kind"], "payload": prop["payload"]})
    (p,) = _ask(s, "propose_new_stock_item", {"name": "Mayo", "base_unit": "g", "reorder_level": "300"})[0]["proposals"]
    assert confirm(p).status_code == 200 and "Mayo" in _stock(s)
    (p,) = _ask(s, "propose_recipe", {"menu_item_name": "Thali", "ingredients": [{"item_name": "Chicken", "quantity": "150", "unit": "g"}, {"item_name": "Mayo", "quantity": "20", "unit": "g"}]})[0]["proposals"]
    assert confirm(p).status_code == 200
    rec = s.c.get(f"{API}/recipes", params={"menu_item_id": s.thali["id"]}, headers=s.owner).json()
    assert rec and len(rec[0]["ingredients"]) == 2
    (p,) = _ask(s, "propose_new_menu_item", {"name": "Egg Roll", "price": "70", "category_name": "mains", "food_type": "egg"})[0]["proposals"]
    assert confirm(p).status_code == 200
    items = {i["name"]: i for i in s.c.get(f"{API}/menu/items", headers=s.owner).json()}
    assert items["Egg Roll"]["price"] == "70.00" and items["Egg Roll"]["food_type"] == "egg"
    (p,) = _ask(s, "propose_price_change", {"item_name": "Thali", "new_price": "210"})[0]["proposals"]
    assert confirm(p).status_code == 200
    assert {i["name"]: i for i in s.c.get(f"{API}/menu/items", headers=s.owner).json()}["Thali"]["price"] == "210.00"
    (p,) = _ask(s, "propose_sold_out", {"item_name": "Thali", "sold_out": True})[0]["proposals"]
    assert confirm(p).status_code == 200
    assert {i["name"]: i for i in s.c.get(f"{API}/menu/items", headers=s.owner).json()}["Thali"]["sold_out"] is True


def test_confirm_needs_the_permission_of_the_change(shop):
    s = shop
    _make_chicken(s)
    (prop,) = _ask(s, "propose_stock_change", {"item_name": "Chicken", "direction": "add", "quantity": "1", "unit": "kg"})[0]["proposals"]
    # a waiter can neither be offered the tool nor use someone else's proposal
    r = s.c.post(f"{API}/ai/actions/confirm", headers=s.waiter, json={"kind": prop["kind"], "payload": prop["payload"]})
    assert r.status_code == 403 and Decimal_eq(_stock(s)["Chicken"]["balance"], 4200)
    bad = s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": "stock_adjust", "payload": {**prop["payload"], "item_id": str(uuid.uuid4())}})
    assert bad.status_code in (404, 422) and Decimal_eq(_stock(s)["Chicken"]["balance"], 4200)
    unknown = s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": "drop_table", "payload": {}})
    assert unknown.status_code == 422


# ---------------------------------------------------------------- GST engine ON: an alcohol line carries no GST
def _gstin(state="08", pan="ABCDE1234F"):
    """A syntactically valid GSTIN: state + PAN + entity 1 + Z + the mod-36 check character."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    body = f"{state}{pan}1Z"
    total = 0
    for i, ch in enumerate(body):
        v = chars.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return body + chars[(36 - total % 36) % 36]


def _bill_with_gst_engine(s, beer_code):
    me = s.c.get(f"{API}/restaurant", headers=s.owner).json()
    r = s.c.put(f"{API}/restaurant", headers=s.owner, json={"name": me["name"], "trn": _gstin(), "address": "1 Test Road"})
    assert r.status_code == 200, r.text
    r = s.c.put(f"{API}/restaurant/gst", headers=s.owner, json={"tax_mode": "gst_engine", "config": {
        "state_code": "08", "treatment": "restaurant_5_no_itc", "default_place_of_supply": "08", "state_tax_percent": "20"}})
    assert r.status_code == 200, r.text
    assert s.c.put(f"{API}/menu/items/{s.beer['id']}", headers=s.owner, json={"category_id": s.cat["id"], "name": "Beer", "price": "600.00",
                                                                             "gst_rate_code": beer_code}).status_code == 200
    table = s.c.post(f"{API}/tables", headers=s.owner, json={"label": "T2", "seats": 4, "area": "indoor"}).json()
    order = s.c.post(f"{API}/orders", headers=s.owner, json={"client_uuid": str(uuid.uuid4()), "order_type": "indoor", "table_id": table["id"],
                                                             "lines": [{"item_id": s.thali["id"], "quantity": 1}, {"item_id": s.beer["id"], "quantity": 1}]}).json()
    assert s.c.post(f"{API}/orders/{order['id']}/kot", headers=s.owner).status_code == 201
    b = s.c.post(f"{API}/orders/{order['id']}/bill", headers=s.owner, json={})
    assert b.status_code == 201, b.text
    return b.json()


def test_with_gst_on_an_alcohol_line_has_no_gst_and_the_bill_shows_the_excise_part(shop):
    s = shop
    b = _bill_with_gst_engine(s, "state_tax")
    print("STATE_TAX BILL", {k: b.get(k) for k in ("total", "subtotal", "tax_amount")}, [(l["description"], l.get("vat_amount"), l.get("net_amount"), l.get("tax_code")) for l in b["lines"]])
    assert Decimal_eq(b["total"], 799)                                           # prices include GST: the alcohol line changes the split, not the total
    pdf = s.c.get(f"{API}/bills/{b['id']}/receipt.pdf", headers=s.owner).content
    assert b"Excise 20% incl. on alcohol" in pdf and b"100.00" in pdf             # 600 * 20 / 120, as an information row
    lines = {l["description"]: l for l in b["lines"]}
    assert Decimal_eq(lines["Beer"]["vat_amount"] or 0, 0) and Decimal(str(lines["Thali"]["vat_amount"])) > 0
    assert Decimal_eq(b["tax_amount"], lines["Thali"]["vat_amount"])             # the only GST on the bill is the Thali's


def test_same_bill_with_a_plain_gst_5_beer_costs_more(shop):
    """Control: the same dish as an ordinary 5% item is taxed, so the state-tax code really is the thing that removes GST."""
    s = shop
    b = _bill_with_gst_engine(s, "gst_5")
    print("GST5 BILL", {k: b.get(k) for k in ("total", "subtotal", "tax_amount")})
    lines = {l["description"]: l for l in b["lines"]}
    assert Decimal(str(lines["Beer"]["vat_amount"])) > 0 and Decimal(str(b["tax_amount"])) > Decimal(str(lines["Thali"]["vat_amount"]))


# ---------------------------------------------------------------- assistant: hostile or repeated Confirms
def _stock_confirm(s, item_id, **over):
    payload = {"action_id": str(uuid.uuid4()), "idempotency_key": str(uuid.uuid4()), "item_id": item_id, "quantity": "1", "unit": "kg",
               "kind": "adjustment", "reason": "test", **over}
    return s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": "stock_adjust", "payload": payload})


def test_tampered_payloads_are_a_422_never_a_500(shop):
    s = shop
    it = _make_chicken(s)
    cat = s.cat["id"]
    def post(kind, payload): return s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": kind, "payload": {"action_id": str(uuid.uuid4()), **payload}})
    assert _stock_confirm(s, it["id"], quantity="NaN").status_code == 422
    assert _stock_confirm(s, it["id"], quantity="1" * 40).status_code == 422
    assert _stock_confirm(s, it["id"], unit="x" * 50).status_code == 422
    assert post("menu_price", {"item_id": s.thali["id"], "price": "1.234"}).status_code == 422
    assert post("menu_price", {"item_id": s.thali["id"], "price": "1234567890123"}).status_code == 422
    assert post("menu_item_create", {"category_id": cat, "name": "X", "price": "10", "food_type": "fish"}).status_code == 422
    assert post("menu_item_create", {"category_id": cat, "name": "X", "price": "-1"}).status_code == 422
    assert Decimal_eq(_stock(s)["Chicken"]["balance"], 4200)                       # none of them wrote anything


def test_replaying_the_same_idempotency_key_under_a_new_action_id_is_not_a_false_success(shop):
    s = shop
    it = _make_chicken(s)
    key = str(uuid.uuid4())
    assert _stock_confirm(s, it["id"], idempotency_key=key).status_code == 200
    replay = _stock_confirm(s, it["id"], idempotency_key=key)                    # a fresh action_id, the same stock posting
    assert replay.status_code == 409 and Decimal_eq(_stock(s)["Chicken"]["balance"], 5200)


def test_two_confirms_of_one_recipe_at_the_same_time_write_once(shop):
    """A double click: both requests carry the same action_id. Exactly one applies, the other is a 409; one recipe version exists."""
    import threading
    s = shop
    _make_chicken(s)
    (prop,) = _ask(s, "propose_recipe", {"menu_item_name": "Thali", "ingredients": [{"item_name": "Chicken", "quantity": "100", "unit": "g"}]})[0]["proposals"]
    codes, gate = [], threading.Barrier(2)
    def go():
        gate.wait()
        codes.append(s.c.post(f"{API}/ai/actions/confirm", headers=s.owner, json={"kind": prop["kind"], "payload": prop["payload"]}).status_code)
    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(codes) == [200, 409], codes
    hist = s.c.get(f"{API}/recipes/{s.thali['id']}/history", headers=s.owner).json()
    assert len(hist) == 1
