"""
Python-based IoT Device Simulator for Zero-Trust IoT Mesh.
Mirrors firmware/device-a-temp, device-b-motion, and device-c-actuator behavior.
"""

import sys
import time
import json
import random
import hmac
import hashlib
import paho.mqtt.client as mqtt

DEVICES = {
    "device-a-temp": {
        "pass": "pw_device_a_temp",
        "key": "key_device_a_secret_temp_sensor",
        "topic": "devices/device-a-temp/telemetry",
        "type": "temp"
    },
    "device-b-motion": {
        "pass": "pw_device_b_motion",
        "key": "key_device_b_secret_motion_detector",
        "topic": "devices/device-b-motion/telemetry",
        "type": "motion"
    },
    "device-c-actuator": {
        "pass": "pw_device_c_actuator",
        "key": "key_device_c_secret_smart_actuator",
        "topic": "devices/device-c-actuator/telemetry",
        "type": "actuator"
    }
}

INTERVAL = 5  # TELEMETRY_INTERVAL_SEC

def run_simulator(device_id="device-a-temp", host="127.0.0.1", port=1883):
    if device_id not in DEVICES:
        print(f"Unknown device_id '{device_id}'. Choices: {list(DEVICES.keys())}")
        sys.exit(1)

    cfg = DEVICES[device_id]
    print(f"Starting Simulator for {device_id}...")

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=device_id)
    except AttributeError:
        client = mqtt.Client(client_id=device_id)

    client.username_pw_set(device_id, cfg["pass"])

    try:
        client.connect(host, port, 60)
        client.loop_start()
    except Exception as e:
        print(f"Failed to connect to broker at {host}:{port}: {e}")
        sys.exit(1)

    print(f"Connected to broker. Publishing to {cfg['topic']} every {INTERVAL}s.")

    seq = 1
    temp = 22.0

    try:
        while True:
            now = int(time.time())

            if cfg["type"] == "temp":
                temp += (random.random() - 0.5) * 0.4
                temp = max(15.0, min(35.0, temp))
                data_val = round(temp, 2)
                data_str = f"{data_val:.2f}"
            else:
                data_val = random.choice([0, 1])
                data_str = str(data_val)

            sign_str = f"data:{data_str}|timestamp:{now}|seq:{seq}"
            sig = hmac.new(cfg["key"].encode("utf-8"), sign_str.encode("utf-8"), hashlib.sha256).hexdigest()

            payload = {
                "data": data_val,
                "timestamp": now,
                "seq": seq,
                "hmac": sig
            }

            payload_str = json.dumps(payload)
            print(f"[{device_id}] (seq={seq}) Publishing: {payload_str}")
            client.publish(cfg["topic"], payload_str)

            seq += 1
            time.sleep(INTERVAL)
    except KeyboardInterrupt:
        print(f"\nSimulator {device_id} stopped.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    dev = sys.argv[1] if len(sys.argv) > 1 else "device-a-temp"
    run_simulator(dev)
