# Zero-Trust IoT Mesh

A security framework and monitoring gateway for IoT networks applying zero-trust principles: **never trust, always verify**. 

Traditional IoT networks authenticate devices once during connection handshake, leaving communication vulnerable to lateral movement, session hijacking, packet replay, and rogue message injection. This project implements continuous, per-packet authentication and real-time behavioral monitoring across MQTT networks.

---

## Key Capabilities

- **Continuous Device Authentication**: Every telemetry packet is signed with a device-unique HMAC-SHA256 pre-shared key (PSK). Sessions are never trusted implicitly.
- **Robust Anti-Replay Protection**: Dual-factor replay prevention combining a 10-second freshness window and strict sequence numbers, with signed timestamp validation to distinguish benign device reboots from captured replays.
- **Rule-Based Dynamic Trust Scoring**: An asymmetric 0–100 trust scalar. Violations (forgery, replay, flooding) drop trust sharply; re-earning trust requires sustained valid telemetry.
- **Dual-Layer Quarantine Enforcement**:
  - **Broker Layer**: Automatically rewrites Mosquitto ACLs (`acl.conf`) to comment out publish permissions and triggers dynamic reload via `SIGHUP`. Read access to command topics is preserved so devices can receive recovery instructions.
  - **Application Layer**: Rejects quarantined nodes directly in SQLite state, providing defense-in-depth even if broker configs drift.
- **Real-Time Operator Dashboard**: React 19 + Vite frontend featuring live device cards, SVG trust score meters, dynamic network topology, 5-second sampled score history, filterable security audit logs, and an onboarding wizard for provisioning factory-fresh ESP32 nodes over temporary SoftAP (`ZT-<device_id>`).

---

## System Architecture

```mermaid
flowchart TD
    subgraph Edge Nodes
        A[device-a-temp]
        B[device-b-motion]
        C[device-c-actuator]
    end

    subgraph Transport
        Broker[Mosquitto MQTT Broker :1883]
    end

    subgraph Gateway Core
        Listener[MQTT Ingestion Listener]
        Verifier[HMAC & Replay Verifier]
        Scorer[Trust Scorer]
        Quarantine[Quarantine Manager]
        DB[(SQLite DB)]
    end

    subgraph Operator Interface
        API[FastAPI & WebSockets :8000]
        UI[React Dashboard :5173]
    end

    Edge Nodes -->|Signed Telemetry| Broker
    Broker -->|Ingest Stream| Listener
    Listener --> Verifier
    Verifier --> Scorer
    Scorer --> Quarantine
    Quarantine -.->|Rewrite ACL & SIGHUP| Broker
    Quarantine --> DB
    Scorer --> DB
    API <--> DB
    API <--> UI
```

---

## Repository Structure

```
zerotrust-iot-mesh/
├── gateway/          # Python gateway policy engine, broker configs, and API
│   ├── api/          # FastAPI REST routers and WebSocket broadcaster
│   ├── broker/       # Mosquitto broker configuration, ACLs, and password files
│   ├── core/         # SQLite schema, HMAC verifier, trust scorer, quarantine manager
│   ├── requirements.txt
│   └── run.py        # Gateway master launcher (runs MQTT listener + API)
├── dashboard/        # React + Vite operator dashboard
│   ├── src/          # Components (Topology, TrustChart, EventLog, Modal, Cards)
│   ├── package.json
│   └── README.md
├── docs/             # Architecture, protocol specifications, and threat models
│   ├── attack-scenarios.md
│   ├── protocol-spec.md
│   └── phase2-additions.md
├── tests/            # Test suite, device simulators, and replay attack scripts
│   ├── conftest.py
│   ├── device_simulator.py
│   ├── mqtt_replay_attack_sim.py
│   └── test_*.py
└── README.md
```

---

## Quickstart

### 1. Prerequisites
- **macOS / Linux** host system
- **Python 3.12+**
- **Node.js 18+** & npm
- **Mosquitto MQTT broker** (`brew install mosquitto` on macOS, or `apt install mosquitto` on Debian/Ubuntu)

### 2. Environment Setup

**Python Virtual Environment:**
```bash
# From the repository root (zerotrust-iot-mesh/):
python3 -m venv .venv
.venv/bin/pip install -r gateway/requirements.txt
.venv/bin/pip install pytest
```

**Broker Configuration Paths:**
`gateway/broker/mosquitto.conf` references paths for passwords, ACLs, and logs. Update them to match your checkout path if needed:
```bash
sed -i '' "s|/Users/philia/IOT/Minor-project-/zerotrust-iot-mesh|$PWD|g" gateway/broker/mosquitto.conf
```

**Dashboard Setup:**
```bash
cd dashboard && npm install && cd ..
```

---

## Running the Stack

Run each component in a separate terminal:

### Terminal 1: Mosquitto Broker
```bash
mosquitto -c gateway/broker/mosquitto.conf
```
*Listens on port 1883. Rejects anonymous access (`allow_anonymous false`).*

### Terminal 2: Gateway Master Process
```bash
.venv/bin/python gateway/run.py
```
*Initializes SQLite (`gateway/mesh_gateway.db`), regenerates `acl.conf`, launches the background Paho MQTT listener, and starts the FastAPI/WebSocket server on `http://127.0.0.1:8000`.*

### Terminal 3: Operator Dashboard
```bash
cd dashboard && npm run dev
```
*Opens on `http://localhost:5173`. Shows live device status, trust graphs, and security alerts.*

---

## Simulating Edge Devices & Attack Scenarios

### 1. Running Simulated Nodes (No Hardware Required)
Simulate healthy sensor nodes publishing valid HMAC-signed telemetry every 5 seconds:
```bash
.venv/bin/python tests/device_simulator.py device-a-temp
# Or in other terminals:
.venv/bin/python tests/device_simulator.py device-b-motion
.venv/bin/python tests/device_simulator.py device-c-actuator
```

### 2. Simulating a Telemetry Replay Attack
Runs an automated attack simulation: publishes a valid message, waits 2 seconds, and replays the identical packet:
```bash
.venv/bin/python tests/mqtt_replay_attack_sim.py
```
*Outcome: The gateway verifies the first message, rejects the duplicate as `REPLAY_SEQUENCE`, deducts 25 points, and logs the attack in the audit trail.*

### 3. Simulating a Forged HMAC Signature
Attempt to inject spoofed sensor readings with an invalid signature:
```bash
mosquitto_pub -h 127.0.0.1 -u device-a-temp -P "pw_device_a_temp" \
  -t "devices/device-a-temp/telemetry" \
  -m '{"data": 99.9, "timestamp": '"$(date +%s)"', "seq": 500, "hmac": "deadbeefdeadbeef"}'
```
*Outcome: Verification fails with `INVALID_HMAC`, deducting 30 points. If the score falls below 20, the device is immediately quarantined.*

### 4. Manual Quarantine & Release
You can quarantine or release nodes directly from the dashboard UI buttons or via REST API:
```bash
# Quarantine device:
curl -X POST http://127.0.0.1:8000/api/devices/device-a-temp/quarantine \
  -H "Content-Type: application/json" -d '{"status":"quarantined"}'

# Release device to probation (score restored to 50):
curl -X POST http://127.0.0.1:8000/api/devices/device-a-temp/release
```

---

## Policy Thresholds & Scoring Summary

Devices start with an initial score of `100`:

| Policy Status | Score Range | Behavior |
| :--- | :---: | :--- |
| **`TRUSTED`** | `50 – 100` | Full publish/subscribe privileges. Normal operational state. |
| **`SUSPICIOUS`** | `20 – 49` | Flagged on dashboard. Ingested with warning audit logs. |
| **`QUARANTINED`** | `0 – 19` | Publish access revoked in Mosquitto ACL and gateway DB. |

| Event Code | Score Impact | Rationale |
| :--- | :---: | :--- |
| *Valid telemetry* | **+5** | Slow recovery. Asymmetric against penalties. |
| `INVALID_HMAC` | **-30** | Forged packet or compromised pre-shared key. |
| `UNKNOWN_DEVICE` | **-30** | Traffic from unregistered device ID. |
| `REPLAY_SEQUENCE`| **-25** | Valid signature with stale or duplicate sequence counter. |
| `STALE_TIMESTAMP`| **-20** | Packet timestamp outside 10s freshness window. |
| `MISSING_FIELDS` | **-15** | Malformed JSON or invalid schema types. |
| `rate_anomaly`   | **-10** | Cadence out of expected bounds (<3s or >45s). |

---

## Verification & Automated Tests

Run the complete test suite:
```bash
# Automated unit & integration tests
pytest zerotrust-iot-mesh/tests

# Standalone engine checks
python3 -m gateway.core.auth_verifier
python3 -m gateway.core.trust_scorer
python3 -m gateway.core.quarantine_manager selftest
python3 zerotrust-iot-mesh/tests/test_firmware_signing.py

# Frontend linting and production build
cd dashboard && npm run lint && npm run build
```

---

## Troubleshooting

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| `Address already in use` on port 1883 | A previous Mosquitto instance is still running in background. | Run `pkill mosquitto` or `brew services stop mosquitto`. |
| `Connection refused` / `not authorised` on broker | Password mismatch or missing entry in `password_file`. | Verify credentials in `gateway/broker/password_file` and reload with `pkill -HUP mosquitto`. |
| Dashboard shows "Can't reach the gateway" | Gateway API server is not running on port 8000. | Start `.venv/bin/python gateway/run.py` from repository root. |
| `ModuleNotFoundError: No module named 'gateway'` | Running script with incorrect working directory. | Use `gateway/run.py` directly; top-level directory is now resolved dynamically in `sys.path`. |
| Node stuck in quarantine after manual fix | Score is below 20 or ACL still has `#QUARANTINED#`. | Click **Release** in dashboard or send `POST /api/devices/{id}/release`. |