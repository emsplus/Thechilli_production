from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_feature, require_perm
from app.core.db import get_db
from app.models.core import Category, InventoryItem, MenuItem
from app.services import audit, prompt_draft

router = APIRouter(tags=["ai-draft"], dependencies=[Depends(require_feature("ai"))])


class PromptIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=prompt_draft.MAX_PROMPT)


@router.post("/menu/ai-draft")
def menu_ai_draft(data: PromptIn, p: Principal = Depends(require_perm(P.MENU_MANAGE)), db: Session = Depends(get_db),
                  model: prompt_draft.DraftModel = Depends(prompt_draft.get_draft_model)):
    """Turns a description ("Chai 20/30, Masala chai 25 under Hot drinks") into a DRAFT menu. Saves nothing: the owner reviews it
    and saves through POST /menu/categories and /menu/items."""
    prompt_draft.rate_limit(p.user_id)
    cats = [c for (c,) in db.execute(select(Category.name).where(Category.restaurant_id == p.restaurant_id))]
    existing = [{"id": i, "name": n, "category": c, "category_id": cid, "price": pr} for (i, n, c, cid, pr) in db.execute(
        select(MenuItem.id, MenuItem.name, Category.name, MenuItem.category_id, MenuItem.price).join(Category, Category.id == MenuItem.category_id)
        .where(MenuItem.restaurant_id == p.restaurant_id, MenuItem.is_active.is_(True)).limit(500))]
    out = prompt_draft.menu_draft(model, data.prompt, cats, existing)
    audit.record(db, p, "menu.ai_draft", "menu", None, {"items": len(out["items"]), "updates": sum(1 for i in out["items"] if i.get("existing_id"))})
    db.commit()
    return out


@router.post("/inventory/ai-draft")
def stock_ai_draft(data: PromptIn, p: Principal = Depends(require_perm(P.INVENTORY_MANAGE)), db: Session = Depends(get_db),
                   model: prompt_draft.DraftModel = Depends(prompt_draft.get_draft_model)):
    """Turns a description ("Milk 20 litre, sugar 10 kg, 200 paper cups") into a DRAFT stock list (g / ml / pcs). Saves nothing: the
    owner reviews it and saves through POST /inventory/items/bulk."""
    prompt_draft.rate_limit(p.user_id)
    names = [n for (n,) in db.execute(select(InventoryItem.name).where(InventoryItem.restaurant_id == p.restaurant_id))]
    out = prompt_draft.stock_draft(model, data.prompt, names)
    audit.record(db, p, "inventory.ai_draft", "inventory", None, {"items": len(out["items"])})
    db.commit()
    return out
