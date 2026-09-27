"""
MQTT ingestion loop for the zero-trust IoT mesh gateway.

Owns all the I/O for the trust pipeline: subscribes to every device's telemetry
topic, and for each message runs
    verify -> score -> persist -> re-evaluate status -> enforce.
trust_scorer.py stays pure and quarantine_manager.py stays callable standalone;
this file is the only place the three are joined together.
"""

import json
import time

import paho.mqtt.client as mqtt

from gateway.core import db_models, auth_verifier, trust_scorer, quarantine_manager

# The gateway's own broker credentials (mosquitto.conf now sets
# allow_anonymous false, so the listener has to authenticate like any device).
# gateway_admin is the only ACL identity with cross-device read access.
GATEWAY_USER = "gateway_admin"
GATEWAY_PASS = "pw_gateway_admin"

# Decoupled callback to notify the WebSocket api server of new events or state changes
on_event_callback = None


def _notify(payload):
    if on_event_callback:
        on_event_callback(payload)


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Gateway admin client connected to MQTT broker successfully.")
        client.subscribe("devices/+/telemetry")
    elif rc in (4, 5):
        print("MQTT connection refused (code %d): bad gateway username/password. "
              "Check gateway/broker/password_file has a 'gateway_admin' entry." % rc)
    else:
        print("MQTT Broker connection failed with code %d" % rc)


def process_heartbeat(device_id, payload, now_timestamp, auth_result, note=None):
    """
    Score one verified-or-rejected heartbeat and enforce the outcome.

    Split out from on_message so the whole policy path can be driven from a test
    or a REPL without a broker. Returns (new_score, status, status_changed).

    `auth_result` is the scored verdict (None when the message verified).
    `note` is informational only -- it appears on the console line but carries
    no score penalty, e.g. SESSION_RESTART.
    """
    device = db_models.get_device(device_id)
    if not device:
        # Not in the registry: there is no score to update and no ACL stanza to
        # revoke. Log it and drop — an unenrolled identity should not be able to
        # create device rows just by publishing.
        db_models.log_event(
            device_id=device_id,
            event_type="auth_failure",
            message="Telemetry from unregistered device id",
            details=json.dumps(payload),
        )
        print("[%s] UNREGISTERED - message dropped" % device_id)
        return None, None, False

    previous_status = device["status"]
    score = device["trust_score"]

    # 1. Timing check first — it is independent of whether the payload verified,
    #    and a flooding attacker usually sends well-formed messages.
    rate_reason = trust_scorer.check_rate_anomaly(device_id, now_timestamp)
    if rate_reason:
        score = trust_scorer.update_score(score, rate_reason)

    # 2. Then the cryptographic verdict.
    score = trust_scorer.update_score(score, auth_result)

    # 3. Persist the score.
    db_models.update_device_trust(device_id, score)

    # 4. Re-evaluate status. trust_scorer speaks in uppercase policy states;
    #    the database and dashboard use lowercase.
    status = trust_scorer.get_status(score).lower()
    status_changed = status != previous_status

    if status_changed:
        db_models.update_device_trust(device_id, score, status)
        db_models.log_event(
            device_id=device_id,
            event_type="status_change",
            message="Trust status %s -> %s (score %d)" % (previous_status, status, score),
            details="rate_anomaly=%s auth=%s" % (bool(rate_reason), auth_result),
        )
        if status == "quarantined":
            # Revokes the broker ACL line, SIGHUPs mosquitto, and re-stamps the
            # DB status + QUARANTINED event.
            quarantine_manager.quarantine_device(device_id)

    reasons = ",".join(r for r in (rate_reason, auth_result, note) if r) or "ok"
    print("[%s] score=%3d status=%-11s %s%s"
          % (device_id, score, status, reasons,
             "  << STATUS CHANGED" if status_changed else ""))

    if score != device["trust_score"] or status_changed:
        # quarantine_device() may have reset the persisted score to 0, so the
        # hook reports database truth rather than the pre-enforcement value.
        current = db_models.get_device(device_id)
        _notify({
            "type": "device_update",
            "device_id": device_id,
            "score": current["trust_score"],
            "status": current["status"],
            "timestamp": int(time.time()),
        })

    return score, status, status_changed


def on_message(client, userdata, msg):
    topic = msg.topic
    try:
        payload_raw = msg.payload.decode("utf-8")
    except UnicodeDecodeError:
        print(f"MQTT message dropped: non-UTF-8 payload on {topic}")
        return

    # "devices/device-a-temp/telemetry" -> "device-a-temp"
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != "devices":
        return
    device_id = parts[1]

    try:
        payload = json.loads(payload_raw)
    except json.JSONDecodeError:
        payload = None

    if not isinstance(payload, dict):
        db_models.log_event(
            device_id=device_id,
            event_type="auth_failure",
            message="Malformed or non-object JSON telemetry payload received",
            details=payload_raw,
        )
        # Unparseable payload can't carry a timestamp, so score it against the
        # gateway clock and apply the missing fields penalty.
        process_heartbeat(device_id, {}, int(time.time()), "MISSING_FIELDS")
        return

    # 1. Verify signature, freshness and sequence.
    is_valid, auth_reason = auth_verifier.verify_message(device_id, payload)

    # The device's own claimed timestamp drives the rate check; fall back to the
    # gateway clock if the payload didn't carry one.
    if isinstance(payload.get("timestamp"), int):
        now_timestamp = payload["timestamp"]
    else:
        now_timestamp = int(time.time())

    # 2-5. Score, persist, re-evaluate status, enforce.
    score, status, changed = process_heartbeat(
        device_id, payload, now_timestamp,
        None if is_valid else auth_reason,
        note=auth_reason if is_valid and auth_reason else None,
    )

    if is_valid:
        # Re-baselines last_seq/last_timestamp. On a SESSION_RESTART this is
        # what pulls the watermark back down to the restarted device's counter.
        db_models.update_device_metrics(device_id, payload["seq"], payload["timestamp"])
        if auth_reason == "SESSION_RESTART":
            # Valid message, but the sequence counter went backwards: the device
            # rebooted. Not scored as a failure (see auth_verifier step 7), but
            # worth an audit trail entry -- a burst of these from one device is
            # a crash loop, and a burst across many devices is a power event.
            event = db_models.log_event(
                device_id=device_id,
                event_type="session_restart",
                message="Device restarted; sequence counter reset to %s" % payload.get("seq"),
                details=json.dumps(payload),
            )
        else:
            event = db_models.log_event(
                device_id=device_id,
                event_type="telemetry",
                message="Telemetry verified: %s" % payload.get("data"),
                details=json.dumps(payload),
            )
    else:
        event = db_models.log_event(
            device_id=device_id,
            event_type="auth_failure",
            message="Message verification failed: %s" % auth_reason,
            details=json.dumps(payload),
        )



def start_listener(broker_host="127.0.0.1", broker_port=1883):
    try:
        # Paho MQTT v2.x constructor
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=GATEWAY_USER)
    except AttributeError:
        # Paho MQTT v1.x constructor fallback
        client = mqtt.Client(client_id=GATEWAY_USER)

    client.username_pw_set(GATEWAY_USER, GATEWAY_PASS)
    client.on_connect = on_connect
    client.on_message = on_message

    try:
        client.connect(broker_host, broker_port, 60)
        client.loop_start()
        return client
    except Exception as e:
        print("Failed to start MQTT listener client: %s" % e)
        return None


if __name__ == "__main__":
    import signal
    import sys

    print("==============================================")
    print("   Starting Zero-Trust MQTT Listener          ")
    print("==============================================")
    db_models.init_db()
    quarantine_manager.apply_quarantine_rules()

    client = start_listener()
    if not client:
        sys.exit(1)

    print("Listening on devices/+/telemetry... Press Ctrl+C to stop.\n")

    def handle_sigint(sig, frame):
        print("\nStopping MQTT listener...")
        client.loop_stop()
        client.disconnect()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sigint)
    signal.signal(signal.SIGTERM, handle_sigint)

    while True:
        time.sleep(1)
