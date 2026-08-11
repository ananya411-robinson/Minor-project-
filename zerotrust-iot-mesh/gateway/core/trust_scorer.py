import time
from gateway.core import db_models

# In-memory sliding window history to calculate messaging rates
# Key: device_id, Value: list of epoch timestamps of received messages
device_message_history = {}

# Out-of-bounds config per device type
DATA_LIMITS = {
    "device-a-temp": (-10.0, 50.0),    # Normal temperature range
    "device-b-motion": (0, 1),         # Motion must be 0 or 1
    "device-c-actuator": (0, 1),       # State must be 0 or 1
}

def evaluate_device_behavior(device_id, payload, auth_reason=None):
    """
    Evaluates device behavior, updates trust score, and returns (new_score, quarantine_triggered).
    """
    # Fetch current score
    device = db_models.get_device(device_id)
    if not device:
        return 100, False

    current_score = device["trust_score"]
    penalties = 0
    reasons = []

    # 1. Handle Authentication/Integrity failures passed from verification
    if auth_reason:
        if auth_reason == "INVALID_HMAC":
            penalties += 20
            reasons.append("Invalid HMAC signature")
        elif auth_reason == "REPLAY_SEQUENCE":
            penalties += 30
            reasons.append("Replayed sequence number")
        elif auth_reason == "STALE_TIMESTAMP":
            penalties += 30
            reasons.append("Stale message timestamp")

    else:
        # 2. Check messaging rate (Rate-limit flooding check)
        now = time.time()
        if device_id not in device_message_history:
            device_message_history[device_id] = []
        
        # Clean history older than 3 seconds
        device_message_history[device_id] = [t for t in device_message_history[device_id] if now - t <= 3.0]
        device_message_history[device_id].append(now)

        # If more than 5 messages in 3 seconds, apply penalty
        if len(device_message_history[device_id]) > 5:
            penalties += 15
            reasons.append("Message rate limit exceeded (Flooding)")

        # 3. Check data out-of-bounds
        data = payload.get("data")
        if device_id in DATA_LIMITS:
            min_val, max_val = DATA_LIMITS[device_id]
            try:
                val = float(data)
                if val < min_val or val > max_val:
                    penalties += 10
                    reasons.append(f"Telemetry data out-of-bounds ({data})")
            except (ValueError, TypeError):
                penalties += 10
                reasons.append(f"Invalid telemetry format ({data})")

    # Calculate new score (minimum 0)
    new_score = max(0, current_score - penalties)
    
    quarantine_triggered = False
    status = device["status"]
    
    if new_score < 50 and status != "quarantined":
        status = "quarantined"
        quarantine_triggered = True
        reason_str = ", ".join(reasons) if reasons else "Multiple trust score violations"
        db_models.log_event(
            device_id=device_id,
            event_type="quarantine",
            message=f"Device quarantined. Trust score ({new_score}) dropped below threshold (50)",
            details=f"Violations: {reason_str}"
        )
    elif penalties > 0:
        reason_str = ", ".join(reasons)
        db_models.log_event(
            device_id=device_id,
            event_type="anomaly",
            message=f"Anomaly detected. Trust score reduced to {new_score}",
            details=f"Violations: {reason_str}"
        )

    # Update database
    db_models.update_device_trust(device_id, new_score, status)

    return new_score, quarantine_triggered
