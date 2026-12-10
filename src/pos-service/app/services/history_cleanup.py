"""Manage > Restaurant > Order history: the owner deletes paid sales by payment method and date range.

An order is picked when its bill was posted inside the range (restaurant local days, inclusive) and EVERY payment on it (credit notes
of a corrected bill ignored) used one of the chosen methods: a bill paid half cash, half UPI is not touched by "UPI only", so one
choice never removes money of another. What goes is exactly what the platform's audited reset removes (tenant_admin.erase_orders:
bills and their corrections, payments, refunds, KOTs, print jobs ...). Reports and the Manage overview are computed from bills, so
the sales figures (day, month, year) fall by themselves. Stock the sales used is NOT returned (fix it with a stock count). A bill inside a
CLOSED Z report stops the delete unless the owner chooses to include those days: the Z report then stays as it was saved.
"""
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.models.core import Restaurant, User
from app.services import accounts, audit, staff_accounts, tenant_admin

METHODS = ("cash", "card", "upi", "other")
MAX_ORDERS = 5000
MAX_DAYS = 800


def _window(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> tuple[datetime, datetime]:
    r = db.get(Restaurant, tenant_id)
    tz = ZoneInfo((r.timezone if r else None) or "Asia/Kolkata")
    if start > end:
        raise HTTPException(422, "The start date is after the end date.")
    if (end - start).days > MAX_DAYS:
        raise HTTPException(422, f"Pick a range of at most {MAX_DAYS} days.")
    return datetime.combine(start, datetime.min.time(), tz), datetime.combine(end + timedelta(days=1), datetime.min.time(), tz)


def _methods(methods: list[str]) -> list[str]:
    m = sorted(set(methods or []))
    if not m or any(x not in METHODS for x in m):
        raise HTTPException(422, "Choose at least one payment method: " + ", ".join(METHODS) + ".")
    return m


_PICK = """
WITH root AS (
  SELECT o.id AS order_id, b.id AS bill_id, b.invoice_number, b.finalized_at, b.outlet_id, o.order_type::text AS otype, o.token_number, dt.label AS table_label,
         (SELECT array_agg(DISTINCT p.method::text) FROM payments p WHERE p.bill_id IN (SELECT id FROM bills WHERE order_id = o.id) AND p.method::text <> 'credit_note') AS methods,
         (SELECT COALESCE(sum(p.amount), 0) FROM payments p WHERE p.bill_id IN (SELECT id FROM bills WHERE order_id = o.id) AND p.method::text <> 'credit_note') AS paid
    FROM orders o JOIN bills b ON b.order_id = o.id AND b.amends_bill_id IS NULL LEFT JOIN dining_tables dt ON dt.id = o.table_id
   WHERE o.restaurant_id = :rid AND b.finalized_at >= :lo AND b.finalized_at < :hi)
SELECT order_id, bill_id, invoice_number, finalized_at, outlet_id, methods, paid, otype, token_number, table_label,
       EXISTS (SELECT 1 FROM z_reports z WHERE z.outlet_id = root.outlet_id AND root.finalized_at >= z.period_from AND root.finalized_at < z.period_to) AS in_z
  FROM root WHERE methods IS NOT NULL AND methods && CAST(:sel AS text[])
"""


def _scan(db: Session, tenant_id: uuid.UUID, start: date, end: date, methods: list[str]) -> dict:
    lo, hi = _window(db, tenant_id, start, end)
    sel = _methods(methods)
    rows = db.execute(text(_PICK), {"rid": tenant_id, "lo": lo, "hi": hi, "sel": sel}).all()
    picked, mixed, per_method, total, closed = [], 0, {m: Decimal(0) for m in sel}, Decimal(0), 0
    items = []
    for order_id, _bill, inv, fin, _outlet, ms, paid, otype, token, label, in_z in rows:
        if not set(ms) <= set(sel):
            mixed += 1  # also paid with a method that was not chosen: left alone
            continue
        picked.append((order_id, in_z))
        total += Decimal(paid or 0)
        closed += 1 if in_z else 0
        if len(ms) == 1:
            per_method[ms[0]] += Decimal(paid or 0)
        where = f"Table {label}" if label else ("Token " + str(token) if token else (otype or "").replace("_", " ").capitalize())
        items.append({"order_id": str(order_id), "at": fin.isoformat(), "invoice": inv, "where": where, "amount": str(Decimal(paid or 0).quantize(Decimal("0.01"))),
                      "methods": ms, "closed_day": bool(in_z)})
    items.sort(key=lambda x: x["at"], reverse=True)
    return {"ids": [i for i, _ in picked], "in_closed_z": closed, "mixed_skipped": mixed, "total": total, "per_method": per_method,
            "methods": sel, "from": start, "to": end, "items": items, "closed_ids": {i for i, z in picked if z}}


def preview(db: Session, tenant_id: uuid.UUID, start: date, end: date, methods: list[str]) -> dict:
    s = _scan(db, tenant_id, start, end, methods)
    return {"orders": len(s["ids"]), "total": str(s["total"].quantize(Decimal("0.01"))),
            "per_method": {m: str(v.quantize(Decimal("0.01"))) for m, v in s["per_method"].items()},
            "in_closed_z": s["in_closed_z"], "mixed_skipped": s["mixed_skipped"], "too_many": len(s["ids"]) > MAX_ORDERS,
            "methods": s["methods"], "from": start.isoformat(), "to": end.isoformat(), "items": s["items"][:MAX_ORDERS]}


def detail(db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    """One paid order as it was billed (what the owner needs to recognise it before deleting): items, customer, cashier, totals, payments."""
    from app.models.core import Bill, Order, OrderLine, Payment
    o = db.scalar(select(Order).where(Order.id == order_id, Order.restaurant_id == tenant_id))
    bill = o and db.scalar(select(Bill).where(Bill.order_id == o.id, Bill.amends_bill_id.is_(None)))
    if not o or not bill:
        raise HTTPException(404, "Order not found.")
    lines = db.scalars(select(OrderLine).where(OrderLine.order_id == o.id).order_by(OrderLine.position, OrderLine.id)).all()
    bill_ids = [b for b in db.scalars(select(Bill.id).where(Bill.order_id == o.id))]
    pays = db.scalars(select(Payment).where(Payment.bill_id.in_(bill_ids)).order_by(Payment.created_at)).all()
    money = lambda v: str(Decimal(v or 0).quantize(Decimal("0.01")))  # noqa: E731
    return {"order_id": str(o.id), "invoice": bill.invoice_number, "at": bill.finalized_at.isoformat(), "status": bill.status,
            "where": bill.table_label and f"Table {bill.table_label}" or (f"Token {o.token_number}" if o.token_number else (bill.order_type or "").replace("_", " ").capitalize()),
            "customer_name": bill.customer_name, "customer_phone": bill.customer_phone, "cashier": bill.cashier_name, "note": o.note,
            "lines": [{"name": l.item_name, "quantity": l.quantity, "unit_price": money(l.unit_price), "amount": money(Decimal(l.unit_price) * l.quantity), "note": l.note}
                      for l in lines],
            "subtotal": money(bill.subtotal), "discount": money(bill.discount_amount), "service_charge": money(bill.service_charge_amount),
            "tax": money(bill.tax_amount), "tax_name": bill.tax_name, "total": money(bill.total), "currency": bill.currency,
            "payments": [{"method": x.method.value if hasattr(x.method, "value") else str(x.method), "amount": money(x.amount), "at": x.created_at.isoformat()} for x in pays]}


def delete(db: Session, p, start: date, end: date, methods: list[str], password: str, include_closed_days: bool, ip: str = "unknown",
           order_ids: list[uuid.UUID] | None = None) -> dict:
    u = db.get(User, p.user_id)
    key = staff_accounts.throttle_key_of(u)  # shares the sign-in budget: a stolen session cannot guess the password here
    wait = accounts.retry_after(db, key, ip)
    if wait:
        raise HTTPException(429, "Too many failed attempts. Try again later.", headers={"Retry-After": str(wait)})
    if not password or not verify_password(password, u.password_hash):
        accounts.record_failure(db, key, ip)
        raise HTTPException(403, "The password is not correct. Nothing was deleted.")
    s = _scan(db, p.restaurant_id, start, end, methods)
    ids = s["ids"]
    if order_ids is not None:  # the owner unticked some in the list: only the ticked ones that still match the choice go
        keep = set(order_ids)
        ids = [i for i in ids if i in keep]
        s["in_closed_z"] = sum(1 for i in ids if i in s["closed_ids"])
        chosen = {str(i) for i in ids}
        s["total"] = sum((Decimal(x["amount"]) for x in s["items"] if x["order_id"] in chosen), Decimal(0))
    if not ids:
        raise HTTPException(404, "No orders match this choice. Nothing was deleted.")
    if len(ids) > MAX_ORDERS:
        raise HTTPException(422, f"That is {len(ids)} orders: pick a shorter range (at most {MAX_ORDERS} at a time).")
    if s["in_closed_z"] and not include_closed_days:
        raise HTTPException(409, f"{s['in_closed_z']} of these sales are inside days already closed with a Z report (a saved record). "
                                 "Nothing was deleted. Tick 'include closed days' to delete them too.")
    # a merged-away order of a picked one must go with it (the chain of merges, never dangling)
    seen = set(ids)
    frontier = list(ids)
    while frontier:
        more = [r[0] for r in db.execute(text("SELECT id FROM orders WHERE restaurant_id = :rid AND merged_into_order_id = ANY(CAST(:ids AS uuid[]))"),
                                         {"rid": p.restaurant_id, "ids": frontier}).all() if r[0] not in seen]
        seen.update(more)
        frontier = more
    ids = list(dict.fromkeys(list(ids) + [i for i in seen if i not in set(ids)]))
    deleted, rewound = tenant_admin.erase_orders(db, p.restaurant_id, ids, allow_closed_z=include_closed_days)
    audit.record(db, p, "orders.delete_history", "restaurant", p.restaurant_id, {
        "from": start.isoformat(), "to": end.isoformat(), "methods": s["methods"], "orders": len(ids), "total": str(s["total"]),
        "included_closed_days": include_closed_days, "closed_z_sales": s["in_closed_z"], "deleted": deleted, "counters_rewound": rewound,
        "order_ids": [str(i) for i in ids[:500]]})
    db.commit()
    return {"deleted_orders": deleted.get("orders", 0), "total": str(s["total"].quantize(Decimal("0.01"))), "deleted": deleted, "counters_rewound": rewound}
