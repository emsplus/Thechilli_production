"""Clear the print queue: a stuck line of old slips can be dropped by the owner / manager, per outlet, without touching printed ones."""
import os
import uuid

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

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
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)

    def register(name):
        r = c.post(f"{API}/auth/register-restaurant", json={"restaurant_name": name, "country": "IN", "owner_email": f"pq-{uuid.uuid4().hex[:8]}@example.in",
                                                           "owner_name": "Owner", "owner_password": _pw()})
        assert r.status_code == 201, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    owner = register("Queue Test")
    waiter_email, waiter_pw = f"pq-w-{uuid.uuid4().hex[:8]}@example.in", _pw()
    assert c.post(f"{API}/auth/users", headers=owner, json={"email": waiter_email, "full_name": "W", "password": waiter_pw, "role": "waiter"}).status_code == 201
    waiter = {"Authorization": f"Bearer {c.post(f'{API}/auth/login', json={'email': waiter_email, 'password': waiter_pw}).json()['access_token']}"}
    return type("S", (), {"c": c, "owner": owner, "waiter": waiter, "register": staticmethod(register)})


def _printer(s, headers):
    r = s.c.post(f"{API}/print/printers", headers=headers, json={"name": "Counter", "role": "counter", "connection": "system", "system_name": "Q1", "columns": 32,
                                                                 "codepage": "pc858", "copies": 1, "cut": True, "auto_bill": False, "auto_kot": False})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _statuses(s, headers):
    return sorted(j["status"] for j in s.c.get(f"{API}/print/jobs", headers=headers).json())


def test_clear_drops_waiting_slips_and_keeps_printed_ones(shop):
    pid = _printer(shop, shop.owner)
    for _ in range(3):
        assert shop.c.post(f"{API}/print/printers/{pid}/test", headers=shop.owner).status_code == 201
    jobs = shop.c.get(f"{API}/print/jobs", headers=shop.owner).json()
    assert [j["status"] for j in jobs] == ["queued"] * 3
    from app.core.db import engine
    with engine.begin() as cx:  # one of them was already printed
        cx.execute(text("update print_jobs set status='printed', printed_at=now() where id=(select id from print_jobs where printer_id=:p order by created_at limit 1)"), {"p": pid})
    r = shop.c.post(f"{API}/print/jobs/clear", headers=shop.owner)
    assert r.status_code == 200 and r.json() == {"cleared": 2}
    assert _statuses(shop, shop.owner) == ["failed", "failed", "printed"]
    assert all(j["last_error"] for j in shop.c.get(f"{API}/print/jobs", headers=shop.owner).json() if j["status"] == "failed")
    assert shop.c.post(f"{API}/print/jobs/clear", headers=shop.owner).json() == {"cleared": 0}  # nothing left to clear


def test_only_owner_or_manager_may_clear(shop):
    _printer(shop, shop.owner)
    assert shop.c.post(f"{API}/print/jobs/clear", headers=shop.waiter).status_code == 403
    assert shop.c.post(f"{API}/print/jobs/clear").status_code in (401, 403)


def test_another_restaurants_queue_is_never_touched(shop):
    pid = _printer(shop, shop.owner)
    assert shop.c.post(f"{API}/print/printers/{pid}/test", headers=shop.owner).status_code == 201
    other = shop.register("Other Shop")
    opid = _printer(shop, other)
    assert shop.c.post(f"{API}/print/printers/{opid}/test", headers=other).status_code == 201
    assert shop.c.post(f"{API}/print/jobs/clear", headers=shop.owner).json() == {"cleared": 1}
    assert _statuses(shop, other) == ["queued"]


def test_first_manual_bill_print_is_not_marked_reprint(shop, monkeypatch):
    """"** REPRINT **" is for a bill that was printed before: the first print asked for by hand is the original."""
    from app.services import escpos
    s = shop
    h = s.owner
    _printer(s, h)
    cat = s.c.post(f"{API}/menu/categories", headers=h, json={"name": "M", "sort_order": 0}).json()
    item = s.c.post(f"{API}/menu/items", headers=h, json={"category_id": cat["id"], "name": "Thali", "price": "100.00", "variants": []}).json()
    o = s.c.post(f"{API}/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway", "lines": [{"item_id": item["id"], "quantity": 1}]}).json()
    b = s.c.post(f"{API}/orders/{o['id']}/bill", headers=h).json()
    seen = []
    real = escpos.render_bill
    monkeypatch.setattr(escpos, "render_bill", lambda *a, **k: (seen.append(k.get("reprint", False)), real(*a, **k))[1])
    assert s.c.post(f"{API}/bills/{b['id']}/print", headers=h).status_code == 201
    assert s.c.post(f"{API}/bills/{b['id']}/print", headers=h).status_code == 201
    assert seen == [False, True]
