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

## Setup & Running Guide

### 1. Prerequisites
Ensure you have the following installed on your machine:
- **Python 3.10+**
- **Node.js 18+** & **npm**
- **Clang** / **GCC** and **CMake**
- **Mosquitto MQTT Broker** (e.g. `brew install mosquitto` on macOS)

### 2. MQTT Broker Configuration
The broker does not accept anonymous clients. The gateway and every device log in with their own username and password, and the ACL only lets each device publish on its own topics. That is what makes the broker level quarantine work.

Create the users once (run from the `zerotrust-iot-mesh` folder):
```bash
bash gateway/broker/setup_broker_users.sh
```
This writes `gateway/broker/passwd` (hashed, read by Mosquitto) and `gateway/broker/credentials.env` (plain passwords for the gateway and devices). Both are in `.gitignore`.

Start Mosquitto from the same folder, because the paths in the config are relative to it:
```bash
mosquitto -c gateway/broker/mosquitto.conf
```
In every other terminal, load the credentials before starting the gateway, a device or the replay script:
```bash
set -a; source gateway/broker/credentials.env; set +a
```
The broker only listens on 127.0.0.1. To connect real devices over the network, change the `listener` line and enable TLS first.

### 3. Gateway Python Backend
Install dependencies and run the gateway (with the credentials loaded):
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

Run each device simulator in a separate terminal window after loading the credentials. Each one logs in to the broker with its own password (`ZT_DEVICE_A_PASSWORD` and so on), signs its telemetry and publishes it.

---

## Testing the Zero-Trust Policies
1. **Normal Flow**: Run the devices. You will see their cards on the dashboard glowing green with a trust score of 100. Telemetry data will update dynamically.
2. **Replay Attack**: Run the replay simulator:
   ```bash
   python3 tests/mqtt_replay_attack_sim.py
   ```
   Or click **"Simulate Replay Attack"** on the dashboard. The gateway will detect the duplicate sequence/stale timestamp, deduct points, and quarantine the device.
3. **Malfunctioning Device**: Press **"Trigger Misbehave Mode"** on Device C. The device will start sending out-of-range sensor values and corrupt signatures. The gateway will rapidly lower its score, trigger quarantine, block its connection, and show the quarantine status on the UI.
4. **Restoration**: Click **"Reset Trust Score"** on the quarantined device card in the dashboard. This restores its database status, rewrites the ACL file, reloads Mosquitto, and permits the device to reconnect.
