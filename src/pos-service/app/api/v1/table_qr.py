"""Table QR codes, guest reviews (docs/TABLE_QR_REVIEWS.md) and customer self-ordering (docs/TABLE_QR_ORDERING.md).

Owner side (Bearer): QR links per table + a restaurant-wide one, regenerate, switches, the reviews list.
Public side (no login; the signed token in the URL is the capability, see services/table_qr.py): the view-only menu JSON
(now also carrying item/variant ids and `ordering_enabled`), the review form's header JSON and the review POST, the
order POST, plus the two page shells /m/{token} and /rv/{token} and their static files."""
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, current_principal, require_feature, require_perm
from app.core.config import settings
from app.core.db import get_db
from app.models.core import DiningTable, Restaurant
from app.schemas.common import OrderLineIn
from app.services import audit, business_type, outlets
from app.services import table_qr as svc

router = APIRouter(tags=["table-qr"])
qr_plan = Depends(require_feature("table_qr"))


def _ip(request: Request) -> str:
    return ((request.client.host if request.client else None) or "unknown")[:64]


# ------------------------------------------------------------------------------------------------ owner: QR codes
class QrSettingsIn(BaseModel):
    menu_enabled: bool | None = None
    reviews_enabled: bool | None = None
    ordering_enabled: bool | None = None
    confirm_by_staff: bool | None = None
    google_review_url: str | None = Field(default=None, max_length=600)


def _settings_out(s) -> dict:
    return {"menu_enabled": bool(s.menu_enabled), "reviews_enabled": bool(s.reviews_enabled),
            "ordering_enabled": bool(s.ordering_enabled), "confirm_by_staff": bool(s.confirm_by_staff), "google_review_url": s.google_review_url}


@router.get("/table-qr", dependencies=[qr_plan])
def qr_overview(request: Request, outlet_id: uuid.UUID | None = None, p: Principal = Depends(require_perm(P.TABLES_MANAGE)),
                db: Session = Depends(get_db)):
    """Everything the Tables screen needs to print: the menu and review URL of every active table of the outlet and of the
    restaurant-wide codes. URLs carry signed tokens, never a raw table id."""
    r = db.get(Restaurant, p.restaurant_id)
    s = svc.get_settings(db, r.id)
    base = svc.base_url(request)
    tables = []
    if business_type.capabilities(business_type.stored(r))["tables"]:
        gens = svc.table_gens(db, r.id)
        q = select(DiningTable).where(DiningTable.restaurant_id == r.id, DiningTable.is_active,
                                      DiningTable.outlet_id.in_(outlets.scope(p, outlet_id, all_by_default=False)))
        for t in db.scalars(q):
            g = gens.get(t.id)
            tables.append({"table_id": str(t.id), "label": t.label, "area": t.area.value if hasattr(t.area, "value") else t.area,
                           "seats": t.seats, "gen": g.gen if g else 1,
                           "regenerated_at": g.rotated_at.isoformat() if g else None, **svc.urls(base, r.id, t.id, g.gen if g else 1)})
        tables.sort(key=lambda x: _natural(x["label"]))
    return {"restaurant_name": r.name, "base_url": base, **_settings_out(s),
            "general": {"gen": s.general_gen, **svc.urls(base, r.id, None, s.general_gen)}, "tables": tables}


def _natural(label: str):
    import re
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", label)]


@router.post("/table-qr/tables/{table_id}/regenerate", dependencies=[qr_plan])
def regenerate_table(table_id: uuid.UUID, request: Request, p: Principal = Depends(require_perm(P.TABLES_MANAGE)),
                     db: Session = Depends(get_db)):
    t = db.get(DiningTable, table_id)
    if t is None or t.restaurant_id != p.restaurant_id or not outlets.visible(p, t):
        raise HTTPException(404, "Table not found")
    gen = svc.regenerate_table(db, p.restaurant_id, t)
    audit.record(db, p, "table_qr.regenerate", "table", t.id, {"label": t.label, "gen": gen})
    db.commit()
    return {"table_id": str(t.id), "label": t.label, "gen": gen, **svc.urls(svc.base_url(request), p.restaurant_id, t.id, gen)}


@router.post("/table-qr/general/regenerate", dependencies=[qr_plan])
def regenerate_general(request: Request, p: Principal = Depends(require_perm(P.TABLES_MANAGE)), db: Session = Depends(get_db)):
    gen = svc.regenerate_general(db, p.restaurant_id)
    audit.record(db, p, "table_qr.regenerate", "restaurant", p.restaurant_id, {"general": True, "gen": gen})
    db.commit()
    return {"gen": gen, **svc.urls(svc.base_url(request), p.restaurant_id, None, gen)}


@router.put("/table-qr/settings")
def put_settings(data: QrSettingsIn, p: Principal = Depends(require_perm(P.SETTINGS_MANAGE)), db: Session = Depends(get_db)):
    s = svc.get_settings(db, p.restaurant_id, create=True)
    changes = {}
    if data.menu_enabled is not None:
        s.menu_enabled = changes["menu_enabled"] = data.menu_enabled
    if data.reviews_enabled is not None:
        s.reviews_enabled = changes["reviews_enabled"] = data.reviews_enabled
    if data.ordering_enabled is not None:
        s.ordering_enabled = changes["ordering_enabled"] = data.ordering_enabled
    if data.confirm_by_staff is not None:
        s.confirm_by_staff = changes["confirm_by_staff"] = data.confirm_by_staff
    if "google_review_url" in data.model_fields_set:
        s.google_review_url = changes["google_review_url"] = svc.clean_google_url(data.google_review_url)
    if changes:
        audit.record(db, p, "table_qr.settings", "restaurant", p.restaurant_id, changes)
    db.commit()
    return _settings_out(s)


@router.get("/table-qr/settings")
def get_settings(p: Principal = Depends(require_perm(P.SETTINGS_MANAGE, P.REPORTS_VIEW, P.TABLES_MANAGE)),
                 db: Session = Depends(get_db)):
    return _settings_out(svc.get_settings(db, p.restaurant_id))


# ------------------------------------------------------------------------------------------------ staff: guest orders
class GuestRejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


class GuestReadIn(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=500)  # None = every unseen one


@router.get("/table-qr/guest-orders")
def guest_orders(p: Principal = Depends(require_perm(P.ORDERS_CREATE)), db: Session = Depends(get_db)):
    """The bell: guest orders waiting for staff, plus QR orders that went straight to the kitchen and are not marked seen."""
    return svc.list_guest_orders(db, p)


@router.post("/table-qr/guest-orders/{gid}/accept")
def guest_order_accept(gid: uuid.UUID, p: Principal = Depends(require_perm(P.ORDERS_CREATE, P.KOT_SEND)), db: Session = Depends(get_db)):
    return svc.accept_guest_order(db, p, gid)


@router.post("/table-qr/guest-orders/{gid}/reject")
def guest_order_reject(gid: uuid.UUID, data: GuestRejectIn | None = None, p: Principal = Depends(require_perm(P.ORDERS_CREATE)),
                       db: Session = Depends(get_db)):
    return svc.reject_guest_order(db, p, gid, data.reason if data else None)


@router.post("/table-qr/guest-orders/read")
def guest_orders_read(data: GuestReadIn, p: Principal = Depends(require_perm(P.ORDERS_CREATE)), db: Session = Depends(get_db)):
    return {"marked": svc.mark_guest_orders_seen(db, p, data.ids)}


@router.get("/table-qr/requests")
def guest_requests(p: Principal = Depends(require_perm(P.ORDERS_CREATE)), db: Session = Depends(get_db)):
    """Open guest requests (clean table, water...): waiters get the ones routed to waiters, the admin bell the ones with no waiter."""
    return svc.list_requests(db, p)


@router.post("/table-qr/requests/{gid}/done")
def guest_request_done(gid: uuid.UUID, p: Principal = Depends(require_perm(P.ORDERS_CREATE)), db: Session = Depends(get_db)):
    return svc.done_request(db, p, gid)


# ------------------------------------------------------------------------------------------------ owner: reviews
class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=500)  # None = every unread review


@router.get("/reviews")
def list_reviews(table: str | None = Query(default=None, max_length=40), rating: int | None = Query(default=None, ge=1, le=5),
                 min_rating: int | None = Query(default=None, ge=1, le=5), max_rating: int | None = Query(default=None, ge=1, le=5),
                 date_from: date | None = None, date_to: date | None = None, outlet_id: uuid.UUID | None = None,
                 limit: int = Query(default=50, ge=1, le=5000), offset: int = Query(default=0, ge=0),
                 p: Principal = Depends(require_perm(P.REPORTS_VIEW)), db: Session = Depends(get_db)):
    """Newest first, with count / average / 1-5 distribution / per-table averages over the same filter (dates are the
    restaurant's local days, inclusive)."""
    r = db.get(Restaurant, p.restaurant_id)
    conds = svc.review_filter(r.id, r.timezone, outlet_ids=outlets.scope(p, outlet_id, all_by_default=True), table=table,
                              rating=rating, min_rating=min_rating, max_rating=max_rating, date_from=date_from, date_to=date_to)
    return svc.list_reviews(db, r.id, conds, limit=limit, offset=offset)


@router.get("/reviews/summary")
def reviews_summary(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """For the bell: low ratings (1-2 stars) nobody has read yet. Every signed-in user may ask (the top bar of every screen does, also
    for a cashier, waiter or kitchen login): without reports.view the answer is `{"unread_low": 0}`, never a 403 (BREAK_UI_REPORT.md
    D27). The reviews themselves stay behind reports.view."""
    return {"unread_low": svc.unread_low(db, p.restaurant_id) if p.can(P.REPORTS_VIEW) else 0}


@router.post("/reviews/read")
def reviews_read(data: ReadIn, p: Principal = Depends(require_perm(P.REPORTS_VIEW)), db: Session = Depends(get_db)):
    n = svc.mark_read(db, p.restaurant_id, data.ids)
    return {"marked": n, "unread_low": svc.unread_low(db, p.restaurant_id)}


# ------------------------------------------------------------------------------------------------ public JSON
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=svc.REVIEW_COMMENT_MAX)
    name: str | None = Field(default=None, max_length=80)
    contact: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=300)  # honeypot: hidden from people, bots fill it


def _menu_limit(request: Request) -> None:
    if not svc.menu_limiter.allow(_ip(request), settings.table_qr_menu_per_minute):
        raise svc.QrError(429, "rate_limited", "Too many requests. Please wait a minute.", headers={"Retry-After": "60"})


def _resolve(db: Session, request: Request, token: str, kind: int) -> svc.Ctx:
    try:
        return svc.resolve(db, token, kind)
    except svc.QrError:
        svc.throttle_lookup_miss(_ip(request))  # guessing costs: 429 after a few misses
        raise


@router.get("/table-qr/public/menu/{token}")
def public_menu(token: str, request: Request, db: Session = Depends(get_db)):
    _menu_limit(request)
    ctx = _resolve(db, request, token, svc.KIND_MENU)
    body = dict(svc.menu_payload(db, ctx))
    body["table"] = {"label": ctx.table.label} if ctx.table is not None else None
    body["review_path"] = (f"/rv/{svc.make_token(svc.KIND_REVIEW, ctx.restaurant.id, ctx.parsed.table_id, ctx.parsed.gen)}"
                           if ctx.cfg.reviews_enabled else None)
    # A table QR orders to that table; the restaurant-wide ("general") QR places a takeaway order (docs/TABLE_QR_ORDERING.md).
    body["ordering_enabled"] = bool(ctx.cfg.ordering_enabled)
    return JSONResponse(body, headers={"Cache-Control": "public, max-age=60", "X-Robots-Tag": "noindex, nofollow"})


@router.get("/table-qr/public/review/{token}")
def public_review_info(token: str, request: Request, db: Session = Depends(get_db)):
    _menu_limit(request)
    ctx = _resolve(db, request, token, svc.KIND_REVIEW)
    return {"restaurant": {"name": ctx.restaurant.name}, "table": {"label": ctx.table.label} if ctx.table is not None else None,
            "comment_max": svc.REVIEW_COMMENT_MAX}


@router.post("/table-qr/public/review/{token}", status_code=201)
def public_review_submit(token: str, data: ReviewIn, request: Request, db: Session = Depends(get_db)):
    ctx = _resolve(db, request, token, svc.KIND_REVIEW)
    return svc.submit_review(db, ctx, _ip(request), rating=data.rating, comment=data.comment, name=data.name,
                             contact=data.contact, honeypot=data.website)


# ------------------------------------------------------------------------------------------------ public: self-ordering
class GuestOrderLineIn(BaseModel):
    item_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity: int = Field(ge=1, le=99)
    note: str | None = Field(default=None, max_length=300)


class GuestOrderIn(BaseModel):
    guest_name: str | None = Field(default=None, max_length=svc.GUEST_NAME_MAX)
    guest_phone: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)
    lines: list[GuestOrderLineIn] = Field(min_length=1, max_length=40)


@router.post("/table-qr/public/order/{token}", status_code=201)
def public_order_submit(token: str, data: GuestOrderIn, request: Request, db: Session = Depends(get_db)):
    """Places the order and sends it to the kitchen in one step (docs/TABLE_QR_ORDERING.md); payment stays at the
    counter. 404 qr_inactive when ordering is off for this restaurant. A restaurant-wide ("general") code places a
    takeaway order and needs a guest name or phone (422 guest_contact_required)."""
    ctx = _resolve(db, request, token, svc.KIND_MENU)
    lines = [OrderLineIn(item_id=l.item_id, variant_id=l.variant_id, quantity=l.quantity, note=l.note) for l in data.lines]
    return svc.submit_order(db, ctx, _ip(request), guest_name=data.guest_name, guest_phone=data.guest_phone,
                            lines=lines, note=data.note)


class GuestRequestIn(BaseModel):
    kind: str = Field(max_length=10)
    note: str | None = Field(default=None, max_length=200)


@router.post("/table-qr/public/request/{token}", status_code=201)
def public_request_submit(token: str, data: GuestRequestIn, request: Request, db: Session = Depends(get_db)):
    """A guest asks the staff for something from the table: kind clean | water | bill | other."""
    ctx = _resolve(db, request, token, svc.KIND_MENU)
    return svc.submit_request(db, ctx, _ip(request), data.kind, data.note)


@router.get("/table-qr/public/request-status/{token}/{gid}")
def public_request_status(token: str, gid: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    _menu_limit(request)
    ctx = _resolve(db, request, token, svc.KIND_MENU)
    return svc.request_status(db, ctx, gid)


@router.get("/table-qr/public/order-status/{token}/{gid}")
def public_order_status(token: str, gid: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    """The guest's order progress: stage waiting | rejected | kitchen | preparing | ready | cancelled (docs/TABLE_QR_ORDERING.md)."""
    _menu_limit(request)
    ctx = _resolve(db, request, token, svc.KIND_MENU)
    return svc.guest_status(db, ctx, gid)


# ------------------------------------------------------------------------------------------------ public pages (outside /api/v1)
PAGES = Path(__file__).resolve().parents[2] / "assets" / "table_qr"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
PAGE_HEADERS = {"Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow, noarchive",
                "Cache-Control": "no-cache", "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}
STATIC = {"tq.css": "text/css; charset=utf-8", "menu.js": "text/javascript; charset=utf-8",
          "review.js": "text/javascript; charset=utf-8", "common.js": "text/javascript; charset=utf-8",
          "favicon.svg": "image/svg+xml", "game.js": "text/javascript; charset=utf-8"}
pages = APIRouter(include_in_schema=False)


def _page(name: str) -> HTMLResponse:
    html = (PAGES / name).read_text(encoding="utf-8")
    # Every script / style link carries the file's own change time (?v=...): a phone that kept an older copy under a long cache lifetime
    # asks for the new file the moment the page itself changes.
    for f in STATIC:
        p = PAGES / f
        if p.exists():
            html = html.replace(f'"/qr-static/{f}"', f'"/qr-static/{f}?v={int(p.stat().st_mtime)}"')
    return HTMLResponse(html, headers=PAGE_HEADERS)


# The shell is the same for every token; the script asks the API, which decides. `{token:path}` also takes an empty token (`/m/`) and a
# token with a slash in it (a truncated or mangled scan): they get the friendly "This QR code is not active" page, not a raw JSON 404
# (BREAK_UI_REPORT.md D12).
@pages.get("/m")
@pages.get("/m/{token:path}")
def menu_page(token: str = ""):
    return _page("menu.html")


@pages.get("/rv")
@pages.get("/rv/{token:path}")
def review_page(token: str = ""):
    return _page("review.html")


@pages.get("/qr-static/{name}")
def static_file(name: str):
    if name not in STATIC:
        raise HTTPException(404, "Not found")
    return FileResponse(PAGES / name, media_type=STATIC[name],
                        headers={**{k: v for k, v in PAGE_HEADERS.items() if k != "Cache-Control"}, "Cache-Control": "no-cache"})  # always revalidated (ETag): a changed page script reaches phones at once, an unchanged one is a 304
