"""
SQLite schema and helper functions for the zero-trust IoT mesh gateway.

Week 1 scope: just the schema and the basic CRUD needed to store devices
and log events. Plain sqlite3, plain SQL — no ORM — so the whole file
reads top to bottom in a few minutes.
"""

import sqlite3


def init_db(db_path):
    """
    Create the `devices` and `events` tables if they don't already exist.

    Safe to call every time the app starts: CREATE TABLE IF NOT EXISTS
    means existing data is left untouched on repeat calls.

    Parameters:
        db_path (str): filesystem path to the SQLite database file.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY,
            secret TEXT,
            score INTEGER DEFAULT 100,
            status TEXT DEFAULT 'TRUSTED',
            last_seen TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            event_type TEXT,
            details TEXT
        )
    """)

    conn.commit()
    conn.close()


def insert_device(db_path, device_id, secret):
    """
    Add a new device row with the default score (100) and status ('TRUSTED').

    Parameters:
        db_path (str): path to the SQLite database file.
        device_id (str): unique device identifier, e.g. "esp32-a".
        secret (str): shared secret for this device (used by HMAC
            verification in a later week — just stored as-is for now).
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO devices (id, secret) VALUES (?, ?)",
        (device_id, secret),
    )
    conn.commit()
    conn.close()


def get_device(db_path, device_id):
    """
    Fetch a single device row by id.

    Parameters:
        db_path (str): path to the SQLite database file.
        device_id (str): device identifier to look up.

    Returns:
        tuple or None: the raw row (id, secret, score, status, last_seen),
        or None if no device with that id exists.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices WHERE id = ?", (device_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def update_device_score(db_path, device_id, score, status=None):
    """
    Update a device's trust score, and optionally its status.

    Parameters:
        db_path (str): path to the SQLite database file.
        device_id (str): device identifier to update.
        score (int): new trust score value.
        status (str, optional): new status (e.g. 'TRUSTED', 'QUARANTINED').
            Left unchanged if not provided.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    if status is not None:
        cursor.execute(
            "UPDATE devices SET score = ?, status = ? WHERE id = ?",
            (score, status, device_id),
        )
    else:
        cursor.execute(
            "UPDATE devices SET score = ? WHERE id = ?",
            (score, device_id),
        )
    conn.commit()
    conn.close()


def log_event(db_path, device_id, event_type, details=None):
    """
    Insert a row into the events table.

    Parameters:
        db_path (str): path to the SQLite database file.
        device_id (str): device the event relates to.
        event_type (str): short label for the event, e.g. "heartbeat",
            "auth_failure".
        details (str, optional): free-text extra info about the event.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO events (device_id, event_type, details) VALUES (?, ?, ?)",
        (device_id, event_type, details),
    )
    conn.commit()
    conn.close()
