"""Guards the one thing that fails silently: the ESP32 sketches and
auth_verifier.py must build byte-identical sign strings. Run: python3 tests/test_firmware_signing.py"""
import hmac, hashlib, json, time, sys
from unittest.mock import patch
sys.path.insert(0, __file__.rsplit("/tests/", 1)[0])
from gateway.core.auth_verifier import verify_message

KEYS = {"device-a-temp": "key_device_a_secret_temp_sensor",
        "device-b-motion": "key_device_b_secret_motion_detector",
        "device-c-actuator": "key_device_c_secret_smart_actuator"}
ts = int(time.time())

def firmware_payload(dev, data_str, seq, bad=False):
    """Byte-identical to ztPublish()'s snprintf output."""
    sign = f"data:{data_str}|timestamp:{ts}|seq:{seq}"
    mac = ("deadbeef"*8 if bad else
           hmac.new(KEYS[dev].encode(), sign.encode(), hashlib.sha256).hexdigest())
    return f'{{"data": {data_str}, "timestamp": {ts}, "seq": {seq}, "hmac": "{mac}"}}'

CASES = [
    ("device-a-temp",    "24.80", 142, False, "ok"),
    ("device-a-temp",    "22.00", 143, False, "ok"),
    ("device-b-motion",  "0",       7, False, "ok"),
    ("device-c-actuator","1",       8, False, "ok"),
    ("device-c-actuator","1",       9, True,  "INVALID_HMAC"),   # misbehave mode
]
fail = 0
for dev, ds, seq, bad, expect in CASES:
    raw = firmware_payload(dev, ds, seq, bad)
    payload = json.loads(raw)          # exactly what mqtt_listener does
    mock = {"device_id": dev, "status": "trusted", "shared_key": KEYS[dev],
            "last_seq": seq - 1, "last_timestamp": ts - 5}
    with patch("gateway.core.db_models.get_device", return_value=mock):
        ok, reason = verify_message(dev, payload)
    got = "ok" if ok else reason
    tag = "PASS" if got == expect else "FAIL"
    fail += tag == "FAIL"
    print(f"[{tag}] {dev:<18} data={ds:<6} expect={expect:<13} got={got}")
    print(f"       wire: {raw}")

# Replay-mode misbehave: old seq, non-newer timestamp -> REPLAY_SEQUENCE
raw = firmware_payload("device-c-actuator", "1", 1)
mock = {"device_id": "device-c-actuator", "status": "trusted",
        "shared_key": KEYS["device-c-actuator"], "last_seq": 50, "last_timestamp": ts}
with patch("gateway.core.db_models.get_device", return_value=mock):
    ok, reason = verify_message("device-c-actuator", json.loads(raw))
tag = "PASS" if reason == "REPLAY_SEQUENCE" else "FAIL"
fail += tag == "FAIL"
print(f"[{tag}] misbehave seqOverride=1  expect=REPLAY_SEQUENCE got={reason}")
print("\nALL PASS" if not fail else f"\n{fail} FAILURES")
