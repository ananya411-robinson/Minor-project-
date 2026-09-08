"""
Regression tests for the device-restart / replay distinction in
auth_verifier.verify_message() (protocol-spec.md issue 9.3).

A device that reboots restarts its `seq` counter at 1, which must NOT look like
a replay attack -- while an actual replayed packet must still be rejected.
"""

import hashlib
import hmac
import time
from unittest.mock import patch

import pytest

from gateway.core import auth_verifier

SECRET = "key_device_a_secret_temp_sensor"
DEVICE = "device-a-temp"


def signed(data, timestamp, seq, secret=SECRET):
    data_str = "%.2f" % data if isinstance(data, float) else str(data)
    sign_str = "data:%s|timestamp:%d|seq:%d" % (data_str, timestamp, seq)
    return {
        "data": data,
        "timestamp": timestamp,
        "seq": seq,
        "hmac": hmac.new(secret.encode(), sign_str.encode(), hashlib.sha256).hexdigest(),
    }


def device(last_seq, last_timestamp, status="trusted"):
    return {
        "device_id": DEVICE, "status": status, "shared_key": SECRET,
        "last_seq": last_seq, "last_timestamp": last_timestamp,
    }


def verify(payload, dev, now):
    with patch("gateway.core.db_models.get_device", return_value=dev), \
         patch("time.time", return_value=now):
        return auth_verifier.verify_message(DEVICE, payload)


def test_normal_monotonic_message_accepted():
    now = int(time.time())
    assert verify(signed(22.5, now, 201), device(200, now - 5), now) == (True, None)


def test_restart_with_fresh_timestamp_is_accepted_as_session_restart():
    """Device rebooted: seq drops to 1, but the clock moved forward."""
    now = int(time.time())
    ok, reason = verify(signed(22.5, now, 1), device(200, now - 5), now)
    assert (ok, reason) == (True, "SESSION_RESTART")


def test_replayed_packet_is_still_rejected():
    """
    The attack option (a) would have opened: a captured message with a low seq,
    resent inside the freshness window. Its timestamp is the ORIGINAL one, so it
    is not strictly newer than the watermark and must be refused.
    """
    now = int(time.time())
    captured_at = now - 3
    old = signed(22.5, captured_at, 5)
    # The gateway has already accepted this exact message: watermark == its own
    # timestamp, and last_seq has moved well past it.
    assert verify(old, device(200, captured_at), now) == (False, "REPLAY_SEQUENCE")


def test_duplicate_of_the_immediately_previous_message_is_rejected():
    now = int(time.time())
    msg = signed(22.5, now, 201)
    assert verify(msg, device(201, now), now) == (False, "REPLAY_SEQUENCE")


def test_stale_replay_is_caught_before_the_sequence_check():
    """Outside the 10s window the freshness check fires first."""
    now = int(time.time())
    assert verify(signed(22.5, now - 30, 5), device(200, now - 40), now) == (False, "STALE_TIMESTAMP")


def test_restart_allowance_requires_a_valid_signature():
    """A forged low-seq message must not slip through the restart path."""
    now = int(time.time())
    forged = signed(22.5, now, 1, secret="wrong_key")
    assert verify(forged, device(200, now - 5), now) == (False, "INVALID_HMAC")


@pytest.mark.parametrize("status,expected", [
    ("quarantined", (False, "DEVICE_QUARANTINED")),
    ("trusted", (True, "SESSION_RESTART")),
])
def test_quarantined_device_cannot_use_the_restart_path(status, expected):
    now = int(time.time())
    assert verify(signed(22.5, now, 1), device(200, now - 5, status), now) == expected
