"""Udhaar / khata (docs/CREDIT_KHATA.md). Needs a migrated Postgres; skipped when none answers."""
import os
import uuid

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text


def _client():
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    from app.main import app
    return TestClient(app)


@pytest.fixture()
def shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Khata Test", "country": "IN",
               "owner_email": f"khata-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cat = c.post("/api/v1/menu/categories", headers=h, json={"name": "Mains", "sort_order": 0}).json()
    item = c.post("/api/v1/menu/items", headers=h, json={"category_id": cat["id"], "name": "Thali", "price": "100.00", "variants": []}).json()
    return c, h, item


def _bill(c, h, item, qty=1):
    o = c.post("/api/v1/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway",
               "lines": [{"item_id": item["id"], "quantity": qty}]})
    assert o.status_code in (200, 201), o.text
    b = c.post(f"/api/v1/orders/{o.json()['id']}/bill", headers=h)
    assert b.status_code in (200, 201), b.text
    return b.json()


def test_a_bill_goes_on_a_khata_and_stays_unpaid(shop):
    c, h, item = shop
    bill = _bill(c, h, item)
    r = c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"})
    assert r.status_code == 200, r.text
    dues = c.get("/api/v1/credit/customers", headers=h).json()
    assert len(dues) == 1 and dues[0]["name"] == "Ramesh" and float(dues[0]["balance"]) == float(bill["total"])
    # idempotent for the same customer
    assert c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"}).status_code == 200


def test_khata_needs_name_and_number(shop):
    c, h, item = shop
    bill = _bill(c, h, item)
    assert c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"name": "Ramesh"}).status_code == 422
    assert c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"phone": "9876543210"}).status_code == 422


def test_collecting_pays_oldest_bills_first_and_the_balance_falls(shop):
    c, h, item = shop
    b1, b2 = _bill(c, h, item), _bill(c, h, item, qty=2)
    cust = {"name": "Ramesh", "phone": "9876543210"}
    c.post(f"/api/v1/credit/bills/{b1['id']}", headers=h, json=cust)
    c.post(f"/api/v1/credit/bills/{b2['id']}", headers=h, json=cust)
    cid = c.get("/api/v1/credit/customers", headers=h).json()[0]["customer_id"]
    total = float(b1["total"]) + float(b2["total"])
    r = c.post(f"/api/v1/credit/customers/{cid}/collect", headers=h,
               json={"idempotency_key": str(uuid.uuid4()), "method": "upi", "amount": str(float(b1["total"]) + 10)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [a["invoice"] for a in body["applied"]] == [b1["invoice_number"], b2["invoice_number"]]
    assert abs(float(body["balance"]) - (total - float(b1["total"]) - 10)) < 0.01
    st = c.get(f"/api/v1/credit/customers/{cid}/statement", headers=h).json()
    assert abs(float(st["balance"]) - float(body["balance"])) < 0.01 and st["days"][0]["bills"][0]["lines"][0]["name"] == "Thali"
    # paying the rest clears the customer from the dues list
    c.post(f"/api/v1/credit/customers/{cid}/collect", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "cash", "amount": str(body["balance"])})
    assert c.get("/api/v1/credit/customers", headers=h).json() == []


def test_cannot_collect_more_than_owed_and_retries_do_not_double_pay(shop):
    c, h, item = shop
    b = _bill(c, h, item)
    c.post(f"/api/v1/credit/bills/{b['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"})
    cid = c.get("/api/v1/credit/customers", headers=h).json()[0]["customer_id"]
    assert c.post(f"/api/v1/credit/customers/{cid}/collect", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "cash", "amount": "99999"}).status_code == 409
    k = str(uuid.uuid4())
    for _ in range(2):
        assert c.post(f"/api/v1/credit/customers/{cid}/collect", headers=h, json={"idempotency_key": k, "method": "cash", "amount": "40"}).status_code == 200
    assert abs(float(c.get(f"/api/v1/credit/customers/{cid}/statement", headers=h).json()["balance"]) - (float(b["total"]) - 40)) < 0.01


def test_the_z_report_still_ties_out_with_khata_bills(shop):
    c, h, item = shop
    b = _bill(c, h, item)
    c.post(f"/api/v1/credit/bills/{b['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"})
    z = c.get("/api/v1/reports/x-report", headers=h)
    assert z.status_code == 200, z.text
    body = z.json()
    assert not any("CHECK FAILED" in w for w in body.get("warnings", []))  # billed-but-unpaid is a known state, the books still tie
    assert body["open_items"]["unpaid_bills"]["count"] == 1


def test_a_customer_added_by_hand_is_listed_with_nothing_owed(shop):
    c, h, item = shop
    r = c.post("/api/v1/credit/customers", headers=h, json={"name": "Geeta Devi", "phone": "98765 43211"})
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["name"] == "Geeta Devi" and float(row["balance"]) == 0 and row["bills"] == 0 and row["oldest"] is None
    dues = c.get("/api/v1/credit/customers", headers=h).json()
    assert [d["name"] for d in dues] == ["Geeta Devi"] and float(dues[0]["balance"]) == 0
    # adding the same mobile again finds the same customer (no duplicate)
    again = c.post("/api/v1/credit/customers", headers=h, json={"name": "Geeta", "phone": "9876543211"})
    assert again.status_code == 200 and again.json()["customer_id"] == row["customer_id"]
    assert len(c.get("/api/v1/credit/customers", headers=h).json()) == 1
    # a bill put on their udhaar later shows the balance on the same row
    bill = _bill(c, h, item)
    assert c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"customer_id": row["customer_id"]}).status_code == 200
    dues = c.get("/api/v1/credit/customers", headers=h).json()
    assert len(dues) == 1 and float(dues[0]["balance"]) == float(bill["total"]) and dues[0]["bills"] == 1
    # the statement of a customer without bills is empty, not an error
    other = c.post("/api/v1/credit/customers", headers=h, json={"name": "Naya", "phone": "9876543299"}).json()
    st = c.get(f"/api/v1/credit/customers/{other['customer_id']}/statement", headers=h)
    assert st.status_code == 200 and st.json()["days"] == [] and float(st.json()["balance"]) == 0


def test_adding_a_khata_customer_needs_a_valid_name_and_mobile(shop):
    c, h, _ = shop
    assert c.post("/api/v1/credit/customers", headers=h, json={"name": "Ramesh", "phone": "12345"}).status_code == 422
    assert c.post("/api/v1/credit/customers", headers=h, json={"name": "", "phone": "9876543210"}).status_code == 422
    assert c.get("/api/v1/credit/customers", headers=h).json() == []


def test_bill_slip_says_udhaar_and_the_remaining_due(shop, monkeypatch):
    """A bill on a khata prints 'ON UDHAAR' + what that customer still owes; both slip sizes render."""
    c, h, item = shop
    b1, b2 = _bill(c, h, item), _bill(c, h, item, qty=2)
    for b in (b1, b2):
        assert c.post(f"/api/v1/credit/bills/{b['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"}).status_code == 200
    from app.core.db import SessionLocal
    from app.models.core import Bill
    from app.services import credit, receipt
    monkeypatch.setattr(receipt.Slip, "COMPRESS", 0)
    with SessionLocal() as db:
        bill = db.get(Bill, uuid.UUID(b1["id"]))
        info = credit.receipt_info(db, bill)
        assert info and info["name"] == "Ramesh" and float(info["due"]) == float(b1["total"])
        assert float(info["total_due"]) == float(b1["total"]) + float(b2["total"])
        for size in ("thermal", "a5"):
            pdf = receipt.render_receipt(bill, "Asia/Kolkata", size, db)
            assert b"UDHAAR" in pdf, size
        assert credit.receipt_info(db, db.get(Bill, uuid.UUID(_bill(c, h, item)["id"]))) is None


def test_a_khata_bill_says_on_credit_and_a_restaurant_can_switch_card_off(shop):
    c, h, item = shop
    bill = _bill(c, h, item)
    assert c.get(f"/api/v1/bills/{bill['id']}", headers=h).json()["on_credit"] is False
    assert c.post(f"/api/v1/credit/bills/{bill['id']}", headers=h, json={"name": "Ramesh", "phone": "9876543210"}).status_code == 200
    assert c.get(f"/api/v1/bills/{bill['id']}", headers=h).json()["on_credit"] is True
    # card off: the restaurant and /auth/me carry it; an empty list turns it back on
    r = c.get("/api/v1/restaurant", headers=h).json()
    assert r["payment_methods_off"] == []
    body = {"name": r["name"], "trn": r["trn"], "address": r.get("address"), "payment_methods_off": ["card"]}
    assert c.put("/api/v1/restaurant", headers=h, json=body).json()["payment_methods_off"] == ["card"]
    assert c.get("/api/v1/auth/me", headers=h).json()["order_rules"]["payment_methods_off"] == ["card"]
    assert c.put("/api/v1/restaurant", headers=h, json={**body, "payment_methods_off": []}).json()["payment_methods_off"] == []
    assert c.put("/api/v1/restaurant", headers=h, json={**body, "payment_methods_off": ["cash"]}).status_code == 422
