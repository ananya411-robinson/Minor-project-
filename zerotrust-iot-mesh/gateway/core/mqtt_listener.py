import json
import paho.mqtt.client as mqtt
from gateway.core import db_models, auth_verifier, trust_scorer, quarantine_manager, mqtt_auth

# Decoupled callback to notify the WebSocket api server of new events or state changes
on_event_callback = None

def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Gateway admin client connected to MQTT broker successfully.")
        # Subscribe to all device telemetry topics
        client.subscribe("devices/+/telemetry")
    else:
        print(f"MQTT Broker connection failed with code {rc}")

def on_message(client, userdata, msg):
    global on_event_callback
    topic = msg.topic
    payload_raw = msg.payload.decode("utf-8")
    
    # Extract device_id from topic e.g. "devices/device-a-temp/telemetry" -> "device-a-temp"
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != "devices":
        return
    device_id = parts[1]
    
    print(f"Received telemetry from [{device_id}] on {topic}")
    
    # 1. Parse JSON payload
    try:
        payload = json.loads(payload_raw)
    except json.JSONDecodeError:
        print(f"Failed to parse JSON payload from {device_id}")
        # Log parsing failure
        event = db_models.log_event(
            device_id=device_id,
            event_type="auth_failure",
            message="Malformed JSON telemetry payload received",
            details=payload_raw
        )
        # Deduct score for invalid payload
        new_score, q_triggered = trust_scorer.evaluate_device_behavior(device_id, {}, auth_reason="INVALID_HMAC")
        if q_triggered:
            quarantine_manager.apply_quarantine_rules()
        if on_event_callback:
            on_event_callback({"type": "event", "data": event})
            on_event_callback({"type": "devices_update"})
        return

    # 2. Verify Cryptographic authentication & freshness
    is_valid, auth_reason = auth_verifier.verify_message(device_id, payload)
    
    if not is_valid:
        print(f"Authentication verification FAILED for {device_id}: {auth_reason}")
        # Log auth failure event
        event = db_models.log_event(
            device_id=device_id,
            event_type="auth_failure",
            message=f"Message verification failed: {auth_reason}",
            details=json.dumps(payload)
        )
        # Trigger scoring updates
        new_score, q_triggered = trust_scorer.evaluate_device_behavior(device_id, payload, auth_reason)
        if q_triggered:
            quarantine_manager.apply_quarantine_rules()
        
        if on_event_callback:
            on_event_callback({"type": "event", "data": event})
            on_event_callback({"type": "devices_update"})
        return

    # 3. Message is valid - Evaluate behaviors (Rate checking & Range checking)
    new_score, q_triggered = trust_scorer.evaluate_device_behavior(device_id, payload)
    
    if q_triggered:
        quarantine_manager.apply_quarantine_rules()
    else:
        # Update device sequence & timestamp in database
        db_models.update_device_metrics(device_id, payload["seq"], payload["timestamp"])
        # Log telemetry event
        event = db_models.log_event(
            device_id=device_id,
            event_type="telemetry",
            message=f"Telemetry verified: {payload['data']}",
            details=json.dumps(payload)
        )
        if on_event_callback:
            on_event_callback({"type": "event", "data": event})

    if on_event_callback:
        on_event_callback({"type": "devices_update"})

def start_listener(broker_host="127.0.0.1", broker_port=1883):
    try:
        # Paho MQTT v2.x constructor
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id="gateway_admin")
    except AttributeError:
        # Paho MQTT v1.x constructor fallback
        client = mqtt.Client(client_id="gateway_admin")
    mqtt_auth.apply_to_client(client)
    client.on_connect = on_connect
    client.on_message = on_message
    
    try:
        client.connect(broker_host, broker_port, 60)
        # Start networking loop in background thread
        client.loop_start()
        return client
    except Exception as e:
        print(f"Failed to start MQTT listener client: {e}")
        return None
