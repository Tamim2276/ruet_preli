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


async def test_valid_object_acks(client):
    r = await client.post("/decide", content=b'{"session_id":"S","seq":2,"type":"LOGIN"}')
    assert r.status_code == 200
    assert r.json() == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
