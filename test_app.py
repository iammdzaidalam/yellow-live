from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import db
from app import app

client = TestClient(app)

FUTURE = "2030-01-01T00:00:00Z"
PAST = "2020-01-01T00:00:00Z"


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # Each test gets its own empty database; coupons.db is never touched.
    conn = db.connect(tmp_path / "test.db")
    monkeypatch.setattr(db, "conn", conn)
    yield
    conn.close()


def coupon(code, usage_limit=1, expired_at=FUTURE):
    return {"code": code, "discount_amount": 500, "usage_limit": usage_limit, "expired_at": expired_at}


def test_create_and_redeeem():
    payload = coupon("SAVE5", usage_limit=2)

    r = client.post("/coupons", json=payload)
    assert r.status_code == 201
    assert r.json() == {**payload, "used_count": 0}

    r = client.post("/coupons/SAVE5/redeem")
    assert r.status_code == 200
    assert r.json()["used_count"] == 1

    r = client.get("/coupons/SAVE5")
    assert r.status_code == 200
    assert r.json()["used_count"] == 1


def test_missing_and_expired_coupons():
    assert client.get("/coupons/NOPE").status_code == 404
    assert client.post("/coupons/NOPE/redeem").status_code == 404

    client.post("/coupons", json=coupon("OLD", expired_at=PAST))
    r = client.post("/coupons/OLD/redeem")
    assert r.status_code == 409
    assert "expired" in r.json()["detail"]

    client.post("/coupons", json=coupon("ONCE", usage_limit=1))
    assert client.post("/coupons/ONCE/redeem").status_code == 200
    r = client.post("/coupons/ONCE/redeem")
    assert r.status_code == 409
    assert "limit" in r.json()["detail"]

    assert client.post("/coupons", json=coupon("ONCE")).status_code == 409


def test_concurrent_redeems_respect_usage_limit():
    limit, attempts = 5, 100
    client.post("/coupons", json=coupon("RUSH", usage_limit=limit))

    with ThreadPoolExecutor(max_workers=50) as pool:
        statuses = list(pool.map(lambda _: client.post("/coupons/RUSH/redeem").status_code, range(attempts)))

    assert statuses.count(200) == limit
    assert statuses.count(409) == attempts - limit
    assert client.get("/coupons/RUSH").json()["used_count"] == limit
