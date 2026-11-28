"""
MQTT broker credentials for the gateway.

Credentials come from environment variables so they are never committed.
Run gateway/broker/setup_broker_users.sh once to generate them; it writes
gateway/broker/credentials.env, which you can load with:

    set -a; source gateway/broker/credentials.env; set +a
"""
import os

GATEWAY_USER = os.environ.get("ZT_GATEWAY_USER", "gateway_admin")


def gateway_password():
    password = os.environ.get("ZT_GATEWAY_PASSWORD")
    if not password:
        print("Warning: ZT_GATEWAY_PASSWORD is not set. The broker will reject the gateway. "
              "Run gateway/broker/setup_broker_users.sh and load credentials.env.")
    return password


def gateway_auth():
    """Auth dict for paho.mqtt.publish.single()."""
    return {"username": GATEWAY_USER, "password": gateway_password()}


def apply_to_client(client):
    """Set username and password on a paho Client before connect()."""
    client.username_pw_set(GATEWAY_USER, gateway_password())
