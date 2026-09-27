import time
import hmac
import hashlib
from unittest.mock import patch
from gateway.core import auth_verifier

def test_verify_message_success():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "shared_key": "test_secret_key",
        "last_seq": 10,
        "last_timestamp": int(time.time()) - 30
    }
    
    ts = int(time.time())
    seq = 11
    data = 23.5
    data_str = f"{data:.2f}"
    sign_str = f"data:{data_str}|timestamp:{ts}|seq:{seq}"
    
    calculated_hmac = hmac.new(
        b"test_secret_key",
        sign_str.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    payload = {
        "data": data,
        "timestamp": ts,
        "seq": seq,
        "hmac": calculated_hmac
    }
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        is_valid, reason = auth_verifier.verify_message("device-a-temp", payload)
        assert is_valid is True
        assert reason is None

def test_verify_message_invalid_hmac():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "shared_key": "test_secret_key",
        "last_seq": 10,
        "last_timestamp": int(time.time()) - 30
    }
    
    payload = {
        "data": 23.5,
        "timestamp": int(time.time()),
        "seq": 11,
        "hmac": "wrong_hmac_signature_here"
    }
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        is_valid, reason = auth_verifier.verify_message("device-a-temp", payload)
        assert is_valid is False
        assert reason == "INVALID_HMAC"

def test_verify_message_stale_timestamp():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "shared_key": "test_secret_key",
        "last_seq": 10,
        "last_timestamp": int(time.time()) - 30
    }
    
    stale_ts = int(time.time()) - 20 # 20 seconds ago (limit is 10s)
    seq = 11
    data = 23.5
    data_str = f"{data:.2f}"
    sign_str = f"data:{data_str}|timestamp:{stale_ts}|seq:{seq}"
    
    calculated_hmac = hmac.new(
        b"test_secret_key",
        sign_str.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    payload = {
        "data": data,
        "timestamp": stale_ts,
        "seq": seq,
        "hmac": calculated_hmac
    }
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        is_valid, reason = auth_verifier.verify_message("device-a-temp", payload)
        assert is_valid is False
        assert reason == "STALE_TIMESTAMP"

def test_verify_message_replay_sequence():
    # A real replay resends the ORIGINAL packet, so it carries the original
    # timestamp -- which is exactly the watermark the gateway already recorded
    # in last_timestamp. (This test used to mint a FRESH timestamp for a stale
    # seq, which no replay attacker can do without the HMAC key; that case is
    # now the legitimate device-restart path and is covered in
    # tests/test_replay_restart.py.)
    ts = int(time.time()) - 3
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "shared_key": "test_secret_key",
        "last_seq": 10,
        "last_timestamp": ts
    }

    seq = 10 # Equal to last_seq (replay)
    data = 23.5
    data_str = f"{data:.2f}"
    sign_str = f"data:{data_str}|timestamp:{ts}|seq:{seq}"
    
    calculated_hmac = hmac.new(
        b"test_secret_key",
        sign_str.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    payload = {
        "data": data,
        "timestamp": ts,
        "seq": seq,
        "hmac": calculated_hmac
    }
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock):
        is_valid, reason = auth_verifier.verify_message("device-a-temp", payload)
        assert is_valid is False
        assert reason == "REPLAY_SEQUENCE"


def test_verify_message_non_dict_payload():
    assert auth_verifier.verify_message("device-a-temp", "not a dict") == (False, "MISSING_FIELDS")
    assert auth_verifier.verify_message("device-a-temp", [1, 2, 3]) == (False, "MISSING_FIELDS")
    assert auth_verifier.verify_message("device-a-temp", None) == (False, "MISSING_FIELDS")


def test_verify_message_invalid_field_types():
    bad_payload = {
        "data": 23.5,
        "timestamp": "not_an_int",
        "seq": 11,
        "hmac": "dummy",
    }
    assert auth_verifier.verify_message("device-a-temp", bad_payload) == (False, "MISSING_FIELDS")

    bad_seq_payload = {
        "data": 23.5,
        "timestamp": int(time.time()),
        "seq": True,  # bool should not masquerade as integer sequence
        "hmac": "dummy",
    }
    assert auth_verifier.verify_message("device-a-temp", bad_seq_payload) == (False, "MISSING_FIELDS")
