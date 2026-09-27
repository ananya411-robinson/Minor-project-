"""
SQLite schema and helper functions for the zero-trust IoT mesh gateway.
Provides database initialization, device management, metric tracking,
and security event logging.
"""

import sqlite3
import os
import time

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "mesh_gateway.db")
CURRENT_DB_PATH = DEFAULT_DB_PATH


def get_db(db_path=None):
    """
    Open an SQLite connection configured for concurrent access.
    Enables WAL mode and a busy timeout to prevent locking conflicts.
    """
    path = db_path or CURRENT_DB_PATH
    conn = sqlite3.connect(path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db(db_path=None):
    """
    Create the `devices` and `events` tables if they don't already exist.
    Optionally sets the active database path and seeds default devices if on default DB.
    """
    global CURRENT_DB_PATH
    if db_path:
        CURRENT_DB_PATH = db_path

    conn = get_db(CURRENT_DB_PATH)
    cursor = conn.cursor()

    # Create devices table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS devices (
        device_id TEXT PRIMARY KEY,
        status TEXT NOT NULL DEFAULT 'trusted',          -- 'trusted', 'quarantined'
        shared_key TEXT NOT NULL,                        -- PSK for HMAC / secret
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
        event_type TEXT NOT NULL,                        -- 'telemetry', 'auth_failure', 'replay_attack', 'quarantine', 'unquarantine', 'anomaly', etc.
        message TEXT NOT NULL DEFAULT '',
        timestamp INTEGER NOT NULL,
        details TEXT
    )
    """)
    conn.commit()

    # Seed default devices only for default gateway db
    if CURRENT_DB_PATH == DEFAULT_DB_PATH:
        default_devices = [
            ("device-a-temp", "trusted", "key_device_a_secret_temp_sensor"),
            ("device-b-motion", "trusted", "key_device_b_secret_motion_detector"),
            ("device-c-actuator", "trusted", "key_device_c_secret_smart_actuator")
        ]
        for dev_id, status, key in default_devices:
            cursor.execute("SELECT 1 FROM devices WHERE device_id = ?", (dev_id,))
            if not cursor.fetchone():
                cursor.execute("""
                INSERT INTO devices (device_id, status, shared_key, last_seq, last_timestamp, trust_score)
                VALUES (?, ?, ?, 0, 0, 100)
                """, (dev_id, status, key))
                cursor.execute("""
                INSERT INTO events (device_id, event_type, message, timestamp, details)
                VALUES (?, 'system', ?, ?, ?)
                """, (dev_id, f"Device {dev_id} initialized and registered", int(time.time()), "Seeded at DB creation"))
        conn.commit()

    conn.close()


def _format_device_dict(row):
    """
    Helper to convert a database row into a rich device dict supporting
    both naming conventions (e.g. device_id/id, shared_key/secret, trust_score/score).
    """
    if not row:
        return None
    d = dict(row)
    # Provide alias keys for compatibility
    if "device_id" in d:
        d["id"] = d["device_id"]
    if "shared_key" in d:
        d["secret"] = d["shared_key"]
    if "trust_score" in d:
        d["score"] = d["trust_score"]
    return d


def get_devices(db_path=None):
    """
    Fetch all device records.
    """
    conn = get_db(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices")
    rows = cursor.fetchall()
    conn.close()
    return [_format_device_dict(r) for r in rows]


def get_device(device_id, db_path=None):
    """
    Fetch a single device record by device_id (or id).
    """
    conn = get_db(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,))
    row = cursor.fetchone()
    conn.close()
    return _format_device_dict(row)


def insert_device(device_id, secret=None, status="trusted", trust_score=100, db_path=None, shared_key=None):
    """
    Add a new device row with default score (100) and status ('trusted').
    Supports both `secret` and `shared_key` parameter names.
    """
    key = shared_key or secret or ""
    conn = get_db(db_path)
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO devices (device_id, status, shared_key, last_seq, last_timestamp, trust_score)
    VALUES (?, ?, ?, 0, 0, ?)
    """, (device_id, status, key, trust_score))
    conn.commit()
    conn.close()


def update_device_metrics(device_id, seq, timestamp, db_path=None):
    """
    Update sequence number and last seen timestamp for replay protection.
    """
    conn = get_db(db_path)
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE devices 
    SET last_seq = ?, last_timestamp = ? 
    WHERE device_id = ?
    """, (seq, timestamp, device_id))
    conn.commit()
    conn.close()


def update_device_trust(device_id, trust_score, status=None, db_path=None):
    """
    Update a device's trust score and optionally its status.
    """
    conn = get_db(db_path)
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


# Alias for update_device_trust
update_device_score = update_device_trust


def log_event(device_id, event_type, message="", details=None, db_path=None):
    """
    Insert a row into the events table and return the created event dict.
    """
    conn = get_db(db_path)
    cursor = conn.cursor()
    ts = int(time.time())
    msg = message if message is not None else ""
    cursor.execute("""
    INSERT INTO events (device_id, event_type, message, timestamp, details)
    VALUES (?, ?, ?, ?, ?)
    """, (device_id, event_type, msg, ts, details))
    conn.commit()
    conn.close()
    return {
        "device_id": device_id,
        "event_type": event_type,
        "message": msg,
        "timestamp": ts,
        "details": details
    }


def get_events(limit=50, device_id=None, db_path=None):
    """
    Fetch the most recent security and telemetry events, optionally filtered by device.
    """
    conn = get_db(db_path)
    cursor = conn.cursor()
    if device_id:
        cursor.execute(
            """
            SELECT * FROM events
            WHERE device_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (device_id, limit),
        )
    else:
        cursor.execute(
            """
            SELECT * FROM events
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        )
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]
