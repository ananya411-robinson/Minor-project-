# Zero-Trust IoT Mesh (Phase 1)

This project simulates a secure IoT network with zero-trust principles. Phase 1 focuses on:
- **Device Cryptographic Authentication**: SHA-256 HMAC signature verification on every telemetry packet.
- **Replay Protection**: Freshness check (10s window) and strict monotonic sequence number verification.
- **Rule-Based Trust Scoring**: Dynamic score evaluation based on authentication and behavior rules.
- **Dynamic Network Quarantine**: Automatic rewriting of Mosquitto ACLs and reloading via SIGHUP.
- **Operator Dashboard**: A React frontend with a glassmorphic design showing real-time logs, network graph, trust score lines, and attack simulation buttons.

---

## Repository Structure

```
zerotrust-iot-mesh/
├── firmware/         # C-based device simulators (desktop target)
│   ├── common/       # Shared MQTT socket-client & SHA-256/HMAC implementation
│   ├── device-a-...  # Temperature sensor
│   ├── device-b-...  # Motion detector
│   └── device-c-...  # Smart actuator (with misbehave mode)
├── gateway/          # Python backend, API, DB models, and policy engine
│   ├── broker/       # Mosquitto configs (mosquitto.conf, acl.conf)
│   ├── core/         # SQLite DB, Auth verifier, Scorer, and Quarantine manager
│   ├── api/          # FastAPI REST endpoints & WebSocket server
│   └── run.py        # Master run script (launches API + listener)
├── dashboard/        # React + Vite frontend
├── docs/             # Technical specifications & attack models
└── tests/            # Pytest test suite and simulation scripts
```

---

## Project status

**Phase 1, Week 1 — Broker foundation**
- Mosquitto running with `allow_anonymous true` and a pattern-based ACL (`pattern readwrite devices/%c/#`) for per-device topic isolation by MQTT client ID — see "Known trade-off" below for why this isn't per-device MQTT credentials.
- SQLite schema live via `gateway/core/db_models.py`: `devices` (device_id, status, shared_key, last_seq, last_timestamp, trust_score) and `events` (id, device_id, event_type, message, timestamp, details), auto-seeded with the three simulated devices (`device-a-temp`, `device-b-motion`, `device-c-actuator`).

**Phase 1, Week 2 — Gateway listener + HMAC verification**
- `gateway/core/auth_verifier.py` (`verify_message`) is the real device authentication: HMAC-SHA256 over `data:{data}|timestamp:{ts}|seq:{seq}`, timing-safe comparison, ±10s freshness window, strictly-monotonic sequence-number replay protection. Run it standalone with `python3 -m gateway.core.auth_verifier` — no broker needed.
- `gateway/core/mqtt_listener.py` subscribes to `devices/+/telemetry`, looks up each device's secret, verifies every message, and forwards pass/fail events onward (already wired into `trust_scorer`/`quarantine_manager` for Week 3+ scoring/quarantine logic).

### Bugs found and fixed this session
The broker/gateway integration had never actually been run end-to-end before. Found and fixed:
1. **Broker couldn't accept any connection at all.** `mosquitto.conf` required MQTT username/password auth (`allow_anonymous false`), but no client anywhere — firmware, `mqtt_listener.py`, or the test simulator — ever sent credentials. Fixed by switching to `allow_anonymous true`; real authentication is the per-message HMAC, not MQTT transport credentials.
2. **`quarantine_manager.py` wrote an ACL file that crashed the broker.** It generated `clientid <id>` rules, which isn't a real Mosquitto directive (confirmed against `man mosquitto.conf`: only `topic`, `user`, and `pattern` exist). Every gateway startup (`run.py` calls `apply_quarantine_rules()` on boot) would overwrite `acl.conf` with invalid syntax, and the broker would refuse to start/reload. Replaced it with a static `pattern readwrite devices/%c/#` rule — quarantine itself still works, since `auth_verifier.py` already checks `device["status"] == "quarantined"` independently at the application layer.
3. **`requirements.txt` was stale** — still said "Week 1: no dependencies," while the code already imports `paho-mqtt`, `fastapi`, `uvicorn`, `pydantic`. Pinned actual versions.

Verified end-to-end on 2026-08-28: broker starts clean; a correctly HMAC-signed message published to `devices/device-a-temp/telemetry` is received, verified, and logged by the running gateway listener; a device publishing on another device's topic is silently dropped by the ACL (confirmed by a second subscriber never receiving it).

### Known trade-off
Devices and the gateway all connect anonymously and are identified only by self-reported MQTT client ID, so `topic read devices/+/telemetry` is granted broadly (to every anonymous client) so the gateway can subscribe to every device — a device could technically also eavesdrop on another device's telemetry. Write access stays strictly per-device via the `%c` pattern rule, so message-forging isolation still holds; only read/privacy isolation is weaker than true per-identity ACLs. Tightening this would require real MQTT usernames/passwords wired into the firmware's C CONNECT packet (`firmware/common/src/mqtt_client.c`), which is out of scope for now.

### Next: Week 3 — trust scoring + quarantine logic
`trust_scorer.py` and `quarantine_manager.py` already exist in this branch but their scoring/quarantine behavior hasn't been reviewed or verified this session — treat as unverified until Week 3 work picks them up explicitly.

---

## Setup & Running Guide

### 1. Prerequisites
Ensure you have the following installed on your machine:
- **Python 3.10+**
- **Node.js 18+** & **npm**
- **Clang** / **GCC** and **CMake**
- **Mosquitto MQTT Broker** (e.g. `brew install mosquitto` on macOS)

### 2. MQTT Broker Configuration
Start Mosquitto using the project configuration:
```bash
# Start mosquitto broker
mosquitto -c gateway/broker/mosquitto.conf
```

### 3. Gateway Python Backend
Install dependencies and run the gateway:
```bash
cd gateway
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 run.py
```
This starts:
- The **FastAPI server** on `http://127.0.0.1:8000`.
- The **MQTT background listener** that processes telemetry and manages quarantine.

### 4. React Dashboard
Install packages and start the Vite dev server:
```bash
cd dashboard
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

### 5. Compile and Run Firmware Simulators
Using CMake to compile the desktop target C executables:
```bash
cd firmware
mkdir -p build && cd build
cmake ..
make
```
This generates three binaries in `firmware/build/bin/` (or in their respective build folders):
- `./device-a-temp`
- `./device-b-motion`
- `./device-c-actuator`

Run each device simulator in a separate terminal window. They will automatically connect to the broker, sign telemetry payloads, and publish them.

---

## Testing the Zero-Trust Policies
1. **Normal Flow**: Run the devices. You will see their cards on the dashboard glowing green with a trust score of 100. Telemetry data will update dynamically.
2. **Replay Attack**: Run the replay simulator:
   ```bash
   python3 -m pytest tests/mqtt_replay_attack_sim.py -s
   ```
   Or click **"Simulate Replay Attack"** on the dashboard. The gateway will detect the duplicate sequence/stale timestamp, deduct points, and quarantine the device.
3. **Malfunctioning Device**: Press **"Trigger Misbehave Mode"** on Device C. The device will start sending out-of-range sensor values and corrupt signatures. The gateway will rapidly lower its score, trigger quarantine, block its connection, and show the quarantine status on the UI.
4. **Restoration**: Click **"Reset Trust Score"** on the quarantined device card in the dashboard. This restores its database status, rewrites the ACL file, reloads Mosquitto, and permits the device to reconnect.



## Tesing with ananya:
Test 1 — Broker starts and listens correctly
bash
# Start Mosquitto with your config (foreground, verbose, so you see errors immediately)
 mosquitto_passwd -c /Users/philia/IOT/Minor-project-/zerotrust-iot-mesh/gateway/broker/password_file esp32-a
 ** this path worked on philia only , use your mac or windows laptop path **

 then : 
 cd /Users/philia/IOT/Minor-project-/zerotrust-iot-mesh
 mosquitto -c gateway/broker/mosquitto.conf -v

 brew services stop mosquitto ** to stop services 


## TIP: YOU NEW TO INSTALL : brew install mosquitto
if still not working , you need to run command : 
echo 'export PATH="/opt/homebrew/sbin:$PATH"' >> ~/.zshrc
source ~/.zshrc

Test 2. 
mosquitto_pub -h localhost -p 1883 -u esp32-a -P 620057 -t "devices/esp32-a/heartbeat" -m "test message"

IN another terminal : 
mosquitto_pub -h localhost -p 1883 -u esp32-a -P 620057 -t "devices/esp32-a/heartbeat" -m "hello world"



just a fix for test 3 : 
1. Why it failed earlier
From the Mosquitto log (

mosquitto.log
):

An older Mosquitto process was already running in the background on port 1883 with the old ACL rules loaded.
When you tried starting Mosquitto again, it logged Error: Address already in use and terminated.
As a result, your mosquitto_sub commands were still connecting to the old broker instance, which continued to deny subscription requests.
2. Actions Taken
Terminated old Mosquitto instance: Killed the background process bound to port 1883.
Started Mosquitto with updated config: Started the broker with the updated 

acl.conf
.
Verified Connection:
esp32-a connected successfully: New client connected from 127.0.0.1 as ... (u'esp32-a').