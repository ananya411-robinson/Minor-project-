import sqlite3
import os
import time

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "mesh_gateway.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # Create devices table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS devices (
        device_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,          -- 'trusted', 'quarantined'
        shared_key TEXT NOT NULL,      -- PSK for HMAC
        last_seq INTEGER DEFAULT 0,
        last_timestamp INTEGER DEFAULT 0,
        trust_score INTEGER DEFAULT 100
    )
    """)

    # Create events table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_id TEXT NOT NULL,
        event_type TEXT NOT NULL,      -- 'telemetry', 'auth_failure', 'replay_attack', 'quarantine', 'unquarantine', 'anomaly'
        message TEXT NOT NULL,
        timestamp INTEGER NOT NULL,
        details TEXT
    )
    """)
    conn.commit()
    
    # Seed devices
    devices = [
        ("device-a-temp", "trusted", "key_device_a_secret_temp_sensor"),
        ("device-b-motion", "trusted", "key_device_b_secret_motion_detector"),
        ("device-c-actuator", "trusted", "key_device_c_secret_smart_actuator")
    ]
    
    for device_id, status, key in devices:
        cursor.execute("SELECT 1 FROM devices WHERE device_id = ?", (device_id,))
        if not cursor.fetchone():
            cursor.execute("""
            INSERT INTO devices (device_id, status, shared_key, last_seq, last_timestamp, trust_score)
            VALUES (?, ?, ?, 0, 0, 100)
            """, (device_id, status, key))
            
            # Log initialization event
            cursor.execute("""
            INSERT INTO events (device_id, event_type, message, timestamp, details)
            VALUES (?, 'system', ?, ?, ?)
            """, (device_id, f"Device {device_id} initialized and registered", int(time.time()), "Seeded at DB creation"))
            
    conn.commit()
    conn.close()

def get_devices():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_device(device_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def update_device_metrics(device_id, seq, timestamp):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE devices 
    SET last_seq = ?, last_timestamp = ? 
    WHERE device_id = ?
    """, (seq, timestamp, device_id))
    conn.commit()
    conn.close()

def update_device_trust(device_id, trust_score, status=None):
    conn = get_db()
    cursor = conn.cursor()
    if status:
        cursor.execute("""
        UPDATE devices 
        SET trust_score = ?, status = ? 
        WHERE device_id = ?
        """, (trust_score, status, device_id))
    else:
        cursor.execute("""
        UPDATE devices 
        SET trust_score = ? 
        WHERE device_id = ?
        """, (trust_score, device_id))
    conn.commit()
    conn.close()

def log_event(device_id, event_type, message, details=None):
    conn = get_db()
    cursor = conn.cursor()
    ts = int(time.time())
    cursor.execute("""
    INSERT INTO events (device_id, event_type, message, timestamp, details)
    VALUES (?, ?, ?, ?, ?)
    """, (device_id, event_type, message, ts, details))
    conn.commit()
    conn.close()
    return {
        "device_id": device_id,
        "event_type": event_type,
        "message": message,
        "timestamp": ts,
        "details": details
    }

def get_events(limit=50):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM events ORDER BY timestamp DESC, id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]
