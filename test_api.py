import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app())


def test_health_and_security_headers(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<main" in r.text


def test_create_request_and_complete(client):
    r = client.post("/api/requests", json={"destination": "Lowland", "item": "water", "quantity": 50})
    assert r.status_code == 201
    did = r.json()["id"]
    assert client.post(f"/api/dispatches/{did}/complete").json()["status"] == "delivered"
    assert client.post(f"/api/dispatches/{did}/complete").status_code == 404


@pytest.mark.parametrize("payload", [
    {"destination": "Atlantis", "item": "water", "quantity": 1},
    {"destination": "Lowland", "item": "<script>", "quantity": 1},
    {"destination": "Lowland", "item": "water", "quantity": 0},
    {"destination": "Lowland", "item": "water", "quantity": 1, "priority": "urgent"},
])
def test_invalid_requests_rejected(client, payload):
    assert client.post("/api/requests", json=payload).status_code == 422


def test_unfulfillable_request_conflict(client):
    r = client.post("/api/requests", json={"destination": "Lowland", "item": "medicine", "quantity": 9999})
    assert r.status_code == 409


def test_weather_update_reroutes(client):
    client.post("/api/requests", json={"destination": "Riverside", "item": "food", "quantity": 100})
    r = client.post("/api/weather", json={"node": "Hub A", "rainfall_mm": 200})
    assert r.json()["rerouted"] == ["D-001"]
    nodes = {n["id"]: n for n in client.get("/api/state").json()["nodes"]}
    assert nodes["Hub A"]["risk"] == "flooded"


def test_weather_validation(client):
    assert client.post("/api/weather", json={"node": "Hub A", "rainfall_mm": -5}).status_code == 422


def test_briefing_without_key(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    body = client.get("/api/briefing").json()
    assert body["source"] == "rules" and "Flooded zones" in body["text"]


def test_rate_limit(client):
    codes = [client.post("/api/weather", json={"node": "Hub A", "rainfall_mm": 1}).status_code
             for _ in range(61)]
    assert codes[-1] == 429
