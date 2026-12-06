"""Udhaar / khata (docs/CREDIT_KHATA.md). A bill on credit = an unpaid bill tagged with the customer who owes it; collecting dues
= normal payments on those bills, oldest first. No payment method, Z-report or invoice sequence is touched."""
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.core import Bill, BillLine, Customer, Payment, PaymentMethod
from app.models.credit import BillCredit
from app.services import audit, billing
from app.services import outlets as outlets_svc

ZERO = Decimal("0")
CREDIT_NS = uuid.UUID("5d0c7a64-3a52-4f0e-9a0b-6b8f0a7c1e11")


def _phone(v: str | None) -> str | None:
    d = "".join(ch for ch in (v or "") if ch.isdigit())
    if not d:
        return None
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) != 10 or d[0] not in "6789":
        raise HTTPException(422, "Enter a 10-digit mobile number.")
    return "+91" + d


def resolve_customer(db: Session, p, customer_id: uuid.UUID | None, name: str | None, phone: str | None) -> Customer:
    """An existing customer, or one found / created by phone. A khata needs a name AND a number: that is who gets the reminder."""
    if customer_id is not None:
        c = db.get(Customer, customer_id)
        if c is None or c.restaurant_id != p.restaurant_id:
            raise HTTPException(404, "Customer not found")
        return c
    ph = _phone(phone)
    nm = " ".join((name or "").split())[:200] or None
    if not ph or not nm:
        raise HTTPException(422, "Udhaar needs the customer's name and mobile number.")
    c = db.scalar(select(Customer).where(Customer.restaurant_id == p.restaurant_id, Customer.phone == ph))
    if c is None:
        c = Customer(restaurant_id=p.restaurant_id, name=nm, phone=ph)
        db.add(c)
        db.flush()
    elif not c.name:
        c.name = nm
    return c


def _due(bill: Bill) -> Decimal:
    return max(ZERO, bill.total - billing.paid_total(bill))


def put_on_credit(db: Session, p, bill_id: uuid.UUID, customer: Customer, note: str | None) -> dict:
    bill = db.get(Bill, bill_id, with_for_update=True, populate_existing=True)
    if bill is None or bill.restaurant_id != p.restaurant_id or not outlets_svc.visible(p, bill):
        raise HTTPException(404, "Bill not found")
    if bill.status != "active":
        raise HTTPException(409, "This bill was cancelled or replaced. Use the new bill.")
    db.expire(bill, ["payments", "refunds"])
    existing = db.get(BillCredit, bill.id)
    if existing is not None:
        if existing.customer_id == customer.id:
            return {"bill_id": bill.id, "customer_id": customer.id, "due": _due(bill)}  # idempotent
        raise HTTPException(409, "This bill is already on another customer's khata.")
    due = _due(bill)
    if due <= 0:
        raise HTTPException(409, "This bill is already fully paid.")
    db.add(BillCredit(bill_id=bill.id, restaurant_id=p.restaurant_id, outlet_id=bill.outlet_id, customer_id=customer.id,
                      note=(note or "").strip()[:200] or None, created_by=p.user_id))
    audit.record(db, p, "credit.charge", "bill", bill.id, {"customer_id": str(customer.id), "due": str(due)})
    db.commit()
    return {"bill_id": bill.id, "customer_id": customer.id, "due": due}


def receipt_info(db: Session, bill: Bill) -> dict | None:
    """For the bill slip: set when this bill is on a customer's khata. `due` = what is still owed on this bill, `total_due` =
    everything that customer owes across all their khata bills (the 'remaining due' printed under the bill)."""
    if db is None:
        return None
    bc = db.get(BillCredit, bill.id)
    if bc is None:
        return None
    c = db.get(Customer, bc.customer_id)
    total = sum((_due(b) for _, b in _credit_rows(db, bill.restaurant_id, bc.customer_id)), ZERO)
    return {"name": (c.name if c else None), "due": _due(bill), "total_due": total}


def _credit_rows(db: Session, rid: uuid.UUID, customer_id: uuid.UUID | None = None):
    q = (select(BillCredit, Bill).join(Bill, Bill.id == BillCredit.bill_id)
         .where(BillCredit.restaurant_id == rid, Bill.status == "active"))
    if customer_id is not None:
        q = q.where(BillCredit.customer_id == customer_id)
    return db.execute(q.order_by(Bill.finalized_at, Bill.invoice_number)).all()


def customers_with_dues(db: Session, p) -> list[dict]:
    """Every customer with an unpaid khata bill (balance, bills, oldest date), plus the customers added to the khata by hand
    (balance 0, no bills yet). Settled customers that were never added by hand are not listed."""
    out: dict[uuid.UUID, dict] = {}
    for bc, bill in _credit_rows(db, p.restaurant_id):
        due = _due(bill)
        if due <= 0:
            continue
        row = out.setdefault(bc.customer_id, {"customer_id": bc.customer_id, "balance": ZERO, "bills": 0, "oldest": bill.finalized_at})
        row["balance"] += due
        row["bills"] += 1
    for c in db.scalars(select(Customer).where(Customer.restaurant_id == p.restaurant_id, Customer.khata_listed.is_(True))):
        out.setdefault(c.id, {"customer_id": c.id, "balance": ZERO, "bills": 0, "oldest": None})
    if not out:
        return []
    cs = {c.id: c for c in db.scalars(select(Customer).where(Customer.id.in_(list(out))))}
    for cid, row in out.items():
        row["name"], row["phone"] = cs[cid].name, cs[cid].phone
    return sorted(out.values(), key=lambda r: (r["balance"], r["name"] or ""), reverse=True)


def add_customer(db: Session, p, name: str | None, phone: str | None) -> dict:
    """Adds (or finds, by mobile number) a customer and lists them in the khata. Name AND number are needed, as for any udhaar."""
    c = resolve_customer(db, p, None, name, phone)
    if not c.khata_listed:
        c.khata_listed = True
        audit.record(db, p, "credit.customer_added", "customer", c.id)
    db.commit()
    return {"customer_id": c.id, "name": c.name, "phone": c.phone, "balance": ZERO, "bills": 0, "oldest": None}


def statement(db: Session, p, customer_id: uuid.UUID, start: date | None, end: date | None) -> dict:
    c = resolve_customer(db, p, customer_id, None, None)
    days: dict[date, dict] = {}
    balance = ZERO
    for bc, bill in _credit_rows(db, p.restaurant_id, c.id):
        d = (bill.sale_at or bill.finalized_at).date()
        if (start and d < start) or (end and d > end):
            continue
        lines = [{"name": l.description, "qty": l.quantity, "amount": l.line_total}
                 for l in db.scalars(select(BillLine).where(BillLine.bill_id == bill.id).order_by(BillLine.position))]
        pays = [{"at": x.created_at, "method": x.method.value, "amount": x.amount} for x in sorted(bill.payments, key=lambda x: x.created_at)]
        due = _due(bill)
        balance += due
        day = days.setdefault(d, {"date": d, "bills": [], "billed": ZERO, "paid": ZERO})
        day["bills"].append({"bill_id": bill.id, "invoice": bill.invoice_number, "at": bill.finalized_at, "total": bill.total,
                             "paid": billing.paid_total(bill), "due": due, "lines": lines, "payments": pays, "note": bc.note})
        day["billed"] += bill.total
        day["paid"] += billing.paid_total(bill)
    return {"customer": {"id": c.id, "name": c.name, "phone": c.phone}, "balance": balance,
            "days": [days[k] for k in sorted(days)]}


def collect(db: Session, p, customer_id: uuid.UUID, key: uuid.UUID, method: PaymentMethod, amount: Decimal) -> dict:
    """Takes `amount` from the customer and applies it to their unpaid khata bills, oldest first, as ordinary payments."""
    if method == PaymentMethod.credit_note:
        raise HTTPException(422, "Pick cash, card or UPI.")
    c = resolve_customer(db, p, customer_id, None, None)
    amount = billing.money(amount)
    if amount <= 0:
        raise HTTPException(422, "Amount must be positive")
    rows = [(bc, b) for bc, b in _credit_rows(db, p.restaurant_id, c.id) if _due(b) > 0]
    owed = sum((_due(b) for _, b in rows), ZERO)
    if amount > owed:
        raise HTTPException(409, f"That is more than the customer owes ({owed}).")
    left, applied = amount, []
    for bc, bill in rows:
        if left <= 0:
            break
        part = min(left, _due(bill))
        # one deterministic idempotency key per (request, bill): a retried request is a no-op, never a double payment
        pay = billing.add_payment(db, p, bill.id, uuid.uuid5(CREDIT_NS, f"{key}:{bill.id}"), method, part)
        applied.append({"bill_id": bill.id, "invoice": bill.invoice_number, "amount": pay.amount})
        left -= part
        db.refresh(bill)
        db.expire(bill, ["payments"])
    audit.record(db, p, "credit.collect", "customer", c.id, {"amount": str(amount), "method": method.value, "bills": len(applied)})
    db.commit()
    remaining = sum((_due(b) for _, b in _credit_rows(db, p.restaurant_id, c.id)), ZERO)
    return {"customer_id": c.id, "received": amount, "applied": applied, "balance": remaining}
