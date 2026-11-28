import time
import json
import hmac
import hashlib
import paho.mqtt.publish as publish
import sqlite3
import os

# Connect to database directly to inspect results
# The replay comes from a client holding device A's broker credentials, i.e. a
# compromised or cloned device. Without them the broker now rejects the publish.
MQTT_AUTH = {"username": "device-a-temp", "password": os.environ.get("ZT_DEVICE_A_PASSWORD")}

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "gateway", "mesh_gateway.db")

def simulate_replay():
    print("==================================================")
    print("      Simulating MQTT Telemetry Replay Attack     ")
    print("==================================================")
    
    device_id = "device-a-temp"
    topic = f"devices/{device_id}/telemetry"
    key = "key_device_a_secret_temp_sensor"
    
    # 1. Generate a valid message
    ts = int(time.time())
    seq = 9999  # Large sequence number to ensure it passes sequence check first
    data = 24.5
    data_str = f"{data:.2f}"
    
    sign_str = f"data:{data_str}|timestamp:{ts}|seq:{seq}"
    sig = hmac.new(
        key.encode("utf-8"),
        sign_str.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    payload = {
        "data": data,
        "timestamp": ts,
        "seq": seq,
        "hmac": sig
    }
    
    payload_str = json.dumps(payload)
    
    # 2. Publish initial message (should verify successfully)
    print(f"[Step 1] Publishing valid telemetry to {topic}...")
    print(f"Payload: {payload_str}")
    try:
        publish.single(topic, payload=payload_str, hostname="127.0.0.1", port=1883, auth=MQTT_AUTH)
        print("Initial message published.")
    except Exception as e:
        print(f"Failed to connect to broker: {e}")
        print("Aborting simulation. Make sure Mosquitto is running on localhost:1883.")
        return
        
    time.sleep(2)
    
    # 3. Publish duplicate message (should trigger replay rejection)
    print(f"\n[Step 2] Replaying EXACT same telemetry payload to {topic}...")
    try:
        publish.single(topic, payload=payload_str, hostname="127.0.0.1", port=1883, auth=MQTT_AUTH)
        print("Replayed message published.")
    except Exception as e:
        print(f"Replay publish failed: {e}")
        return

    time.sleep(1.5)
    
    # 4. Check DB for quarantine / trust drop
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Fetch device score
            cursor.execute("SELECT trust_score, status FROM devices WHERE device_id = ?", (device_id,))
            device = cursor.fetchone()
            
            # Fetch recent events
            cursor.execute("""
                SELECT event_type, message FROM events 
                WHERE device_id = ? 
                ORDER BY timestamp DESC LIMIT 2
            """, (device_id,))
            events = cursor.fetchall()
            conn.close()
            
            print("\n==================================================")
            print("              Simulation Audit Results            ")
            print("==================================================")
            if device:
                print(f"Device Trust Score : {device['trust_score']}")
                print(f"Device State Status: {device['status']}")
                
            print("\nRecent Security Log Events:")
            for evt in events:
                print(f" - [{evt['event_type'].upper()}] {evt['message']}")
            print("==================================================")
            
        except Exception as e:
            print("Failed to read SQLite db directly:", e)
    else:
        print(f"\nDatabase file not found at {DB_PATH}. Run gateway/run.py first to create it.")

if __name__ == "__main__":
    simulate_replay()
