"""Bill -> owner/manager Web Push glue (docs/BILL_NOTIFICATIONS.md, services/billing.py _notify_bill_finalized). Unit
only, like tests/test_upi_bill_qr_gst_lock.py: a fake bill object, no DB, no HTTP."""
import os
import uuid
from decimal import Decimal
from types import SimpleNamespace as NS

os.environ.setdefault("ENV", "development")

from app.services import billing


def _bill(table_label="Table 4", order_type="indoor", total="567.00"):
    return NS(id=uuid.uuid4(), order_id=uuid.uuid4(), table_label=table_label, order_type=order_type,
             total=Decimal(total), invoice_number="INV-7")


def test_finalize_notifies_with_table_amount_and_invoice(monkeypatch):
    calls = []
    monkeypatch.setattr(billing.push, "notify_restaurant", lambda db, rid, title, body, data: calls.append((rid, title, body, data)))
    p = NS(restaurant_id="r1")
    billing._notify_bill_finalized(None, p, _bill())
    assert len(calls) == 1
    rid, title, body, data = calls[0]
    assert rid == "r1" and title == "Bill cut"
    assert "Table 4" in body and "567.00" in body and "INV-7" in body
    assert data["type"] == "bill_finalized" and data["invoice_number"] == "INV-7"


def test_takeaway_order_with_no_table_shows_the_order_type_instead(monkeypatch):
    calls = []
    monkeypatch.setattr(billing.push, "notify_restaurant", lambda db, rid, title, body, data: calls.append(body))
    billing._notify_bill_finalized(None, NS(restaurant_id="r1"), _bill(table_label=None, order_type="takeaway"))
    assert "Takeaway" in calls[0]


def test_a_push_delivery_failure_never_raises_out_of_billing(monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("push service unreachable")
    monkeypatch.setattr(billing.push, "notify_restaurant", _boom)
    billing._notify_bill_finalized(None, NS(restaurant_id="r1"), _bill())  # must not raise
