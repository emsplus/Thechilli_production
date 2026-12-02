"""AI assistant actions on stock, recipes and the menu.

The assistant never writes data. It may call the `propose_*` tools below: they resolve names to ids, validate everything and
return a PROPOSAL {kind, summary, payload}. The web app shows the summary with Confirm / Dismiss. Only `confirm()` (POST
/ai/actions/confirm, pressed by the user) writes, through the same services as the normal screens, with the caller's own
permission (the same one the REST endpoint needs) and an `action_id` so a repeated Confirm applies once.

Name matching is strict on purpose: an exact name wins, otherwise a UNIQUE partial match; anything ambiguous or unknown comes back
as an error listing the candidates, so the assistant asks the user instead of guessing.
"""
import re
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from typing import Any, NamedTuple

from fastapi import HTTPException
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.permissions import P
from app.models.core import (
    AuditLog,
    Category,
    InventoryItem,
    MenuItem,
    MovementType,
    Recipe,
)
from app.services import audit, units
from app.services import inventory as inv

CONFIRM_ACTION = "ai.action.confirm"


class ActionError(Exception):
    """A proposal the assistant must not make as asked; the message goes back to the model (and on to the user)."""


# ---------------------------------------------------------------- tool arguments (what the model sends; numbers arrive as text)
class IngredientArg(BaseModel):
    item_name: str = Field(max_length=200, description="Name of the stock item (ingredient), as in the inventory")
    quantity: str = Field(description="Quantity per portion, a number, e.g. 150")
    unit: str = Field(max_length=20, description="Unit: g, kg, ml, l or pcs")


class StockChangeArgs(BaseModel):
    item_name: str = Field(max_length=200, description="Name of the stock item, as in the inventory")
    direction: str = Field(description="add (stock came in / correct upwards), remove (correct downwards) or wastage (spoilt, wasted)")
    quantity: str = Field(description="How much, a positive number, e.g. 10")
    unit: str = Field(max_length=20, description="Unit: g, kg, ml, l or pcs")
    reason: str | None = Field(default=None, max_length=300, description="Why (shown in the stock ledger); a short phrase")


class NewStockItemArgs(BaseModel):
    name: str = Field(max_length=200, description="Name of the new stock item")
    base_unit: str = Field(description="The unit stock is kept in: g, ml or pcs")
    reorder_level: str | None = Field(default=None, description="Low-stock level in the base unit, a number (optional)")


class RecipeArgs(BaseModel):
    menu_item_name: str = Field(max_length=200, description="Name of the menu dish the recipe is for")
    ingredients: list[IngredientArg] = Field(min_length=1, description="Every ingredient of ONE portion; this replaces the dish's current recipe")


class NewMenuItemArgs(BaseModel):
    name: str = Field(max_length=200, description="Name of the new dish")
    price: str = Field(description="Selling price in rupees, a number, e.g. 120")
    category_name: str = Field(max_length=100, description="Name of an existing menu category")
    food_type: str | None = Field(default=None, description="veg, non_veg or egg (optional)")


class PriceArgs(BaseModel):
    item_name: str = Field(max_length=200, description="Name of the menu dish")
    new_price: str = Field(description="The new selling price in rupees, a number")


class SoldOutArgs(BaseModel):
    item_name: str = Field(max_length=200, description="Name of the menu dish")
    sold_out: bool = Field(description="true = sold out for the rest of today, false = available again")


# ---------------------------------------------------------------- helpers
def _norm(s: str) -> str:
    return " ".join(str(s).casefold().split())


def pick(rows: list, name: str, label: str):
    """The one row named `name` (exact first, then a unique partial match); ActionError listing candidates otherwise."""
    key = _norm(name)
    if not key:
        raise ActionError(f"Which {label}?")
    exact = [r for r in rows if _norm(r.name) == key]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ActionError(f"More than one {label} is named '{name}'. Ask the user which one.")
    part = [r for r in rows if re.search(r"(?<!\w)" + re.escape(key), _norm(r.name))]  # at the start of a word: "oil" is not "Boiled Egg"
    if len(part) == 1:
        return part[0]
    if not part:
        raise ActionError(f"There is no {label} matching '{name}'.")
    raise ActionError(f"'{name}' matches several {label}s: " + ", ".join(sorted(r.name for r in part)[:8]) + ". Ask the user which one.")


def _num(text: str, what: str, positive: bool = True) -> Decimal:
    try:
        v = Decimal(str(text).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        raise ActionError(f"{what} must be a number, got '{text}'.")
    if not v.is_finite() or (positive and v <= 0):
        raise ActionError(f"{what} must be a positive number.")
    return v


def _unit(db, text: str) -> str:
    code = units.normalize_code(text)
    if code not in units.UNITS:
        raise ActionError(f"Unknown unit '{text}'. Use g, kg, ml, l or pcs.")
    return code


def _q(x: Decimal) -> str:
    return f"{x.normalize():f}" if x == x.to_integral() else f"{x:f}".rstrip("0").rstrip(".")


def _items(db: Session, p) -> list[InventoryItem]:
    return list(db.scalars(select(InventoryItem).where(InventoryItem.restaurant_id == p.restaurant_id, InventoryItem.is_active)))


def _dishes(db: Session, p) -> list[MenuItem]:
    return list(db.scalars(select(MenuItem).where(MenuItem.restaurant_id == p.restaurant_id, MenuItem.is_active)))


def _proposal(kind: str, summary: str, payload: dict) -> dict:
    payload = {**payload, "action_id": str(uuid.uuid4())}
    return {"proposal": {"kind": kind, "summary": summary, "payload": payload},
            "status": "needs_confirmation",
            "note": "NOTHING has been changed yet. The user must press Confirm under your message. Tell them in one short sentence what you "
                    "propose and that it waits for their confirmation; do not say it is done."}


# ---------------------------------------------------------------- proposals (read-only: they never write)
def propose_stock_change(db: Session, p, a: StockChangeArgs) -> dict:
    item = pick(_items(db, p), a.item_name, "stock item")
    qty, unit = _num(a.quantity, "Quantity"), _unit(db, a.unit)
    direction = _norm(a.direction)
    if direction not in ("add", "remove", "wastage"):
        raise ActionError("direction must be add, remove or wastage.")
    try:
        delta = units.to_base(qty, unit, item.base_unit)
    except HTTPException as e:
        raise ActionError(str(e.detail))
    signed = delta if direction == "add" else -delta
    reason = (a.reason or "").strip() or {"add": "Stock added via assistant", "remove": "Stock corrected via assistant", "wastage": "Wastage via assistant"}[direction]
    if len(reason) < 3:
        reason = reason + "..."
    bal = Decimal(item.balance or 0)
    verb = {"add": "Add", "remove": "Remove", "wastage": "Write off"}[direction]
    summary = f"{verb} {_q(qty)} {unit} {'to' if direction == 'add' else 'from'} {item.name}: stock {_q(bal)} {item.base_unit} to {_q(bal + signed)} {item.base_unit}"
    if bal + signed < 0:
        summary += " (below zero; the stock setting may refuse this)"
    return _proposal("stock_adjust", summary, {"idempotency_key": str(uuid.uuid4()), "item_id": str(item.id), "quantity": str(abs(qty) if direction == "add" else -abs(qty)),
                                                "unit": unit, "kind": "wastage" if direction == "wastage" else "adjustment", "reason": reason[:300]})


def propose_new_stock_item(db: Session, p, a: NewStockItemArgs) -> dict:
    name = a.name.strip()
    if not name:
        raise ActionError("The item needs a name.")
    if a.base_unit not in ("g", "ml", "pcs"):
        raise ActionError("base_unit must be g, ml or pcs (stock is kept in grams, millilitres or pieces).")
    if any(_norm(i.name) == _norm(name) for i in _items(db, p)):
        raise ActionError(f"A stock item named '{name}' already exists.")
    level = _num(a.reorder_level, "Reorder level", positive=False) if a.reorder_level not in (None, "") else Decimal(0)
    if level < 0:
        raise ActionError("Reorder level cannot be negative.")
    return _proposal("stock_item_create", f"Add stock item {name} (kept in {a.base_unit}, low-stock level {_q(level)} {a.base_unit})",
                     {"name": name, "base_unit": a.base_unit, "reorder_level": str(level)})


def propose_recipe(db: Session, p, a: RecipeArgs) -> dict:
    dish = pick(_dishes(db, p), a.menu_item_name, "menu dish")
    items, lines, missing, seen = _items(db, p), [], [], set()
    for ing in a.ingredients:
        try:
            it = pick(items, ing.item_name, "stock item")
        except ActionError as e:
            missing.append(str(e))
            continue
        if it.id in seen:
            raise ActionError(f"{it.name} is listed twice; give it once with the total quantity.")
        seen.add(it.id)
        qty, unit = _num(ing.quantity, f"Quantity of {it.name}"), _unit(db, ing.unit)
        try:
            units.to_base(qty, unit, it.base_unit)
        except HTTPException as e:
            raise ActionError(f"{it.name}: {e.detail}")
        lines.append({"item_id": str(it.id), "quantity": str(qty), "unit": unit, "label": f"{_q(qty)} {unit} {it.name}"})
    if missing:
        raise ActionError("Cannot make the recipe yet: " + " ".join(missing) + " Add the missing stock items first (propose_new_stock_item) or ask the user.")
    has = db.scalar(select(Recipe.id).where(Recipe.restaurant_id == p.restaurant_id, Recipe.menu_item_id == dish.id).limit(1)) is not None
    summary = f"{'Replace' if has else 'Set'} the recipe of {dish.name} (one portion): " + ", ".join(x["label"] for x in lines)
    return _proposal("recipe_set", summary, {"menu_item_id": str(dish.id), "ingredients": [{k: x[k] for k in ("item_id", "quantity", "unit")} for x in lines]})


def propose_new_menu_item(db: Session, p, a: NewMenuItemArgs) -> dict:
    cats = list(db.scalars(select(Category).where(Category.restaurant_id == p.restaurant_id)))
    cat = pick(cats, a.category_name, "menu category")
    name = a.name.strip()
    if not name:
        raise ActionError("The dish needs a name.")
    price = _num(a.price, "Price", positive=False)
    if price < 0 or price != price.quantize(Decimal("0.01")):
        raise ActionError("Price must be a non-negative amount with at most 2 decimals.")
    ft = _norm(a.food_type or "") or None
    if ft not in (None, "veg", "non_veg", "egg"):
        raise ActionError("food_type must be veg, non_veg or egg.")
    if any(d.category_id == cat.id and _norm(d.name) == _norm(name) for d in _dishes(db, p)):
        raise ActionError(f"'{name}' already exists in {cat.name}.")
    return _proposal("menu_item_create", f"Add dish {name} to {cat.name} at {_q(price)} rupees" + (f" ({ft.replace('_', '-')})" if ft else ""),
                     {"category_id": str(cat.id), "name": name, "price": str(price), "food_type": ft})


def propose_price_change(db: Session, p, a: PriceArgs) -> dict:
    dish = pick(_dishes(db, p), a.item_name, "menu dish")
    price = _num(a.new_price, "Price", positive=False)
    if price < 0 or price != price.quantize(Decimal("0.01")):
        raise ActionError("Price must be a non-negative amount with at most 2 decimals.")
    if price == dish.price:
        raise ActionError(f"{dish.name} is already priced at {_q(price)} rupees.")
    return _proposal("menu_price", f"Change the price of {dish.name} from {_q(Decimal(dish.price))} to {_q(price)} rupees", {"item_id": str(dish.id), "price": str(price)})


def propose_sold_out(db: Session, p, a: SoldOutArgs) -> dict:
    dish = pick(_dishes(db, p), a.item_name, "menu dish")
    return _proposal("menu_sold_out", f"Mark {dish.name} {'sold out for today' if a.sold_out else 'available again'}", {"item_id": str(dish.id), "sold_out": bool(a.sold_out)})


class ActionTool(NamedTuple):
    description: str
    model: type[BaseModel]
    perm: str
    propose: Callable[[Session, Any, Any], dict]


TOOLS: dict[str, ActionTool] = {
    "propose_stock_change": ActionTool("Propose adding, removing or writing off stock of an inventory item (the user confirms; nothing changes until then).",
                                       StockChangeArgs, P.INVENTORY_MANAGE, propose_stock_change),
    "propose_new_stock_item": ActionTool("Propose a new inventory (stock) item. Use before a recipe needs an ingredient that does not exist yet.",
                                         NewStockItemArgs, P.INVENTORY_MANAGE, propose_new_stock_item),
    "propose_recipe": ActionTool("Propose the recipe (ingredients of one portion) of a menu dish; it replaces the current recipe.",
                                 RecipeArgs, P.INVENTORY_MANAGE, propose_recipe),
    "propose_new_menu_item": ActionTool("Propose a new menu dish in an existing category.", NewMenuItemArgs, P.MENU_MANAGE, propose_new_menu_item),
    "propose_price_change": ActionTool("Propose a new selling price for a menu dish.", PriceArgs, P.MENU_MANAGE, propose_price_change),
    "propose_sold_out": ActionTool("Propose marking a dish sold out for today, or available again.", SoldOutArgs, P.MENU_SOLD_OUT, propose_sold_out),
}


def run_propose(db: Session, p, name: str, args: dict) -> dict:
    """A proposal result for the model, or {"error": ...}. Never writes."""
    spec = TOOLS[name]
    try:
        return spec.propose(db, p, spec.model.model_validate(args or {}))
    except ValidationError as e:
        return {"error": "Invalid arguments: " + "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())}
    except ActionError as e:
        return {"error": str(e)}


def proposals_of(tool_calls: list | None) -> list[dict]:
    return [c["proposal"] for c in tool_calls or [] if isinstance(c, dict) and isinstance(c.get("proposal"), dict)]


# ---------------------------------------------------------------- confirm (the only place that writes)
class _Base(BaseModel):
    action_id: uuid.UUID


class _StockAdjust(_Base):
    idempotency_key: uuid.UUID
    item_id: uuid.UUID
    quantity: Decimal = Field(allow_inf_nan=False, max_digits=14, decimal_places=3)
    unit: str = Field(max_length=20)
    kind: str
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v not in ("adjustment", "wastage"):
            raise ValueError("kind must be adjustment or wastage")
        return v


class _StockItemCreate(_Base):
    name: str = Field(min_length=1, max_length=200)
    base_unit: str = Field(pattern="^(g|ml|pcs)$")
    reorder_level: Decimal = Field(default=Decimal(0), ge=0, allow_inf_nan=False, max_digits=14, decimal_places=3)


class _Ing(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(gt=0, allow_inf_nan=False, max_digits=14, decimal_places=3)
    unit: str = Field(max_length=20)


class _RecipeSet(_Base):
    menu_item_id: uuid.UUID
    ingredients: list[_Ing] = Field(min_length=1)


class _MenuCreate(_Base):
    category_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(ge=0, allow_inf_nan=False, max_digits=12, decimal_places=2)
    food_type: Literal["veg", "non_veg", "egg"] | None = None


class _MenuPrice(_Base):
    item_id: uuid.UUID
    price: Decimal = Field(ge=0, allow_inf_nan=False, max_digits=12, decimal_places=2)


class _MenuSoldOut(_Base):
    item_id: uuid.UUID
    sold_out: bool


def _apply_stock_adjust(db, p, d: _StockAdjust) -> str:
    done = inv.adjust(db, p, d.idempotency_key, d.item_id, d.quantity, d.unit, MovementType.wastage if d.kind == "wastage" else MovementType.adjustment, d.reason)
    if done is None:  # this idempotency key was already posted: nothing was written, so do not say it was
        raise HTTPException(409, "This stock change was already applied")
    return "Stock updated"


def _apply_stock_item_create(db, p, d: _StockItemCreate) -> str:
    from app.api.v1 import inventory as api
    from app.schemas.inventory import InventoryItemIn
    api.create_item(InventoryItemIn(name=d.name.strip(), base_unit=d.base_unit, reorder_level=d.reorder_level), p, db)
    return f"Stock item {d.name.strip()} added"


def _apply_recipe_set(db, p, d: _RecipeSet) -> str:
    inv.create_recipe(db, p, d.menu_item_id, [(i.item_id, i.quantity, i.unit) for i in d.ingredients])
    return "Recipe saved"


def _apply_menu_create(db, p, d: _MenuCreate) -> str:
    from app.api.v1 import menu as api
    from app.schemas.common import ItemIn
    api.create_item(ItemIn(category_id=d.category_id, name=d.name.strip(), price=d.price, food_type=d.food_type), p, db)
    return f"{d.name.strip()} added to the menu"


def _apply_menu_price(db, p, d: _MenuPrice) -> str:
    from app.api.v1 import menu as api
    from app.schemas.common import ItemIn
    item = db.get(MenuItem, d.item_id)
    if not item or item.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Item not found")
    api.update_item(d.item_id, ItemIn(category_id=item.category_id, name=item.name, price=d.price), p, db)
    return f"Price of {item.name} is now {_q(d.price)}"


def _apply_menu_sold_out(db, p, d: _MenuSoldOut) -> str:
    from app.api.v1 import menu as api
    from app.schemas.common import SoldOutIn
    api.set_item_sold_out(d.item_id, SoldOutIn(sold_out=d.sold_out), p, db)
    return "Marked sold out for today" if d.sold_out else "Available again"


KINDS: dict[str, tuple[str, type[BaseModel], Callable]] = {
    "stock_adjust": (P.INVENTORY_MANAGE, _StockAdjust, _apply_stock_adjust),
    "stock_item_create": (P.INVENTORY_MANAGE, _StockItemCreate, _apply_stock_item_create),
    "recipe_set": (P.INVENTORY_MANAGE, _RecipeSet, _apply_recipe_set),
    "menu_item_create": (P.MENU_MANAGE, _MenuCreate, _apply_menu_create),
    "menu_price": (P.MENU_MANAGE, _MenuPrice, _apply_menu_price),
    "menu_sold_out": (P.MENU_SOLD_OUT, _MenuSoldOut, _apply_menu_sold_out),
}


@contextmanager
def _action_lock(action_id: uuid.UUID):
    """Two Confirms of the same action at once (a double click, two tabs) must not both write: hold a Postgres advisory lock on the
    action_id, on its OWN connection (the services commit and release the request session's connection), while checking and applying."""
    from app.core.db import engine
    key = {"k": f"ai-action:{action_id}"}
    with engine.connect() as lock:
        lock.execute(text("select pg_advisory_lock(hashtextextended(:k, 0))"), key)
        try:
            yield
        finally:
            lock.execute(text("select pg_advisory_unlock(hashtextextended(:k, 0))"), key)


def confirm(db: Session, p, kind: str, payload: dict) -> dict:
    """Applies one confirmed proposal with the caller's own permission. 403 without the permission the normal screen needs, 422 for a
    malformed payload, 409 when this action_id was already applied. Errors of the underlying service pass through unchanged."""
    spec = KINDS.get(kind)
    if not spec:
        raise HTTPException(422, "Unknown action")
    perm, model, apply = spec
    if not p.can(perm):
        raise HTTPException(403, "Your account is not allowed to make this change")
    try:
        data = model.model_validate(payload or {})
    except ValidationError as e:
        raise HTTPException(422, "Invalid action: " + "; ".join(x["msg"] for x in e.errors()))
    with _action_lock(data.action_id):
        done = db.scalar(select(AuditLog.id).where(AuditLog.restaurant_id == p.restaurant_id, AuditLog.action == CONFIRM_ACTION,
                                                   AuditLog.entity_id == str(data.action_id)).limit(1))
        if done:
            raise HTTPException(409, "This change was already applied")
        try:
            message = apply(db, p, data)  # each service commits its own work
        except ValidationError as e:  # a payload that passed the checks above but not the real input model's
            db.rollback()
            raise HTTPException(422, "Invalid action: " + "; ".join(x["msg"] for x in e.errors()))
        audit.record(db, p, CONFIRM_ACTION, "ai_action", data.action_id, {"kind": kind})
        db.commit()
    return {"status": "done", "message": message}
