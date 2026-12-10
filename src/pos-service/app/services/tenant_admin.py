"""Platform staff tools (called by platform-core through /internal/provision, never by a restaurant user): a restaurant's sales
summary for a date range, and the audited "clean test data" reset (docs/SUPER_ADMIN_CONTROL.md)."""
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.tenancy import bind_tenant
from app.models.core import Restaurant


def _num(v) -> str:
    return str(Decimal(v or 0).quantize(Decimal("0.01")))


def sales_summary(db: Session, tenant_id: uuid.UUID, start: date | None, end: date | None) -> dict:
    """Active bills only (voided and superseded ones are not sales). Days are the restaurant's local days, inclusive."""
    bind_tenant(db, tenant_id)
    r = db.get(Restaurant, tenant_id)
    if r is None:
        raise HTTPException(404, "Tenant not found")
    tz = ZoneInfo(r.timezone or "Asia/Kolkata")
    end = end or datetime.now(tz).date()
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 366:
        raise HTTPException(422, "Pick a range of at most 366 days.")
    lo = datetime.combine(start, datetime.min.time(), tz)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), tz)
    p = {"rid": tenant_id, "lo": lo, "hi": hi, "tz": r.timezone or "Asia/Kolkata"}
    base = "FROM bills b WHERE b.restaurant_id = :rid AND b.status = 'active' AND COALESCE(b.sale_at, b.finalized_at) >= :lo AND COALESCE(b.sale_at, b.finalized_at) < :hi"
    n, sales, tax = db.execute(text(f"SELECT count(*), COALESCE(sum(b.total),0), COALESCE(sum(b.tax_amount),0) {base}"), p).one()
    days = db.execute(text(f"SELECT (COALESCE(b.sale_at, b.finalized_at) AT TIME ZONE :tz)::date AS d, count(*), COALESCE(sum(b.total),0) {base} GROUP BY 1 ORDER BY 1"), p).all()
    top = db.execute(text(f"""SELECT l.description, sum(l.quantity) AS qty, COALESCE(sum(l.line_total),0) AS amt
        FROM bill_lines l JOIN bills b ON b.id = l.bill_id WHERE b.restaurant_id = :rid AND b.status = 'active'
        AND COALESCE(b.sale_at, b.finalized_at) >= :lo AND COALESCE(b.sale_at, b.finalized_at) < :hi
        GROUP BY l.description ORDER BY qty DESC, amt DESC LIMIT 10"""), p).all()
    pays = db.execute(text("""SELECT pm.method::text, count(*), COALESCE(sum(pm.amount),0) FROM payments pm JOIN bills b ON b.id = pm.bill_id
        WHERE b.restaurant_id = :rid AND b.status = 'active' AND pm.method <> 'credit_note'
        AND COALESCE(b.sale_at, b.finalized_at) >= :lo AND COALESCE(b.sale_at, b.finalized_at) < :hi GROUP BY 1 ORDER BY 3 DESC"""), p).all()
    unpaid = db.execute(text(f"""SELECT count(*), COALESCE(sum(b.total - COALESCE((SELECT sum(amount) FROM payments x WHERE x.bill_id = b.id), 0)),0)
        {base} AND b.total > COALESCE((SELECT sum(amount) FROM payments x WHERE x.bill_id = b.id), 0)"""), p).one()
    outlets = db.execute(text(f"SELECT o.name, count(*), COALESCE(sum(b.total),0) FROM bills b JOIN outlets o ON o.id = b.outlet_id WHERE b.restaurant_id = :rid AND b.status = 'active' AND COALESCE(b.sale_at, b.finalized_at) >= :lo AND COALESCE(b.sale_at, b.finalized_at) < :hi GROUP BY o.name ORDER BY 3 DESC"), p).all()
    return {"tenant_id": str(tenant_id), "name": r.name, "currency": r.currency, "from": start.isoformat(), "to": end.isoformat(),
            "bills": n, "sales": _num(sales), "tax": _num(tax), "average_bill": _num(Decimal(sales) / n) if n else "0.00",
            "unpaid": {"bills": unpaid[0], "amount": _num(unpaid[1])},
            "by_day": [{"date": d.isoformat(), "bills": c, "sales": _num(s)} for d, c, s in days],
            "top_items": [{"name": nme, "quantity": int(q), "amount": _num(a)} for nme, q, a in top],
            "by_payment": [{"method": m, "payments": c, "amount": _num(a)} for m, c, a in pays],
            "by_outlet": [{"outlet": o, "bills": c, "sales": _num(s)} for o, c, s in outlets]}


def list_orders(db: Session, tenant_id: uuid.UUID, start: date | None, end: date | None, limit: int = 200) -> dict:
    """Orders (with their bill, if any) newest first, for the Super Admin picker of "delete these bills". Local days, inclusive."""
    bind_tenant(db, tenant_id)
    r = db.get(Restaurant, tenant_id)
    if r is None:
        raise HTTPException(404, "Tenant not found")
    tz = ZoneInfo(r.timezone or "Asia/Kolkata")
    end = end or datetime.now(tz).date()
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 366:
        raise HTTPException(422, "Pick a range of at most 366 days.")
    p = {"rid": tenant_id, "lo": datetime.combine(start, datetime.min.time(), tz),
         "hi": datetime.combine(end + timedelta(days=1), datetime.min.time(), tz), "lim": max(1, min(limit, 500))}
    rows = db.execute(text("""
        SELECT o.id, o.created_at, o.order_type::text, o.status::text, o.token_number, ou.name,
               b.id, b.invoice_number, b.total, b.status,
               COALESCE((SELECT sum(amount) FROM payments x WHERE x.bill_id = b.id), 0),
               (SELECT string_agg(l.name || ' x' || l.quantity, ', ' ORDER BY l.name) FROM (
                   SELECT ol.*, mi.name FROM order_lines ol JOIN menu_items mi ON mi.id = ol.item_id WHERE ol.order_id = o.id LIMIT 4) l)
        FROM orders o JOIN outlets ou ON ou.id = o.outlet_id
        LEFT JOIN bills b ON b.order_id = o.id AND b.amends_bill_id IS NULL
        WHERE o.restaurant_id = :rid AND o.created_at >= :lo AND o.created_at < :hi
        ORDER BY o.created_at DESC LIMIT :lim"""), p).all()
    return {"tenant_id": str(tenant_id), "from": start.isoformat(), "to": end.isoformat(), "items": [
        {"order_id": str(o), "created_at": c.isoformat(), "order_type": t, "status": st, "token": tok, "outlet": out,
         "items": its, "bill": None if bid is None else {"id": str(bid), "invoice": inv, "total": _num(tot), "status": bst, "paid": _num(paid)}}
        for o, c, t, st, tok, out, bid, inv, tot, bst, paid, its in rows]}


_TAIL = re.compile(r"(\d{2})(\d{2})[/-](\d+)$")  # INV/2526/000042 or I<prefix>-2526-000042 -> (25, 26, 42)


def _rewind_counters(db: Session, tenant_id: uuid.UUID, outlet_ids: set) -> dict:
    """Puts a counter back ONLY where the deleted numbers were the newest ones: last_number becomes the highest number still in use.
    KOT: the highest remaining KOT of the outlet. Invoices: the highest remaining invoice of that financial year (skipped for an
    outlet when an invoice number cannot be read). A number deleted from the middle stays a gap (gap-free numbering cannot be
    restored without renumbering invoices)."""
    out = {"kot": 0, "invoice": 0}
    for oid in outlet_ids:
        mx = db.execute(text("SELECT COALESCE(max(number), 0) FROM kot_tickets WHERE outlet_id = :o"), {"o": oid}).scalar()
        out["kot"] += db.execute(text("UPDATE invoice_sequences SET last_number = :m WHERE outlet_id = :o AND kind = 'KOT' AND last_number > :m"),
                                 {"m": mx, "o": oid}).rowcount
        nums = [r[0] for r in db.execute(text("SELECT invoice_number FROM bills WHERE outlet_id = :o AND amends_bill_id IS NULL"), {"o": oid})]
        best: dict[int, int] = {}
        ok = True
        for n in nums:
            m = _TAIL.search(n or "")
            if not m:
                ok = False
                break
            fy = 2000 + int(m.group(1))
            best[fy] = max(best.get(fy, 0), int(m.group(3)))
        if not ok:
            continue
        for seq_id, year, last in db.execute(text("SELECT id, year, last_number FROM invoice_sequences WHERE outlet_id = :o AND kind = 'INV'"), {"o": oid}).all():
            want = best.get(year, 0)
            if want < last:
                db.execute(text("UPDATE invoice_sequences SET last_number = :w WHERE id = :i"), {"w": want, "i": seq_id})
                out["invoice"] += 1
    return out


def erase_orders(db: Session, tenant_id: uuid.UUID, ids: list[uuid.UUID], allow_closed_z: bool = False) -> tuple[dict, dict]:
    """The deletion itself (no commit, no audit: the caller does both). `ids` are distinct order ids of this tenant, already bound.
    Returns (rows deleted per table, counters put back). A bill inside a CLOSED Z report refuses the whole call (409) unless
    `allow_closed_z`: then the Z report itself stays as it was saved."""
    p = {"rid": tenant_id, "ids": ids}
    found = db.execute(text("SELECT id, outlet_id FROM orders WHERE restaurant_id = :rid AND id = ANY(CAST(:ids AS uuid[]))"), p).all()
    if len(found) != len(ids):
        raise HTTPException(404, "One of the chosen orders was not found.")
    outlets = {o for _, o in found}
    # a merged-into order or a self reference must go with the set, never dangle
    ref = db.execute(text("SELECT count(*) FROM orders WHERE restaurant_id = :rid AND merged_into_order_id = ANY(CAST(:ids AS uuid[])) AND NOT (id = ANY(CAST(:ids AS uuid[])))"), p).scalar()
    if ref:
        raise HTTPException(409, "Another order was merged into one of these. Choose that order too.")
    z = db.execute(text("""SELECT b.invoice_number, z.number FROM bills b JOIN z_reports z ON z.outlet_id = b.outlet_id
        AND b.finalized_at >= z.period_from AND b.finalized_at < z.period_to
        WHERE b.order_id = ANY(CAST(:ids AS uuid[])) LIMIT 3"""), p).all()
    if z and not allow_closed_z:
        raise HTTPException(409, "Bill " + ", ".join(f"{i} (Z report {n})" for i, n in z) + " is already inside a closed Z report, which is a frozen record. Nothing was deleted.")
    steps = [
        ("refunds", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[]))) OR replacement_bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"),
        ("online_payments", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"), ("payments", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"),
        ("bill_credits", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"), ("billing_usage_outbox", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"),
        ("whatsapp_outbox", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"), ("bill_lines", "bill_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"),
        ("print_jobs", "ref_id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[]))) OR ref_id IN (SELECT id FROM kot_tickets WHERE order_id = ANY(CAST(:ids AS uuid[]))) OR ref_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"),
        ("voice_commits", "order_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"), ("delivery_outbox", "order_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"),
        ("delivery_orders", "order_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"),
    ]
    deleted = {}
    for table, where in steps:
        deleted[table] = db.execute(text(f"DELETE FROM {table} WHERE restaurant_id = :rid AND ({where})") if table != "bill_lines" else text(f"DELETE FROM {table} WHERE {where}"), p).rowcount
    db.execute(text("UPDATE bills SET amends_bill_id = NULL, superseded_by_bill_id = NULL WHERE id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"), p)
    deleted["bills"] = db.execute(text("DELETE FROM bills WHERE id IN (SELECT id FROM bills WHERE order_id = ANY(CAST(:ids AS uuid[])))"), p).rowcount
    deleted["kot_tickets"] = db.execute(text("DELETE FROM kot_tickets WHERE id IN (SELECT id FROM kot_tickets WHERE order_id = ANY(CAST(:ids AS uuid[])))"), p).rowcount
    deleted["order_lines"] = db.execute(text("DELETE FROM order_lines WHERE order_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"), p).rowcount
    db.execute(text("UPDATE reservations SET order_id = NULL WHERE order_id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"), p)
    deleted["orders"] = db.execute(text("DELETE FROM orders WHERE id IN (SELECT id FROM orders WHERE id = ANY(CAST(:ids AS uuid[])))"), p).rowcount
    rewound = _rewind_counters(db, tenant_id, outlets)
    return deleted, rewound


def delete_orders(db: Session, tenant_id: uuid.UUID, order_ids: list[uuid.UUID], confirm_name: str, reason: str) -> dict:
    """Deletes the chosen orders and everything that hangs on them: bills (and their corrections), bill lines, payments, refunds,
    online payments, udhaar tags, KOTs, print jobs, WhatsApp / usage rows. Other orders are untouched. One transaction. Refused when a
    chosen bill is inside a CLOSED Z report (the report is a frozen record). Stock that these sales used is NOT returned: fix it
    with a stock count. KOT / invoice counters are put back only when the deleted numbers were the newest."""
    bind_tenant(db, tenant_id)
    r = db.get(Restaurant, tenant_id)
    if r is None:
        raise HTTPException(404, "Tenant not found")
    if (confirm_name or "").strip() != r.name.strip():
        raise HTTPException(422, "The name does not match this restaurant. Nothing was deleted.")
    if len((reason or "").strip()) < 5:
        raise HTTPException(422, "Give a reason (at least 5 characters).")
    ids = list(dict.fromkeys(order_ids))
    if not ids or len(ids) > 200:
        raise HTTPException(422, "Choose between 1 and 200 orders.")
    deleted, rewound = erase_orders(db, tenant_id, ids)
    from app.models.core import AuditLog
    db.add(AuditLog(restaurant_id=tenant_id, user_id=None, action="platform.delete_orders", entity="restaurant", entity_id=str(tenant_id),
                    detail={"reason": reason.strip()[:300], "orders": [str(i) for i in ids], "deleted": deleted, "counters_rewound": rewound}))
    db.commit()
    return {"tenant_id": str(tenant_id), "deleted": deleted, "counters_rewound": rewound}
