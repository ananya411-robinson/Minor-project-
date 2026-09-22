"""Onboarding API contract, against a fake ESP32 in setup mode.

The fake board is a stdlib HTTP server exposing the same two endpoints as
firmware/common/src/zt_device.c (GET /info, POST /provision), so this exercises
the real request/response path without hardware.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from gateway.api import routes_provision
from gateway.api.main import app
from gateway.core import db_models


class FakeBoard:
    """A setup-mode ESP32. Records what /provision received."""

    def __init__(self, device_id="device-a-temp", reject=False):
        board = self
        self.received = None
        self.reject = reject

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/info":
                    self._json(200, {"device_id": device_id, "mac": "aa:bb:cc:dd:ee:ff",
                                     "mode": "setup"})
                else:
                    self._json(404, {})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if board.reject:
                    self._json(400, {"error": "nope"})
                    return
                board.received = json.loads(body)
                self._json(200, {"ok": True})

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "prov.db")
    db_models.init_db(path)
    db_models.insert_device("device-a-temp", secret="k", db_path=path)
    return path


@pytest.fixture
def board(monkeypatch):
    b = FakeBoard()
    monkeypatch.setattr(routes_provision, "DEVICE_SETUP_URL", b.url)
    yield b
    b.close()


GOOD = {"ssid": "iphone", "password": "hunter2hunter2", "broker": "172.20.10.3"}


def test_probe_finds_board_and_reports_registration(db, board):
    r = TestClient(app).get("/api/provision/probe").json()
    assert r == {"found": True, "device_id": "device-a-temp",
                 "mac": "aa:bb:cc:dd:ee:ff", "registered": True}


def test_probe_flags_unenrolled_device(db, monkeypatch):
    b = FakeBoard(device_id="device-zzz-unknown")
    monkeypatch.setattr(routes_provision, "DEVICE_SETUP_URL", b.url)
    try:
        found = TestClient(app).get("/api/provision/probe").json()
        assert found["registered"] is False
    finally:
        b.close()


def test_probe_reports_not_found_when_nothing_listens(monkeypatch):
    monkeypatch.setattr(routes_provision, "DEVICE_SETUP_URL", "http://127.0.0.1:1")
    assert TestClient(app).get("/api/provision/probe").json() == {"found": False}


def test_send_forwards_credentials_and_audits_without_leaking(db, board):
    r = TestClient(app).post("/api/provision/send", json=GOOD)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "device_id": "device-a-temp"}
    assert board.received == GOOD                      # the board got everything
    assert "hunter2" not in r.text                     # ...but nothing echoes it back

    events = db_models.get_events(10)
    assert events[0]["event_type"] == "provisioning"
    assert "hunter2" not in json.dumps(events)         # ...or writes it to the audit log


def test_send_without_a_board_is_a_clear_409(monkeypatch):
    monkeypatch.setattr(routes_provision, "DEVICE_SETUP_URL", "http://127.0.0.1:1")
    r = TestClient(app).post("/api/provision/send", json=GOOD)
    assert r.status_code == 409 and "ZT-" in r.json()["detail"]


def test_send_surfaces_a_board_rejection(db, monkeypatch):
    b = FakeBoard(reject=True)
    monkeypatch.setattr(routes_provision, "DEVICE_SETUP_URL", b.url)
    try:
        assert TestClient(app).post("/api/provision/send", json=GOOD).status_code == 502
    finally:
        b.close()


@pytest.mark.parametrize("patch", [
    {"ssid": ""},                                  # empty
    {"ssid": "x" * 33},                            # >32 bytes
    {"ssid": "é" * 17},                            # 17 chars but 34 BYTES
    {"password": "short"},                         # WPA2 needs 8+
    {"password": "p" * 64},                        # ...and 63 max
    {"broker": "192.168.4.2"},                     # the board's own setup subnet
    {"broker": "bad host; rm -rf"},                # not an address
])
def test_send_rejects_bad_input_before_touching_the_board(db, board, patch):
    r = TestClient(app).post("/api/provision/send", json={**GOOD, **patch})
    assert r.status_code == 422
    assert board.received is None


def test_open_network_allowed(db, board):
    r = TestClient(app).post("/api/provision/send", json={**GOOD, "password": ""})
    assert r.status_code == 200 and board.received["password"] == ""


def test_network_endpoint_shape():
    r = TestClient(app).get("/api/provision/network").json()
    assert set(r) == {"ip", "ssid", "mqtt_port"} and r["mqtt_port"] == 1883
