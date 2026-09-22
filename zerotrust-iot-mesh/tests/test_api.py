"""Phase 1 REST and WebSocket contract tests."""

from fastapi.testclient import TestClient

from gateway.api.main import app
from gateway.api.websocket import manager
from gateway.core import db_models, quarantine_manager


def _seed(tmp_path):
    path = str(tmp_path / "api.db")
    db_models.init_db(path)
    db_models.insert_device("device-a-temp", secret="test-key", db_path=path)
    db_models.log_event("device-a-temp", "telemetry", "one", db_path=path)
    db_models.log_event("device-a-temp", "telemetry", "two", db_path=path)
    return path


def test_rest_contract(tmp_path):
    _seed(tmp_path)
    client = TestClient(app)

    assert client.get("/").json() == {"status": "ok"}

    response = client.get("/devices")
    assert response.status_code == 200
    assert response.json() == [{
        "id": "device-a-temp",
        "score": 100,
        "status": "trusted",
        "last_seen": 0,
    }]
    assert "secret" not in response.text and "shared_key" not in response.text

    detail = client.get("/devices/device-a-temp").json()
    assert len(detail["recent_events"]) == 2
    assert detail["recent_events"][0]["id"] > detail["recent_events"][1]["id"]

    events = client.get("/events", params={"limit": 1, "device_id": "device-a-temp"})
    assert events.status_code == 200 and len(events.json()) == 1
    assert client.get("/devices/missing").status_code == 404
    assert client.get("/events", params={"limit": 0}).status_code == 422


def test_websocket_broadcast_and_disconnect(tmp_path, monkeypatch):
    _seed(tmp_path)
    client = TestClient(app)

    def release_without_touching_real_acl(device_id):
        db_models.update_device_trust(device_id, 50, "trusted")

    monkeypatch.setattr(quarantine_manager, "release_device", release_without_touching_real_acl)

    with client.websocket_connect("/ws") as websocket:
        response = client.post("/devices/device-a-temp/release")
        assert response.status_code == 200
        message = websocket.receive_json()
        assert message["type"] == "device_update"
        assert message["device_id"] == "device-a-temp"
        assert message["score"] == 50
        assert message["status"] == "trusted"
        assert isinstance(message["timestamp"], int)

    assert manager.active_connections == []


def test_dashboard_quarantine_alias_can_release(tmp_path, monkeypatch):
    _seed(tmp_path)
    client = TestClient(app)

    def release_without_touching_real_acl(device_id):
        db_models.update_device_trust(device_id, 50, "trusted")

    monkeypatch.setattr(quarantine_manager, "release_device", release_without_touching_real_acl)
    response = client.post(
        "/api/devices/device-a-temp/quarantine",
        json={"status": "trusted"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "trusted"


def teardown_module():
    manager.active_connections.clear()
    db_models.CURRENT_DB_PATH = db_models.DEFAULT_DB_PATH
