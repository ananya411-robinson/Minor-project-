import time
from unittest.mock import patch, MagicMock
from gateway.core import trust_scorer

def test_trust_scorer_normal():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "trust_score": 100
    }
    
    payload = {"data": 23.5}
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock), \
         patch("gateway.core.db_models.update_device_trust") as mock_update:
        score, quarantine = trust_scorer.evaluate_device_behavior("device-a-temp", payload)
        assert score == 100
        assert quarantine is False
        mock_update.assert_called_once_with("device-a-temp", 100, "trusted")

def test_trust_scorer_invalid_hmac_penalty():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "trust_score": 100
    }
    
    payload = {}
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock), \
         patch("gateway.core.db_models.update_device_trust") as mock_update, \
         patch("gateway.core.db_models.log_event") as mock_log:
        score, quarantine = trust_scorer.evaluate_device_behavior("device-a-temp", payload, "INVALID_HMAC")
        assert score == 80
        assert quarantine is False
        mock_update.assert_called_once_with("device-a-temp", 80, "trusted")
        mock_log.assert_called_once()

def test_trust_scorer_replay_quarantine():
    # If a device suffers a replay penalty twice (each -30), its score drops below 50, triggering quarantine!
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "trust_score": 70
    }
    
    payload = {}
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock), \
         patch("gateway.core.db_models.update_device_trust") as mock_update, \
         patch("gateway.core.db_models.log_event") as mock_log:
        score, quarantine = trust_scorer.evaluate_device_behavior("device-a-temp", payload, "REPLAY_SEQUENCE")
        assert score == 40
        assert quarantine is True
        mock_update.assert_called_once_with("device-a-temp", 40, "quarantined")

def test_trust_scorer_data_out_of_bounds():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "trust_score": 100
    }
    
    payload = {"data": 99.9} # Temp limit is (-10, 50)
    
    with patch("gateway.core.db_models.get_device", return_value=device_mock), \
         patch("gateway.core.db_models.update_device_trust") as mock_update, \
         patch("gateway.core.db_models.log_event") as mock_log:
        score, quarantine = trust_scorer.evaluate_device_behavior("device-a-temp", payload)
        assert score == 90
        assert quarantine is False
        mock_update.assert_called_once_with("device-a-temp", 90, "trusted")

def test_trust_scorer_flooding():
    device_mock = {
        "device_id": "device-a-temp",
        "status": "trusted",
        "trust_score": 100
    }
    
    payload = {"data": 22.0}
    
    # Simulate receiving 6 messages in under 3 seconds
    with patch("gateway.core.db_models.get_device", return_value=device_mock), \
         patch("gateway.core.db_models.update_device_trust") as mock_update, \
         patch("gateway.core.db_models.log_event") as mock_log:
        
        # Reset message history first
        trust_scorer.device_message_history["device-a-temp"] = []
        
        # Loop to trigger flooding (6 times)
        for i in range(6):
            score, quarantine = trust_scorer.evaluate_device_behavior("device-a-temp", payload)
            
        # The 6th message should trigger the flooding penalty (-15 points)
        assert score == 85
        assert quarantine is False
