import hmac
import hashlib
import time
from gateway.core import db_models

def verify_message(device_id, payload):
    """
    Verifies the authenticity and integrity of a telemetry payload.
    Returns: (is_valid: bool, reason: str or None)
    """
    # 1. Ensure payload is a dictionary and contains all required fields
    if not isinstance(payload, dict):
        return False, "MISSING_FIELDS"

    required_fields = ["data", "timestamp", "seq", "hmac"]
    if not all(field in payload for field in required_fields):
        return False, "MISSING_FIELDS"

    data = payload["data"]
    timestamp = payload["timestamp"]
    seq = payload["seq"]
    received_hmac = payload["hmac"]

    # Reject invalid primitive types before math/crypto operations
    if isinstance(timestamp, bool) or not isinstance(timestamp, int):
        return False, "MISSING_FIELDS"
    if isinstance(seq, bool) or not isinstance(seq, int):
        return False, "MISSING_FIELDS"
    if not isinstance(received_hmac, str):
        return False, "INVALID_HMAC"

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

    # 7. Replay prevention: sequence number, with a safe restart allowance.
    #
    # The firmware initialises `int seq = 1` at boot and does not persist the
    # counter, so every device restart replays sequence numbers the gateway has
    # already seen. Treating that as an attack quarantines any device that is
    # power-cycled, which is a normal operational event, not a compromise.
    #
    # The naive fix -- "if seq is lower, assume a restart and accept" -- is
    # exactly what a replay attacker wants: capture a message with seq=5 while
    # last_seq=200, resend it, and the gateway resets its own watermark. That
    # removes the protection instead of fixing it.
    #
    # So a low sequence number is accepted ONLY when the message's timestamp is
    # strictly newer than the last accepted message's. That is safe because the
    # timestamp is covered by the HMAC (step 5 above already passed), so an
    # attacker cannot forge a newer one -- a replayed packet always carries the
    # ORIGINAL timestamp, which is by definition <= last_timestamp. The signed,
    # strictly-monotonic timestamp is the real anti-replay watermark here; the
    # sequence number narrows the window further while the device stays up.
    #
    # This is the same shape as a DTLS epoch or a LoRaWAN frame counter, but it
    # needs no new payload field, no schema change and no firmware change.
    # Timestamps have 1-second resolution and devices publish every
    # TELEMETRY_INTERVAL_SEC (5s), so a legitimate message never shares a
    # timestamp with its predecessor.
    if seq <= last_seq:
        if timestamp > last_timestamp:
            # Fresh session: the device restarted and its counter went back to
            # 1. Accept, and let update_device_metrics() re-baseline last_seq.
            return True, "SESSION_RESTART"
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
    now = int(time.time())
    device_mock = {
        "device_id": device_id,
        "status": "trusted",
        "shared_key": secret,
        "last_seq": 10,
        "last_timestamp": now - 5,
    }

    cases = [
        ("valid proof", make_payload(secret, seq=11, timestamp=now), "ok"),
        ("wrong secret", make_payload("wrong_secret", seq=11, timestamp=now), "INVALID_HMAC"),
        ("old timestamp", make_payload(secret, seq=11, timestamp=now - 20), "STALE_TIMESTAMP"),
        ("reused seq", make_payload(secret, seq=10, timestamp=now - 5), "REPLAY_SEQUENCE"),
        ("session restart", make_payload(secret, seq=1, timestamp=now), "ok"),
    ]

    print("Running auth_verifier.verify_message() manual test cases:\n")
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        for label, payload, expected in cases:
            is_valid, reason = verify_message(device_id, payload)
            got = "ok" if is_valid else reason
            status = "PASS" if got == expected else "FAIL"
            print(f"[{status}] {label:<16} expected={expected:<16} got={got}")
