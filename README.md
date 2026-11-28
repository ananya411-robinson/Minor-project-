# Zero-Trust IoT Mesh

A security gateway for IoT devices based on zero trust. No device is trusted by default. Every message has to prove who sent it and that it is fresh, and each device keeps a trust score that drops when it misbehaves. When the score gets too low, the device is cut off at the MQTT broker automatically.

This is my minor project. Phase 1 (rule based trust engine) is complete. Phase 2 adds ML based anomaly detection and network segmentation, see [docs/phase2-additions.md](zerotrust-iot-mesh/docs/phase2-additions.md).

Detailed setup guide: [zerotrust-iot-mesh/README.md](zerotrust-iot-mesh/README.md)

## Features

| Feature | Details |
|---|---|
| Message authentication | Every telemetry packet is signed with HMAC SHA-256 and checked by the gateway |
| Replay protection | Messages older than 10 seconds are rejected and sequence numbers must always increase |
| Trust scoring | Invalid signature: -20. Replayed or stale message: -30. Too many messages: -15. Out of range or malformed value: -10 |
| Broker login | No anonymous clients. Each device has its own MQTT username and password, and the ACL only lets it publish on its own topics |
| Quarantine | Below a score of 50 the gateway rewrites the Mosquitto ACL file and reloads the broker with SIGHUP |
| Recovery | An operator can reset a device's score from the dashboard to restore access |
| Dashboard | React UI with device cards, trust score charts, topology graph, event log and attack simulation buttons |

## Architecture

```mermaid
flowchart LR
    A[Device A: temperature] --> B((Mosquitto broker))
    C[Device B: motion] --> B
    D[Device C: actuator] --> B
    B --> E[Gateway listener]
    E --> F[Auth verifier]
    F --> G[Trust scorer]
    G -- score below 50 --> H[Quarantine manager]
    H -- rewrite ACL and reload --> B
    G --> I[(SQLite)]
    I --> J[FastAPI and WebSocket]
    J --> K[React dashboard]
```

## Tech stack

| Component | Technology |
|---|---|
| Device simulators | C, CMake, own MQTT client and SHA-256/HMAC code |
| Broker | Eclipse Mosquitto with ACLs |
| Gateway | Python, FastAPI, WebSockets, SQLite |
| Dashboard | React, Vite |
| Tests | pytest and a replay attack simulator |

## Repository layout

```
zerotrust-iot-mesh/
├── firmware/     C device simulators and shared crypto/MQTT code
├── gateway/      API, MQTT listener, auth verifier, trust scorer, quarantine manager
├── dashboard/    React operator UI
├── docs/         attack scenarios and Phase 2 plan
└── tests/        unit tests and replay attack simulation
```

## Quick start

Run everything from the `zerotrust-iot-mesh` folder.

```bash
cd zerotrust-iot-mesh

# one time: create broker users and passwords (not committed)
bash gateway/broker/setup_broker_users.sh

# broker
mosquitto -c gateway/broker/mosquitto.conf

# gateway, in a new terminal (FastAPI on port 8000 plus the MQTT listener)
set -a; source gateway/broker/credentials.env; set +a
cd gateway
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python3 run.py

# dashboard, in a new terminal (http://localhost:5173)
cd dashboard
npm install && npm run dev
```

Building and running the C device simulators is covered in the [detailed guide](zerotrust-iot-mesh/README.md).

## Demo scenarios

1. Normal operation: all devices show a trust score of 100.
2. Replay attack: run `python3 tests/mqtt_replay_attack_sim.py` or click Simulate Replay Attack. The device loses points and gets quarantined.
3. Compromised device: click Trigger Misbehave Mode on Device C. It sends bad values and broken signatures and gets quarantined.
4. Recovery: click Reset Trust Score to let the device reconnect.

## Phase 2 plan

* Isolation Forest anomaly detection on telemetry features
* Packet level blocking with nftables and VLAN based quarantine
* Peer gossip between devices for shared trust
