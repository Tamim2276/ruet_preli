import httpx
import pytest

from app.main import app


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_garbage_body_is_malformed(client):
    r = await client.post("/decide", content=b"{bad")
    assert r.status_code == 400 and r.json() == {"error": "MALFORMED_JSON"}


async def test_non_object_is_malformed(client):
    r = await client.post("/decide", content=b"[]")
    assert r.status_code == 400 and r.json() == {"error": "MALFORMED_JSON"}


async def test_unknown_session(client):
    body = b'{"session_id":"NOPE","seq":2,"type":"SIM_SWAP","ts":"2026-12-10T22:40:00+06:00",' \
           b'"received_at":"2026-12-10T22:40:00+06:00","customer":{"id":"C-1","segment":"GENERAL",' \
           b'"age_band":"26-35","account_age_days":1,"last_active_days":1,"avg_monthly_out":0,"home_geo":"Dhaka"}}'
    r = await client.post("/decide", content=body)
    assert r.status_code == 400 and r.json() == {"error": "UNKNOWN_SESSION"}
