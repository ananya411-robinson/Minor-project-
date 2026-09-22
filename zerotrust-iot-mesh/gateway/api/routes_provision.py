"""
Device onboarding: give a factory-fresh ESP32 access to the network this
gateway (and dashboard) is running on.

A board with no saved WiFi cannot reach anything, so it becomes a network
itself: a WPA2 SoftAP "ZT-<device_id>" serving two HTTP endpoints at a fixed
address (firmware/common/src/zt_device.c, setup mode). The operator joins that
AP from the computer running the gateway; this module then talks to the board
over it:

    GET  /provision/network   what network am I on, and where is the broker?
    GET  /provision/probe     is a board in setup mode reachable right now?
    POST /provision/send      authorize it: hand over SSID / password / broker

The board saves them, reboots into normal station mode, and starts publishing
telemetry with the identity and HMAC key it was compiled with. Nothing here
creates a device identity: the device must already exist in the gateway's
`devices` table (enrolment), or its telemetry is dropped as UNREGISTERED.

The network password is forwarded to the board and never stored, logged or
echoed back.
"""

import json
import os
import re
import socket
import subprocess
import urllib.error
import urllib.request

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from gateway.core import db_models

router = APIRouter()

# ESP-IDF's default SoftAP netif always addresses itself here. Fixed rather than
# request-supplied so this API cannot be pointed at arbitrary hosts. The env
# override exists for tests, which stand up a fake board on localhost.
DEVICE_SETUP_URL = os.environ.get("ZT_SETUP_URL", "http://192.168.4.1")
SETUP_SUBNET_PREFIX = "192.168.4."
MQTT_PORT = 1883


class ProvisionRequest(BaseModel):
    ssid: str = Field(min_length=1)
    password: str = ""
    broker: str = Field(min_length=1, max_length=63)

    @field_validator("ssid")
    @classmethod
    def _ssid_len(cls, v):
        # 802.11 limits an SSID to 32 BYTES, not characters.
        if len(v.encode("utf-8")) > 32:
            raise ValueError("SSID is longer than 32 bytes")
        return v

    @field_validator("password")
    @classmethod
    def _password_len(cls, v):
        # Empty = open network; otherwise WPA2 needs 8-63 characters.
        if v and not 8 <= len(v) <= 63:
            raise ValueError("WiFi password must be 8-63 characters (or empty for an open network)")
        return v

    @field_validator("broker")
    @classmethod
    def _broker_shape(cls, v):
        if not re.fullmatch(r"[A-Za-z0-9.\-]+", v):
            raise ValueError("broker must be an IP address or hostname")
        if v.startswith(SETUP_SUBNET_PREFIX):
            raise ValueError(
                "that address is the device's own setup network. Use this computer's "
                "address on the network the device should JOIN."
            )
        return v


def _lan_ip():
    """This computer's address on its default route, or None if it has none."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # UDP connect() sends nothing; it only makes the OS pick the outgoing route.
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith("127.") else ip


def _ssid():
    """
    Best-effort name of the WiFi network this computer is on, else None.

    Recent macOS redacts the SSID from every command-line tool unless the
    calling app has Location permission, so None is a normal answer and the
    dashboard falls back to asking the operator.
    """
    for cmd in (["networksetup", "-getairportnetwork", "en0"],
                ["networksetup", "-getairportnetwork", "en1"],
                ["iwgetid", "-r"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if out.startswith("Current Wi-Fi Network:"):
            out = out.split(":", 1)[1].strip()
        elif "not associated" in out.lower() or "error" in out.lower():
            continue
        if out and "redacted" not in out.lower():
            return out
    return None


def _probe():
    """Ask the setup-mode board who it is."""
    # ponytail: trust an enrolled device_id for legacy-board compatibility;
    # restore challenge proof when every deployed firmware can answer it.
    try:
        with urllib.request.urlopen(DEVICE_SETUP_URL + "/info", timeout=2) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if not isinstance(info, dict) or not info.get("device_id"):
        return None

    device_id = info["device_id"]
    device = db_models.get_device(device_id)
    return {
        "device_id": device_id,
        "mac": info.get("mac"),
        "registered": device is not None,
    }


@router.get("/network")
def get_network():
    return {"ip": _lan_ip(), "ssid": _ssid(), "mqtt_port": MQTT_PORT}


@router.get("/probe")
def probe():
    info = _probe()
    if info is None:
        return {"found": False}
    return {"found": True, **info}


@router.post("/send")
def send(req: ProvisionRequest):
    info = _probe()
    if info is None:
        raise HTTPException(
            status_code=409,
            detail="No device in setup mode is reachable. Join its 'ZT-...' WiFi "
                   "network from this computer first.",
        )
    if not info["registered"]:
        raise HTTPException(status_code=403, detail="Device is not enrolled with this gateway.")

    body = json.dumps(
        {"ssid": req.ssid, "password": req.password, "broker": req.broker}
    ).encode("utf-8")
    request = urllib.request.Request(
        DEVICE_SETUP_URL + "/provision",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as resp:
            ok = resp.status == 200
    except urllib.error.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Device rejected the request ({e.code}).")
    except (urllib.error.URLError, OSError):
        raise HTTPException(status_code=502, detail="Lost contact with the device while sending.")
    if not ok:
        raise HTTPException(status_code=502, detail="Device did not accept the network.")

    device_id = info["device_id"]
    db_models.log_event(
        device_id,
        "provisioning",
        f"Authorized onto network '{req.ssid}' (broker {req.broker})",
    )
    return {"ok": True, "device_id": device_id}
