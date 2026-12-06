"""Table QR codes (view-only menu, guest review form) and the reviews they collect (docs/TABLE_QR_REVIEWS.md).

Token = base64url( head(1) | restaurant_id(16) | [table_id(16)] | gen(2, big-endian) | mac(12) ), mac = HMAC-SHA256(key,
payload)[:12]. head = 0x10 | kind (1 menu, 2 review) | 0x04 for the restaurant-wide ("general") code, which has no table id.
The key is TABLE_QR_SECRET or, when unset, derived from JWT_SECRET with its own purpose string, so a QR token can never be
confused with (or forged from) any other secret use. 96 bits of MAC behind per-IP limits: forging is out of reach.

The token carries the tenant: the public endpoints verify it, bind the session to THAT restaurant (RLS) and only then read.
"Regenerate" bumps the table's (or the general) generation; every older token then fails exactly like a forged one.
Revoked, forged, malformed, switched-off and not-entitled codes are indistinguishable: one 404 `qr_inactive`.
"""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.config import settings
from app.core.permissions import P
from app.core.security import hash_password
from app.core.tenancy import bind_tenant
from app.models.core import (
    Category,
    Customer,
    DiningTable,
    MenuItem,
    Outlet,
    Restaurant,
    Role,
    User,
)
from app.models.core import Kot
from app.models.guest_order import GuestOrder
from app.models.guest_request import GuestRequest
from app.models.table_qr import (
    REVIEW_COMMENT_MAX,
    TableQrLink,
    TableQrSettings,
    TableReview,
)
from app.schemas.common import OrderIn, OrderLineIn
from app.services import abuse, business_type, entitlements, order_rules, outlets
from app.services import orders as orders_svc
from app.services.order_rules import is_sold_out
from app.services.receipt_links import TokenBucket

KIND_MENU, KIND_REVIEW = 1, 2
FEATURE_CODE = "table_qr"  # platform-core feature code (pos deps.FEATURES["table_qr"]); absent from a plan = allowed
_HEAD, _GENERAL = 0x10, 0x04
_PURPOSE = b"pos-table-qr-v1"
_MAC = 12
_TOKEN_RX = re.compile(r"[A-Za-z0-9_-]{40,64}")
LOW_RATING = 2  # ratings at or below this count in the owner's bell until read


class QrError(HTTPException):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(status, message, headers=headers)
        self.code = code


def inactive() -> QrError:
    return QrError(404, "qr_inactive", "This QR code is not active. Please ask the staff for help.")


# ------------------------------------------------------------------------------------------------ tokens
def _key() -> bytes:
    root = settings.table_qr_secret or settings.jwt_secret
    return hmac.new(root.encode(), _PURPOSE, hashlib.sha256).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_token(kind: int, restaurant_id: uuid.UUID, table_id: uuid.UUID | None, gen: int) -> str:
    if kind not in (KIND_MENU, KIND_REVIEW) or not 1 <= gen <= 0xFFFF:
        raise ValueError("bad kind or generation")
    head = _HEAD | kind | (_GENERAL if table_id is None else 0)
    payload = bytes([head]) + restaurant_id.bytes + (table_id.bytes if table_id else b"") + gen.to_bytes(2, "big")
    return _b64(payload + hmac.new(_key(), payload, hashlib.sha256).digest()[:_MAC])


@dataclass(frozen=True)
class Parsed:
    kind: int
    restaurant_id: uuid.UUID
    table_id: uuid.UUID | None
    gen: int


def verify(token: str) -> Parsed | None:
    """The token's content when the MAC is genuine, else None. Does NOT check the generation (see resolve)."""
    if not _TOKEN_RX.fullmatch(token or ""):
        return None
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (ValueError, TypeError):
        return None
    if len(raw) not in (1 + 16 + 2 + _MAC, 1 + 32 + 2 + _MAC):
        return None
    payload, mac = raw[:-_MAC], raw[-_MAC:]
    if not hmac.compare_digest(mac, hmac.new(_key(), payload, hashlib.sha256).digest()[:_MAC]):
        return None
    head = payload[0]
    kind, general = head & 0x03, bool(head & _GENERAL)
    if head & 0xF0 != _HEAD or kind not in (KIND_MENU, KIND_REVIEW) or general != (len(payload) == 19):
        return None
    rid = uuid.UUID(bytes=payload[1:17])
    tid = None if general else uuid.UUID(bytes=payload[17:33])
    return Parsed(kind, rid, tid, int.from_bytes(payload[-2:], "big"))


def base_url(request=None) -> str:
    b = settings.table_qr_base_url.strip() or settings.public_base_url.strip()
    if not b and request is not None:
        b = str(request.base_url)
    return b.rstrip("/")


def urls(base: str, restaurant_id: uuid.UUID, table_id: uuid.UUID | None, gen: int) -> dict:
    return {"menu_url": f"{base}/m/{make_token(KIND_MENU, restaurant_id, table_id, gen)}",
            "review_url": f"{base}/rv/{make_token(KIND_REVIEW, restaurant_id, table_id, gen)}"}


# ------------------------------------------------------------------------------------------------ settings / generations
def get_settings(db: Session, rid: uuid.UUID, *, create: bool = False) -> TableQrSettings:
    s = db.get(TableQrSettings, rid)
    if s is None:
        s = TableQrSettings(restaurant_id=rid, menu_enabled=True, reviews_enabled=True, ordering_enabled=False, general_gen=1)
        if create:
            db.add(s)
            db.flush()
    return s


def table_gens(db: Session, rid: uuid.UUID) -> dict[uuid.UUID, TableQrLink]:
    return {link.table_id: link for link in db.scalars(select(TableQrLink).where(TableQrLink.restaurant_id == rid))}


def regenerate_table(db: Session, rid: uuid.UUID, table: DiningTable) -> int:
    link = db.get(TableQrLink, table.id, with_for_update=True)
    if link is None:
        link = TableQrLink(table_id=table.id, restaurant_id=rid, gen=2, rotated_at=datetime.now(UTC))
        db.add(link)
    else:
        link.gen = link.gen + 1 if link.gen < 0xFFFF else 1  # wraps after 65,534 regenerations of one table
        link.rotated_at = datetime.now(UTC)
    db.flush()
    return link.gen


def regenerate_general(db: Session, rid: uuid.UUID) -> int:
    s = get_settings(db, rid, create=True)
    s.general_gen = s.general_gen + 1 if s.general_gen < 0xFFFF else 1
    db.flush()
    return s.general_gen


GOOGLE_HOSTS = ("google.com", "g.page", "goo.gl", "google.co.in")


def clean_google_url(v: str | None) -> str | None:
    """'' / None clears. Only https links on Google hosts (a review link, not an open redirect for anything else)."""
    v = (v or "").strip()
    if not v:
        return None
    m = re.fullmatch(r"https://([A-Za-z0-9.-]+)(/[^\s<>\"']*)?", v)
    host = m.group(1).lower() if m else ""
    if not m or len(v) > 500 or not any(host == h or host.endswith("." + h) for h in GOOGLE_HOSTS):
        raise QrError(422, "invalid_google_review_url",
                      "Use the https link Google gives you for reviews (g.page/r/..., search.google.com/local/writereview?..., maps.app.goo.gl/...).")
    return v


# ------------------------------------------------------------------------------------------------ public resolution
@dataclass
class Ctx:
    restaurant: Restaurant
    table: DiningTable | None
    cfg: TableQrSettings
    parsed: Parsed

    @property
    def qr_key(self) -> str:
        return self.table.id.hex if self.table is not None else "g" + self.restaurant.id.hex


def entitled(rid: uuid.UUID) -> bool:
    e = entitlements.current(rid)  # None: ENTITLEMENTS_ENFORCE=off
    if e is None:
        return True
    return not e.suspended and e.feature_enabled(FEATURE_CODE)


def resolve(db: Session, token: str, kind: int) -> Ctx:
    """Verify, bind the tenant from the token, check generation / table / switches / plan. Any failure: inactive()."""
    p = verify(token)
    if p is None or p.kind != kind:
        raise inactive()
    bind_tenant(db, p.restaurant_id)  # before anything is read: RLS shows this tenant only
    r = db.get(Restaurant, p.restaurant_id)
    if r is None:
        raise inactive()
    cfg = get_settings(db, r.id)
    table = None
    if p.table_id is None:
        if p.gen != cfg.general_gen:
            raise inactive()
    else:
        table = db.get(DiningTable, p.table_id)
        if table is None or table.restaurant_id != r.id or not table.is_active:
            raise inactive()
        link = db.get(TableQrLink, table.id)
        if p.gen != (link.gen if link else 1):
            raise inactive()
        if not business_type.capabilities(business_type.stored(r))["tables"]:
            raise inactive()
    if (kind == KIND_MENU and not cfg.menu_enabled) or (kind == KIND_REVIEW and not cfg.reviews_enabled):
        raise inactive()
    if not entitled(r.id):
        raise inactive()
    return Ctx(r, table, cfg, p)


# ------------------------------------------------------------------------------------------------ public menu
def _paise(x: Decimal) -> int:
    return int((Decimal(x) * 100).quantize(Decimal(1)))


_menu_cache: dict[tuple, tuple[float, dict]] = {}
_menu_lock = threading.Lock()


def clear_menu_cache() -> None:
    with _menu_lock:
        _menu_cache.clear()


def _outlet(db: Session, ctx: Ctx) -> Outlet | None:
    if ctx.table is not None:
        return db.get(Outlet, ctx.table.outlet_id)
    return db.scalar(select(Outlet).where(Outlet.restaurant_id == ctx.restaurant.id).order_by(Outlet.created_at).limit(1))


def menu_payload(db: Session, ctx: Ctx) -> dict:
    """The view-only menu: active categories and dishes, sold-out today flagged, prices in paise (INR), no ids of anything
    but categories (for the jump list). Cached per restaurant + outlet for TABLE_QR_MENU_CACHE_SECONDS."""
    r = ctx.restaurant
    outlet = _outlet(db, ctx)
    key = (r.id, outlet.id if outlet else None)
    now = time.monotonic()
    with _menu_lock:
        hit = _menu_cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    today = datetime.now(ZoneInfo(r.timezone or "Asia/Kolkata")).date()
    cats = db.scalars(select(Category).where(Category.restaurant_id == r.id, Category.is_active)
                      .order_by(Category.sort_order, Category.name)).all()
    rank = {c.id: i for i, c in enumerate(cats)}
    items = db.scalars(select(MenuItem).where(MenuItem.restaurant_id == r.id, MenuItem.is_active,
                                              MenuItem.category_id.in_(list(rank) or [uuid.uuid4()]))).all()
    items.sort(key=lambda i: (rank[i.category_id], i.name.lower()))
    out = []
    for i in items:
        variants = [{"id": str(v.id), "name": v.name, "price": _paise(i.price + v.price_delta)}
                    for v in sorted(i.variants, key=lambda v: (v.price_delta, v.name)) if v.is_active]
        out.append({"id": str(i.id), "category": str(i.category_id), "name": i.name, "description": i.description or "",
                    "food_type": i.food_type, "price": _paise(i.price), "variants": variants,
                    "image": i.thumb_url or i.image_url, "sold_out": is_sold_out(i, today)})
    used = {i["category"] for i in out}
    inclusive = outlet.prices_include_tax if outlet is not None else r.prices_include_tax
    registered = outlet.vat_registered if outlet is not None else r.vat_registered
    body = {"restaurant": {"name": r.name},
            "categories": [{"id": str(c.id), "name": c.name} for c in cats if str(c.id) in used],
            "items": out, "currency": "INR",
            "tax_note": ("Prices include GST." if inclusive else "GST extra as applicable.") if registered else None}
    with _menu_lock:
        if len(_menu_cache) > 2000:
            _menu_cache.clear()
        _menu_cache[key] = (now + max(0, settings.table_qr_menu_cache_seconds), body)
    return body


menu_limiter = TokenBucket()


# ------------------------------------------------------------------------------------------------ customer self-ordering
GUEST_NAME_MAX = 80


def clean_guest_phone(v: str | None) -> str | None:
    """'' / None -> None. An Indian mobile as +91XXXXXXXXXX, else 422 (unlike clean_contact, never an email: the order
    confirmation and any later call from staff both need an actual phone)."""
    t = (v or "").strip()
    if not t:
        return None
    d = re.sub(r"[\s()-]", "", t)
    d = d.removeprefix("+")
    if d.startswith("91") and len(d) == 12:
        d = d[2:]
    elif d.startswith("0") and len(d) == 11:
        d = d[1:]
    if re.fullmatch(r"[6-9]\d{9}", d):
        return "+91" + d
    raise QrError(422, "invalid_phone", "Enter a 10-digit mobile number, or leave it empty.")


def _system_user(db: Session, rid: uuid.UUID) -> User:
    """The one account every self-order of this restaurant is attributed to (created_by, docs/TABLE_QR_ORDERING.md):
    lazily created, never logs in (is_active false, a random unusable password) -- its only job is to be a real row
    Order.created_by can point at, with a name staff recognise in Orders / KOT / reports."""
    username = f"qr-{rid.hex}"  # users.username is String(40): "qr-" + 32 hex chars = 35, well under it
    u = db.scalar(select(User).where(User.restaurant_id == rid, User.username == username))
    if u is None:
        u = User(restaurant_id=rid, username=username, full_name="Customer self-order (QR)", role=Role.waiter,
                 password_hash=hash_password(secrets.token_urlsafe(32)), is_active=False)
        db.add(u)
        db.flush()
    return u


def _guest_principal(db: Session, ctx: Ctx) -> Principal:
    u = _system_user(db, ctx.restaurant.id)
    # Minimal, explicit permissions (not the waiter role's full set): only what placing and sending an order needs.
    return Principal(user_id=u.id, restaurant_id=ctx.restaurant.id, role=Role.waiter,
                     outlet_id=(ctx.table.outlet_id if ctx.table is not None else outlets.default_outlet(db, ctx.restaurant.id).id),
                     outlet_ids=None, permissions=frozenset({P.ORDERS_CREATE, P.KOT_SEND}))


def _find_or_create_customer(db: Session, rid: uuid.UUID, name: str | None, phone: str | None) -> uuid.UUID | None:
    if not phone:
        return None
    c = db.scalar(select(Customer).where(Customer.restaurant_id == rid, Customer.phone == phone))
    if c is None:
        c = Customer(restaurant_id=rid, name=name, phone=phone)
        db.add(c)
        db.flush()
    elif name and c.name != name:
        c.name = name
    return c.id


def throttle_order(ip: str, qr_key: str) -> None:
    ipk = _hk("ip", ip)
    try:
        abuse.throttle([("tqr:ord:ipt:" + ipk + ":" + qr_key[:33], settings.table_qr_order_per_ip_table_per_hour),
                        ("tqr:ord:tbl:" + qr_key[:33], settings.table_qr_order_per_table_per_hour)],
                       window=timedelta(hours=1), what="orders")
    except HTTPException as e:
        raise QrError(429, "rate_limited",
                      "Too many orders from this table just now. Please ask the staff, or wait a few minutes.",
                      headers=e.headers) from None


def _place(db: Session, p: Principal, table: DiningTable | None, customer_id, order_note: str | None, lines: list[OrderLineIn]):
    """Places the guest's order and sends it to the kitchen. A table QR adds to the table's open order (a second round);
    the restaurant-wide QR places one takeaway order per scan."""
    if table is None:
        note = "QR takeaway" + (f" -- {order_note}" if order_note else "")
        order = orders_svc.create_order(db, p, OrderIn(client_uuid=uuid.uuid4(), order_type="takeaway", customer_id=customer_id, note=note, lines=lines))
        orders_svc.send_kot(db, p, order.id)
        return order
    data = OrderIn(client_uuid=uuid.uuid4(), order_type="indoor", table_id=table.id, customer_id=customer_id, note=order_note, lines=lines)
    try:
        # create_order() takes the table's row lock and checks for an open order atomically; only on its 409 do we add to that order.
        order = orders_svc.create_order(db, p, data)
    except order_rules.RuleError as e:
        if e.code != "table_has_open_order":
            raise
        order = orders_svc.add_lines(db, p, uuid.UUID(e.details["existing_order_id"]), uuid.uuid4(), lines)
    orders_svc.send_kot(db, p, order.id)
    return order


def submit_order(db: Session, ctx: Ctx, ip: str, *, guest_name: str | None, guest_phone: str | None,
                 lines: list[OrderLineIn], note: str | None) -> dict:
    """A guest's order (docs/TABLE_QR_ORDERING.md). Switch `confirm_by_staff` ON: kept as a pending request for staff (nothing goes
    to the kitchen yet). OFF: placed AND sent to the kitchen in one step, and a row with status `auto` lets the bell tell staff.
    Payment stays at the counter either way; nothing here touches billing."""
    if not ctx.cfg.ordering_enabled:
        raise inactive()
    throttle_order(ip, ctx.qr_key)
    name = clean_name(guest_name)
    phone = clean_guest_phone(guest_phone)
    if ctx.table is None and not (name or phone):
        # The restaurant-wide QR has no table to find the guest by: a takeaway order needs a name or a phone number.
        raise QrError(422, "guest_contact_required", "Enter your name or mobile number so the restaurant can call you when the order is ready.")
    order_note = clean_text(note, 300)
    outlet_id = ctx.table.outlet_id if ctx.table is not None else outlets.default_outlet(db, ctx.restaurant.id).id
    raw = [l.model_dump(mode="json", exclude={"expected_unit_price"}) for l in lines]
    if ctx.cfg.confirm_by_staff:
        g = GuestOrder(restaurant_id=ctx.restaurant.id, outlet_id=outlet_id, table_id=ctx.table.id if ctx.table is not None else None,
                       guest_name=name, guest_phone=phone, note=order_note, lines=raw, status="pending")
        db.add(g)
        db.commit()
        return {"ok": True, "id": str(g.id), "pending": True, "table": ctx.table.label if ctx.table is not None else None, "items": len(lines)}
    p = _guest_principal(db, ctx)
    customer_id = _find_or_create_customer(db, ctx.restaurant.id, name, phone)
    if not customer_id and name:  # no phone given: the name still reaches staff, just not the CRM
        order_note = f"Guest: {name}" + (f" -- {order_note}" if order_note else "")
    order = _place(db, p, ctx.table, customer_id, order_note, lines)
    g = GuestOrder(restaurant_id=ctx.restaurant.id, outlet_id=outlet_id, table_id=ctx.table.id if ctx.table is not None else None,
                   guest_name=name, guest_phone=phone, note=order_note, lines=raw, status="auto", order_id=order.id)
    db.add(g)
    db.commit()
    return {"ok": True, "id": str(g.id), "pending": False, "table": ctx.table.label if ctx.table is not None else None, "items": len(lines)}


# ------------------------------------------------------------------------------------------------ staff: guest orders
def _item_names(db: Session, ids: set) -> dict:
    return {i.id: i.name for i in db.scalars(select(MenuItem).where(MenuItem.id.in_(ids)))} if ids else {}


def list_guest_orders(db: Session, p: Principal) -> list[dict]:
    """What the bell shows: orders waiting for staff (`pending`) and QR orders that went straight to the kitchen and nobody opened yet."""
    q = select(GuestOrder).where(GuestOrder.restaurant_id == p.restaurant_id,
                                 or_(GuestOrder.status == "pending", and_(GuestOrder.status == "auto", GuestOrder.seen.is_(False))))
    allowed = list(p.outlet_ids) if getattr(p, "outlet_ids", None) is not None else None
    if allowed is not None:
        q = q.where(or_(GuestOrder.outlet_id.is_(None), GuestOrder.outlet_id.in_(allowed)))
    rows = list(db.scalars(q.order_by(GuestOrder.created_at.desc()).limit(100)))
    names = _item_names(db, {uuid.UUID(str(l["item_id"])) for r in rows for l in r.lines})
    labels = {t.id: t.label for t in db.scalars(select(DiningTable).where(DiningTable.id.in_({r.table_id for r in rows if r.table_id})))} if rows else {}
    return [{"id": str(r.id), "status": r.status, "table": labels.get(r.table_id) if r.table_id else None, "guest_name": r.guest_name,
             "guest_phone": r.guest_phone, "note": r.note, "created_at": r.created_at,
             "items": [{"name": names.get(uuid.UUID(str(l["item_id"])), "Item"), "quantity": l["quantity"]} for l in r.lines]} for r in rows]


def _typical_prep_minutes(db: Session, rid: uuid.UUID) -> int | None:
    """How long this kitchen usually takes (median of its last finished tickets, 3 to 90 min), or None when there is no history: the
    guest page shows the figure as "usually about N min" and never invents one."""
    rows = db.execute(select(Kot.created_at, Kot.done_at).where(Kot.restaurant_id == rid, Kot.done_at.is_not(None))
                      .order_by(Kot.created_at.desc()).limit(30)).all()
    mins = sorted((d - c).total_seconds() / 60 for c, d in rows if d and c)
    mins = [m for m in mins if 0.5 <= m <= 180]
    if len(mins) < 5:
        return None
    return int(min(90, max(3, round(mins[len(mins) // 2]))))


def guest_status(db: Session, ctx: Ctx, gid: uuid.UUID) -> dict:
    """What the guest's phone polls: waiting / accepted / rejected, who took it, how far the kitchen is (sent, preparing, ready), and
    once the restaurant makes the bill, the bill itself (items, total, paid, still to pay) with stage `billed` / `paid`. The id is the
    unguessable handle returned when the order was placed; it only answers for the QR's own restaurant (and table, for a table QR)."""
    g = db.get(GuestOrder, gid)
    if g is None or g.restaurant_id != ctx.restaurant.id or (ctx.table is not None and g.table_id != ctx.table.id):
        raise QrError(404, "not_found", "We could not find this order.")
    names = _item_names(db, {uuid.UUID(str(l["item_id"])) for l in g.lines})
    out: dict = {"reason": g.reason if g.status == "rejected" else None, "table": ctx.table.label if ctx.table is not None else None,
                 "placed_at": g.created_at, "items": [{"name": names.get(uuid.UUID(str(l["item_id"])), "Item"), "quantity": l["quantity"]} for l in g.lines],
                 "handled_by": None, "bill": None, "server_now": datetime.now(UTC), "accepted_at": None, "cooking_at": None, "ready_at": None,
                 "eta_minutes": None}
    if g.status == "pending":
        out["stage"] = "waiting"
        return out
    if g.status == "rejected":
        out["stage"] = "rejected"
        return out
    if g.decided_by:
        u = db.get(User, g.decided_by)
        out["handled_by"] = (u.full_name or None) if u else None
    from app.services import kitchen  # noqa: PLC0415
    kitchen.auto_finish(db, g.restaurant_id)
    k = db.scalar(select(Kot).where(Kot.order_id == g.order_id).order_by(Kot.number.desc()).limit(1)) if g.order_id else None
    ks = k.status.value if k is not None else "pending"
    auto_min = db.scalar(select(Restaurant.kitchen_auto_done_minutes).where(Restaurant.id == g.restaurant_id)) or 0
    if k is not None and ks == "pending" and k.done_at is None:  # nobody taps "preparing" in a KOT-only kitchen: an accepted ticket is cooking
        ks = "preparing"
        out["cooking_at"] = k.created_at
    out["accepted_at"] = g.decided_at or g.created_at
    if k is not None:
        if ks in ("preparing", "ready", "served"):
            out["cooking_at"] = (k.created_at if k.status.value == "pending" else k.updated_at) if ks == "preparing" else (k.updated_at if k.done_at is None else k.created_at)
        if ks in ("ready", "served"):
            out["ready_at"] = k.done_at or k.updated_at
    out["eta_minutes"] = auto_min or _typical_prep_minutes(db, g.restaurant_id)
    out["stage"] = {"preparing": "preparing", "ready": "ready", "served": "ready", "cancelled": "cancelled"}.get(ks, "kitchen")
    from app.models.core import Bill, BillLine  # noqa: PLC0415 (kept local: only the status poll needs them)
    from app.services import billing  # noqa: PLC0415
    bill = db.scalar(select(Bill).where(Bill.order_id == g.order_id, Bill.status == "active")) if g.order_id else None
    if bill is not None:
        paid = billing.paid_total(bill)
        lines = db.scalars(select(BillLine).where(BillLine.bill_id == bill.id).order_by(BillLine.position))
        due = max(Decimal("0"), bill.total - paid)
        out["bill"] = {"invoice": bill.invoice_number, "subtotal": bill.subtotal, "total": bill.total, "paid": paid, "due": due,
                       "lines": [{"name": l.description, "quantity": l.quantity, "amount": l.line_total} for l in lines]}
        out["stage"] = "paid" if due <= 0 else "billed"
    return out


def _pending(db: Session, p: Principal, gid: uuid.UUID) -> GuestOrder:
    g = db.get(GuestOrder, gid, with_for_update=True)
    if g is None or g.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Guest order not found")
    if g.status != "pending":
        raise HTTPException(409, "Someone already handled this guest order.")
    return g


def accept_guest_order(db: Session, p: Principal, gid: uuid.UUID) -> dict:
    g = _pending(db, p, gid)
    table = db.get(DiningTable, g.table_id) if g.table_id else None
    gp = Principal(user_id=_system_user(db, g.restaurant_id).id, restaurant_id=g.restaurant_id, role=Role.waiter,
                   outlet_id=g.outlet_id, outlet_ids=None, permissions=frozenset({P.ORDERS_CREATE, P.KOT_SEND}))
    customer_id = _find_or_create_customer(db, g.restaurant_id, g.guest_name, g.guest_phone)
    order_note = g.note
    if not customer_id and g.guest_name:
        order_note = f"Guest: {g.guest_name}" + (f" -- {order_note}" if order_note else "")
    lines = [OrderLineIn(**l) for l in g.lines]
    order = _place(db, gp, table, customer_id, order_note, lines)  # an error (sold out meanwhile...) leaves the request pending
    g.status, g.order_id, g.decided_by, g.decided_at, g.seen = "accepted", order.id, p.user_id, datetime.now(UTC), True
    db.commit()
    return {"id": str(g.id), "status": g.status, "order_id": str(order.id)}


def reject_guest_order(db: Session, p: Principal, gid: uuid.UUID, reason: str | None) -> dict:
    g = _pending(db, p, gid)
    g.status, g.reason, g.decided_by, g.decided_at, g.seen = "rejected", clean_text(reason, 200), p.user_id, datetime.now(UTC), True
    db.commit()
    return {"id": str(g.id), "status": g.status}


def mark_guest_orders_seen(db: Session, p: Principal, ids: list[uuid.UUID] | None) -> int:
    q = select(GuestOrder).where(GuestOrder.restaurant_id == p.restaurant_id, GuestOrder.status == "auto", GuestOrder.seen.is_(False))
    if ids is not None:
        q = q.where(GuestOrder.id.in_(ids))
    rows = list(db.scalars(q))
    for g in rows:
        g.seen = True
    db.commit()
    return len(rows)


# ------------------------------------------------------------------------------------------------ guest requests (clean table, water...)
REQUEST_KINDS = {"clean": "Clean the table", "water": "Water", "bill": "Bill please", "other": "Other"}


def _restaurant_has_waiters(db: Session, rid: uuid.UUID) -> bool:
    return db.scalar(select(func.count()).select_from(User).where(User.restaurant_id == rid, User.role == Role.waiter, User.is_active.is_(True))) > 0


def throttle_request(ip: str, qr_key: str) -> None:
    try:
        abuse.throttle([("tqr:req:ipt:" + _hk("ip", ip) + ":" + qr_key[:33], 12), ("tqr:req:tbl:" + qr_key[:33], 30)], window=timedelta(hours=1), what="requests")
    except HTTPException as e:
        raise QrError(429, "rate_limited", "Too many requests from this table just now. Please wait a few minutes.", headers=e.headers) from None


def submit_request(db: Session, ctx: Ctx, ip: str, kind: str, note: str | None) -> dict:
    """The guest asks the staff for something. Needs a table (the restaurant-wide code has no table to walk to). The same kind from the same
    table while one is still open is not duplicated. Goes to the waiter app when the restaurant has an active waiter, else to the admin bell."""
    if kind not in REQUEST_KINDS:
        raise QrError(422, "bad_request_kind", "Pick what you need.")
    if ctx.table is None:
        raise QrError(422, "table_required", "Scan the QR on your table to call the staff.")
    throttle_request(ip, ctx.qr_key)
    n = clean_text(note, 200) if kind == "other" else None
    g = db.scalar(select(GuestRequest).where(GuestRequest.restaurant_id == ctx.restaurant.id, GuestRequest.table_id == ctx.table.id,
                                             GuestRequest.kind == kind, GuestRequest.status == "open"))
    if g is None:
        g = GuestRequest(restaurant_id=ctx.restaurant.id, outlet_id=ctx.table.outlet_id, table_id=ctx.table.id, kind=kind, note=n,
                         to_waiter=_restaurant_has_waiters(db, ctx.restaurant.id), status="open")
        db.add(g)
        db.commit()
    return {"ok": True, "id": str(g.id), "status": g.status, "to_waiter": g.to_waiter}


def request_status(db: Session, ctx: Ctx, gid: uuid.UUID) -> dict:
    g = db.get(GuestRequest, gid)
    if g is None or g.restaurant_id != ctx.restaurant.id or ctx.table is None or g.table_id != ctx.table.id:
        raise QrError(404, "not_found", "Request not found.")
    return {"id": str(g.id), "kind": g.kind, "status": g.status, "to_waiter": g.to_waiter}


def list_requests(db: Session, p: Principal) -> list[dict]:
    """Every open request, for the waiter app AND the admin bell (so nothing is ever missed). `to_waiter` says whether a waiter was
    on staff when it came in: the admin bell only rings for the ones with no waiter, but always lists them all."""
    q = select(GuestRequest).where(GuestRequest.restaurant_id == p.restaurant_id, GuestRequest.status == "open")
    allowed = list(p.outlet_ids) if getattr(p, "outlet_ids", None) is not None else None
    if allowed is not None:
        q = q.where(or_(GuestRequest.outlet_id.is_(None), GuestRequest.outlet_id.in_(allowed)))
    rows = list(db.scalars(q.order_by(GuestRequest.created_at).limit(100)))
    labels = {t.id: t.label for t in db.scalars(select(DiningTable).where(DiningTable.id.in_({r.table_id for r in rows})))} if rows else {}
    return [{"id": str(r.id), "kind": r.kind, "label": REQUEST_KINDS.get(r.kind, r.kind), "note": r.note, "table": labels.get(r.table_id),
             "created_at": r.created_at, "to_waiter": r.to_waiter} for r in rows]


def done_request(db: Session, p: Principal, gid: uuid.UUID) -> dict:
    g = db.get(GuestRequest, gid, with_for_update=True)
    if g is None or g.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Request not found")
    if g.status != "done":
        g.status, g.done_by, g.done_at = "done", p.user_id, datetime.now(UTC)
        db.commit()
    return {"id": str(g.id), "status": g.status}


# ------------------------------------------------------------------------------------------------ reviews: cleaning
_CTRL = re.compile(r"[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_URL = re.compile(r"(?i)\b(?:https?://|ftp://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|in|net|org|io|co|info|biz|xyz|me|ly|app|link|site|online|shop|top|ru|cn)\b(?:/\S*)?")
_EMAILISH = re.compile(r"\S+@\S+\.\S+")
# A short list, masked whole-word (English and common romanised Hindi). The point is to keep the owner's list readable, not to judge.
_PROFANE = ("fuck", "fucking", "fucker", "shit", "bitch", "bastard", "asshole", "cunt", "dick", "motherfucker",
            "madarchod", "maderchod", "bhenchod", "behenchod", "bhanchod", "chutiya", "chutiye", "gandu", "bhosdike", "bhosadike",
            "harami", "haramkhor", "randi", "kutta", "kamina", "kamine", "saala", "saale")
_PROFANE_RX = re.compile(r"(?i)\b(" + "|".join(_PROFANE) + r")\b")


def clean_text(v: str | None, limit: int, *, strip_contacts: bool = False) -> str | None:
    if v is None:
        return None
    t = _CTRL.sub("", str(v))
    t = _URL.sub("", t)
    if strip_contacts:
        t = _EMAILISH.sub("", t)
    t = _PROFANE_RX.sub(lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1), t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n\s*(\n\s*)+", "\n\n", t).strip()  # at most one blank line in a row
    return t[:limit] or None


def clean_name(v: str | None) -> str | None:
    t = clean_text(v, 80, strip_contacts=True)
    if not t:
        return None
    t = re.sub(r"[^\w .'\-\u0900-\u097F]", "", t.replace("\n", " ")).strip()  # letters (Latin, Devanagari), space . ' -
    t = re.sub(r"\d", "", t).strip()
    return t[:80] or None


def clean_contact(v: str | None) -> str | None:
    """'' -> None. An e-mail (lower case) or an Indian mobile number as +91XXXXXXXXXX; anything else is 422."""
    t = (v or "").strip()
    if not t:
        return None
    if "@" in t:
        t = t.lower()
        if len(t) <= 120 and re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", t):
            return t
    else:
        d = re.sub(r"[\s()-]", "", t)
        d = d.removeprefix("+")
        if d.startswith("91") and len(d) == 12:
            d = d[2:]
        elif d.startswith("0") and len(d) == 11:
            d = d[1:]
        if re.fullmatch(r"[6-9]\d{9}", d):
            return "+91" + d
    raise QrError(422, "invalid_contact", "Enter a 10-digit mobile number or an email address, or leave it empty.")


# ------------------------------------------------------------------------------------------------ reviews: submit
def _hk(*parts: str) -> str:
    """Keyed hash for abuse counter keys: no raw IP address is ever stored."""
    return hmac.new(_key(), "|".join(parts).encode(), hashlib.sha256).hexdigest()[:24]


def throttle_lookup_miss(ip: str) -> None:
    """Invalid / inactive review tokens per IP: after review_lookup_per_ip_per_minute, 429 for the rest of the minute."""
    n = abuse.hit("tqr:miss:" + _hk("ip", ip), window=timedelta(minutes=1),
                  limit=settings.review_lookup_per_ip_per_minute + 1)
    if n > settings.review_lookup_per_ip_per_minute:
        raise QrError(429, "rate_limited", "Too many tries. Please wait a minute.", headers={"Retry-After": "60"})


def submit_review(db: Session, ctx: Ctx, ip: str, *, rating: int, comment: str | None, name: str | None,
                  contact: str | None, honeypot: str | None) -> dict:
    ipk = _hk("ip", ip)
    try:
        abuse.throttle([("tqr:rv:ipt:" + ipk + ":" + ctx.qr_key[:33], settings.review_per_ip_table_per_hour),
                        ("tqr:rv:ip:" + ipk, settings.review_per_ip_per_hour),
                        ("tqr:rv:qr:" + ctx.qr_key[:33], settings.review_per_table_per_hour)],
                       window=timedelta(hours=1), what="reviews")
    except HTTPException as e:
        raise QrError(429, "rate_limited", "Thank you! We already have your review. Please try again later.",
                      headers=e.headers) from None
    thanks = {"ok": True, "google_review_url": ctx.cfg.google_review_url if rating == 5 else None}
    if (honeypot or "").strip():  # a bot filled the hidden field: same answer, nothing stored
        return thanks
    c = clean_text(comment, REVIEW_COMMENT_MAX)
    n = clean_name(name)
    k = clean_contact(contact)
    dup = "tqr:rv:dup:" + _hk(ipk, ctx.qr_key, str(rating), (c or "").lower())
    if abuse.hit(dup, window=timedelta(hours=1), limit=10**6) > 1:  # the same review again (double tap, resend): stored once
        return thanks
    t = ctx.table
    db.add(TableReview(restaurant_id=ctx.restaurant.id, outlet_id=t.outlet_id if t is not None else None,
                       table_id=t.id if t is not None else None, table_label=t.label if t is not None else None,
                       rating=rating, comment=c, guest_name=n, guest_contact=k))
    db.commit()
    return thanks


# ------------------------------------------------------------------------------------------------ reviews: owner side
def _local_range(tz: str, d_from: date | None, d_to: date | None):
    z = ZoneInfo(tz or "Asia/Kolkata")
    lo = datetime.combine(d_from, dtime.min, z) if d_from else None
    hi = datetime.combine(d_to + timedelta(days=1), dtime.min, z) if d_to else None
    return lo, hi


def review_filter(rid: uuid.UUID, tz: str, *, outlet_ids: list[uuid.UUID] | None, table: str | None,
                  rating: int | None, min_rating: int | None, max_rating: int | None,
                  date_from: date | None, date_to: date | None) -> list:
    conds = [TableReview.restaurant_id == rid]
    if outlet_ids is not None:
        conds.append(or_(TableReview.outlet_id.in_(outlet_ids), TableReview.outlet_id.is_(None)))
    if table == "general":
        conds.append(TableReview.table_id.is_(None))
    elif table:
        try:
            conds.append(TableReview.table_id == uuid.UUID(table))
        except ValueError:
            raise QrError(422, "invalid_table", "Unknown table filter") from None
    if rating is not None:
        conds.append(TableReview.rating == rating)
    if min_rating is not None:
        conds.append(TableReview.rating >= min_rating)
    if max_rating is not None:
        conds.append(TableReview.rating <= max_rating)
    lo, hi = _local_range(tz, date_from, date_to)
    if lo is not None:
        conds.append(TableReview.created_at >= lo)
    if hi is not None:
        conds.append(TableReview.created_at < hi)
    return conds


def review_out(rv: TableReview) -> dict:
    return {"id": str(rv.id), "created_at": rv.created_at.isoformat() if rv.created_at else None, "rating": rv.rating,
            "comment": rv.comment, "guest_name": rv.guest_name, "guest_contact": rv.guest_contact,
            "table_id": str(rv.table_id) if rv.table_id else None, "table_label": rv.table_label,
            "read": rv.read_at is not None}


def list_reviews(db: Session, rid: uuid.UUID, conds: list, *, limit: int, offset: int) -> dict:
    where = and_(*conds)
    rows = db.scalars(select(TableReview).where(where).order_by(TableReview.created_at.desc(), TableReview.id.desc())
                      .limit(limit).offset(offset)).all()
    count, avg = db.execute(select(func.count(), func.avg(TableReview.rating)).where(where)).one()
    dist = dict(db.execute(select(TableReview.rating, func.count()).where(where).group_by(TableReview.rating)).all())
    per = db.execute(select(TableReview.table_id, func.max(TableReview.table_label), func.count(), func.avg(TableReview.rating))
                     .where(where).group_by(TableReview.table_id)).all()
    labels = {t.id: t.label for t in db.scalars(select(DiningTable).where(DiningTable.restaurant_id == rid))}
    per_table = sorted(({"table_id": str(tid) if tid else None, "table_label": (labels.get(tid) or lbl) if tid else None,
                         "count": n, "average": round(float(a), 2)} for tid, lbl, n, a in per),
                       key=lambda x: (x["table_label"] is None, (x["table_label"] or "").lower()))
    items = [review_out(r) for r in rows]
    for it in items:  # show the table's current name (renamed tables), falling back to the label it had then
        if it["table_id"]:
            it["table_label"] = labels.get(uuid.UUID(it["table_id"])) or it["table_label"]
    return {"items": items, "total": int(count), "average": round(float(avg), 2) if avg is not None else None,
            "distribution": {str(k): int(dist.get(k, 0)) for k in range(1, 6)}, "per_table": per_table,
            "unread_low": unread_low(db, rid)}


def unread_low(db: Session, rid: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(TableReview).where(
        TableReview.restaurant_id == rid, TableReview.rating <= LOW_RATING, TableReview.read_at.is_(None))) or 0)


def mark_read(db: Session, rid: uuid.UUID, ids: list[uuid.UUID] | None) -> int:
    q = select(TableReview).where(TableReview.restaurant_id == rid, TableReview.read_at.is_(None))
    if ids is not None:
        q = q.where(TableReview.id.in_(ids or [uuid.uuid4()]))
    now = datetime.now(UTC)
    rows = db.scalars(q).all()
    for r in rows:
        r.read_at = now
    db.commit()
    return len(rows)
