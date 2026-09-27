import asyncio
import os
import sys

# Ensure repository root is on sys.path so this script runs cleanly from any working directory
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import uvicorn

from gateway.api import main as api_main
from gateway.api.websocket import manager
from gateway.core import db_models, mqtt_listener, quarantine_manager


def on_listener_event(event_data):
    """Bridge Paho's worker thread into FastAPI's asyncio event loop safely."""
    if api_main.running_loop and api_main.running_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            manager.broadcast(event_data), api_main.running_loop
        )


def main():
    db_models.init_db()
    quarantine_manager.apply_quarantine_rules()
    mqtt_listener.on_event_callback = on_listener_event

    # Paho's loop_start() owns MQTT network I/O in one background thread while
    # uvicorn owns the main asyncio loop. This matches both libraries' native
    # models and avoids blocking FastAPI or coupling core code to FastAPI.
    mqtt_client = mqtt_listener.start_listener()
    if mqtt_client is None:
        print("MQTT listener unavailable; starting the API without live telemetry.")

    try:
        uvicorn.run(api_main.app, host="127.0.0.1", port=8000, log_level="info")
    finally:
        if mqtt_client is not None:
            mqtt_client.loop_stop()
            mqtt_client.disconnect()


if __name__ == "__main__":
    main()
