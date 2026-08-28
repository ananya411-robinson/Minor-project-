import hmac
import hashlib
import time
from gateway.core import db_models

def verify_message(device_id, payload):
    """
    Verifies the authenticity and integrity of a telemetry payload.
    Returns: (is_valid: bool, reason: str or None)
    """
    # 1. Ensure all fields are present
    required_fields = ["data", "timestamp", "seq", "hmac"]
    if not all(field in payload for field in required_fields):
        return False, "MISSING_FIELDS"

    data = payload["data"]
    timestamp = payload["timestamp"]
    seq = payload["seq"]
    received_hmac = payload["hmac"]

    # 2. Fetch device record
    device = db_models.get_device(device_id)
    if not device:
        return False, "UNKNOWN_DEVICE"

    # If already quarantined, do not process (or fail auth immediately)
    if device["status"] == "quarantined":
        return False, "DEVICE_QUARANTINED"

    shared_key = device["shared_key"]
    last_seq = device["last_seq"]
    last_timestamp = device["last_timestamp"]

    # 3. Format message string to verify signature
    # Floats are formatted to 2 decimal places to match the C code's %.2f
    if isinstance(data, float):
        data_str = f"{data:.2f}"
    elif isinstance(data, bool):
        data_str = "1" if data else "0"
    else:
        data_str = str(data)

    sign_str = f"data:{data_str}|timestamp:{timestamp}|seq:{seq}"

    # 4. Compute HMAC
    calculated_hmac = hmac.new(
        shared_key.encode("utf-8"),
        sign_str.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    # 5. Validate HMAC signature (constant-time comparison)
    if not hmac.compare_digest(calculated_hmac, received_hmac):
        return False, "INVALID_HMAC"

    # 6. Replay prevention: Timestamp freshness check (10-second window)
    current_time = int(time.time())
    if abs(current_time - timestamp) > 10:
        return False, "STALE_TIMESTAMP"

    # 7. Replay prevention: Sequence number must be strictly monotonic
    if seq <= last_seq:
        return False, "REPLAY_SEQUENCE"

    # Message is valid
    return True, None


if __name__ == "__main__":
    # Manual sanity check for verify_message(), run directly with no MQTT/broker
    # needed: `python3 -m gateway.core.auth_verifier` from the repo root.
    # Mirrors the scenarios in tests/test_auth_verifier.py but prints pass/fail
    # instead of asserting, so you can eyeball the reason codes quickly.
    from unittest.mock import patch

    def make_payload(secret, seq, timestamp, data=23.5):
        data_str = f"{data:.2f}"
        sign_str = f"data:{data_str}|timestamp:{timestamp}|seq:{seq}"
        sig = hmac.new(secret.encode("utf-8"), sign_str.encode("utf-8"), hashlib.sha256).hexdigest()
        return {"data": data, "timestamp": timestamp, "seq": seq, "hmac": sig}

    device_id = "device-a-temp"
    secret = "test_secret_key"
    device_mock = {
        "device_id": device_id,
        "status": "trusted",
        "shared_key": secret,
        "last_seq": 10,
        "last_timestamp": int(time.time()) - 30,
    }

    cases = [
        ("valid proof", make_payload(secret, seq=11, timestamp=int(time.time())), "ok"),
        ("wrong secret", make_payload("wrong_secret", seq=11, timestamp=int(time.time())), "INVALID_HMAC"),
        ("old timestamp", make_payload(secret, seq=11, timestamp=int(time.time()) - 20), "STALE_TIMESTAMP"),
        ("reused seq", make_payload(secret, seq=10, timestamp=int(time.time())), "REPLAY_SEQUENCE"),
    ]

    print("Running auth_verifier.verify_message() manual test cases:\n")
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        for label, payload, expected in cases:
            is_valid, reason = verify_message(device_id, payload)
            got = "ok" if is_valid else reason
            status = "PASS" if got == expected else "FAIL"
            print(f"[{status}] {label:<15} expected={expected:<16} got={got}")
