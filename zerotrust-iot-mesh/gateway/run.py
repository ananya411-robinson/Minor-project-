import uvicorn
import asyncio
import sys
import os

# Add the parent folder to the Python path to make imports work cleanly
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from gateway.core import db_models, mqtt_listener, quarantine_manager
from gateway.api import main as api_main
from gateway.api.websocket import manager

def on_listener_event(event_data):
    """
    Callback fired by the MQTT listener thread when a security event or status update occurs.
    Forwards the update thread-safely to the FastAPI WebSocket connections.
    """
    if api_main.running_loop:
        asyncio.run_coroutine_threadsafe(
            manager.broadcast(event_data),
            api_main.running_loop
        )
    else:
        print("Asyncio loop not running yet. event omitted:", event_data)

def main():
    print("==============================================")
    print("   Starting Zero-Trust IoT Mesh Gateway       ")
    print("==============================================")

    # 1. Initialize SQLite Database & seed devices
    db_models.init_db()
    print("Database initialized and seeded.")

    # 2. Apply initial quarantine rules (ACL rewrite)
    quarantine_manager.apply_quarantine_rules()

    # 3. Set the listener callback to push updates to WebSocket clients
    mqtt_listener.on_event_callback = on_listener_event

    # 4. Start the MQTT admin listener thread
    mqtt_client = mqtt_listener.start_listener()
    if mqtt_client:
        print("MQTT listener thread started successfully.")
    else:
        print("Error: Could not start MQTT listener thread. Check if broker is running on localhost:1883")
        # Continue anyway so the api and dashboard can still run

    # 5. Start the FastAPI API Server
    print("Starting FastAPI on http://127.0.0.1:8000")
    try:
        uvicorn.run("gateway.api.main:app", host="127.0.0.1", port=8000, log_level="info")
    finally:
        if mqtt_client:
            print("Stopping MQTT listener loop...")
            mqtt_client.loop_stop()
            mqtt_client.disconnect()

if __name__ == "__main__":
    main()
