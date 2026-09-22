# Zero-Trust IoT Mesh (Phase 1)

This project simulates a secure IoT network with zero-trust principles. Phase 1 focuses on:
- **Device Cryptographic Authentication**: SHA-256 HMAC signature verification on every telemetry packet.
- **Replay Protection**: Freshness check (10s window) and strict monotonic sequence number verification.
- **Rule-Based Trust Scoring**: Dynamic score evaluation based on authentication and behavior rules.
- **Dynamic Network Quarantine**: Automatic rewriting of Mosquitto ACLs and reloading via SIGHUP.
- **Operator Dashboard**: A React frontend showing live device state, network topology, trust-score history and a security event log, plus a **Connect device** wizard that hands a new ESP32 its WiFi.

---

## Repository Structure

```
zerotrust-iot-mesh/
├── firmware/         # ESP32 firmware (ESP-IDF) and the desktop simulators
│   ├── common/       # Shared runtime: setup mode, WiFi, SNTP, HMAC, MQTT (ESP-IDF component + host code)
│   ├── device-a-temp/      # ESP-IDF project: temperature sensor
│   ├── device-b-motion/    # ESP-IDF project: motion detector
│   ├── device-c-actuator/  # ESP-IDF project: actuator (with misbehave mode)
│   └── sim/          # Original desktop C simulators (cmake)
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

> **Historical log.** The Week 1-2 notes below describe the project as it was then. Since Week 3 the broker
> sets `allow_anonymous false` and every client, including the gateway, authenticates with its own
> username and password. For how to run things *now*, use the **Runbook** below.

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

## Runbook: every manual command

Run everything from the **repo root** (`zerotrust-iot-mesh/`) unless a `cd` is shown.
Commands call `.venv/bin/python` directly, so nothing needs activating.

Every command below was run against this repo. Ones that **change device state** say so.

### What runs where

| What | Where |
| :--- | :--- |
| MQTT broker (Mosquitto) | tcp `:1883` |
| Gateway: listener + REST API + WebSocket | `http://127.0.0.1:8000` (Swagger at `/docs`, socket at `ws://127.0.0.1:8000/api/ws`) |
| Dashboard | `http://localhost:5173` |
| A board in setup mode | WiFi `ZT-<device-id>`, password `zt-setup-1234`, `http://192.168.4.1` |

Device identities: `device-a-temp`, `device-b-motion`, `device-c-actuator` (each is its own MQTT
username, client id and database row) and `gateway_admin` (the gateway itself). Their MQTT
passwords and HMAC keys live in `firmware/common/include/device_config.h`; the gateway's password is
`GATEWAY_PASS` in `gateway/core/mqtt_listener.py`. Rather than copy secrets around, the commands
below read them with these helpers. Paste them into any terminal that needs them:

```bash
H=firmware/common/include/device_config.h
pw() { grep -m1 "^#define $1 " $H | cut -d'"' -f2; }          # pw DEVICE_A_MQTT_PASS, pw DEVICE_A_KEY, ...
GP=$(grep -m1 '^GATEWAY_PASS' gateway/core/mqtt_listener.py | cut -d'"' -f2)
```

---

### 1. One-time setup

**Tools**
```bash
brew install mosquitto cmake node
echo 'export PATH="/opt/homebrew/sbin:$PATH"' >> ~/.zshrc && source ~/.zshrc   # so `mosquitto` is found
```

**Python environment** (at the repo root, *not* inside `gateway/`)
```bash
python3 -m venv .venv
.venv/bin/pip install -r gateway/requirements.txt
.venv/bin/pip install pytest            # only for the tests; not in requirements.txt
```

**Broker paths.** `gateway/broker/mosquitto.conf` hard-codes three absolute paths
(`password_file`, `acl_file`, `log_dest`). On a different machine or clone location, rewrite them:
```bash
grep -nE '^(password_file|acl_file|log_dest)' gateway/broker/mosquitto.conf     # see current paths
sed -i '' "s|/Users/philia/IOT/Minor-project-/zerotrust-iot-mesh|$PWD|g" gateway/broker/mosquitto.conf   # macOS sed
```

**Broker users.** Only needed on a fresh machine. `-c` **creates and overwrites** the file, so leave it
off when adding a single user. Paste the `pw` and `GP` helpers from above first.
```bash
mosquitto_passwd -c -b gateway/broker/password_file device-a-temp   "$(pw DEVICE_A_MQTT_PASS)"
mosquitto_passwd    -b gateway/broker/password_file device-b-motion   "$(pw DEVICE_B_MQTT_PASS)"
mosquitto_passwd    -b gateway/broker/password_file device-c-actuator "$(pw DEVICE_C_MQTT_PASS)"
mosquitto_passwd    -b gateway/broker/password_file gateway_admin    "$GP"
```
`gateway/broker/acl.conf` is **generated** by the gateway at every start. Never hand-edit it.

**Dashboard**
```bash
(cd dashboard && npm install)
```

**ESP-IDF v5.3.2** (skip if `idf.py --version` already works)
```bash
mkdir -p ~/esp && cd ~/esp
git clone --depth 1 --branch v5.3.2 --recursive --shallow-submodules https://github.com/espressif/esp-idf.git
cd esp-idf && ./install.sh esp32
```
Then, in **every new terminal** you build firmware from: `. ~/esp/esp-idf/export.sh`.
For VS Code: *ESP-IDF: Configure ESP-IDF Extension* -> **Use existing setup** -> `~/esp/esp-idf`
and `~/.espressif`. The board's USB chip is a CP2102; if it doesn't appear as a port, install the
Silicon Labs CP210x driver.

---

### 2. Run the system

Start in this order. The gateway signals the broker on startup to reload the ACL.

```bash
# Terminal 1: broker (foreground; add -v to log every packet)
mosquitto -c gateway/broker/mosquitto.conf

# Terminal 2: gateway = MQTT listener + API + WebSocket. Must be run from the repo root.
.venv/bin/python -m gateway.run

# Terminal 3: dashboard
cd dashboard && npm run dev
```
Open **http://localhost:5173**. (`cd gateway && python3 run.py` does not work: it fails with
`ModuleNotFoundError: No module named 'gateway'`.)

```bash
# is everything up?
lsof -nP -iTCP:1883 -sTCP:LISTEN       # broker
lsof -nP -iTCP:8000 -sTCP:LISTEN       # gateway
lsof -nP -iTCP:5173 -sTCP:LISTEN       # dashboard
curl -s http://127.0.0.1:8000/         # {"status":"ok"}

# broker as a background process, and its log
mosquitto -c gateway/broker/mosquitto.conf -d
tail -f gateway/broker/mosquitto.log

# reload passwords + ACL without restarting the broker
pkill -HUP mosquitto

# stop everything
pkill -f gateway.run; pkill -f vite; pkill mosquitto
```

---

### 3. Connect an ESP32

Each device folder is its **own ESP-IDF project**. Identity comes from which folder you build; there
is nothing to configure per board, and no WiFi credentials go in the source.

**Build, flash, watch.** Run this in a normal Terminal window: `monitor` needs a real TTY.
```bash
ls /dev/cu.usbserial*                      # find the port (compare before/after plugging in)

. ~/esp/esp-idf/export.sh
cd firmware/device-a-temp                  # or device-b-motion / device-c-actuator
idf.py set-target esp32                    # once per project folder
idf.py build
idf.py -p /dev/cu.usbserial-0001 flash monitor      # exit the monitor with Ctrl+]
```
Other useful ones: `idf.py flash`, `idf.py monitor`, `idf.py size`, `idf.py fullclean`.
If flashing says **Failed to connect**, hold **BOOT**, tap **EN**, release BOOT and retry. If it fails
with `termios.error: (22, 'Invalid argument')`, unplug and replug the USB cable.

**Give it WiFi: dashboard route.** A board with no saved network starts its own setup WiFi:
`ZT-device-a-temp`, `ZT-device-b-motion`, or `ZT-device-c-actuator`. Any modern browser works.

1. Dashboard -> **Start device setup**. Enter the router WiFi name/password and click **Continue**.
   The gateway address is filled in automatically.
2. Use this computer's normal WiFi menu to join the named board network with password
   `zt-setup-1234`. Keep the dashboard page open.
3. The dashboard discovers the board at `192.168.4.1` and asks it to sign a random challenge with
   its enrolled HMAC key. A forged or unknown board cannot receive the router credentials.
4. Confirm the device name and **identity verified**, then click **Authorize & connect**.
5. Rejoin the router WiFi. The device restarts onto it and its dashboard card goes **Online** after
   clock sync and the first valid telemetry message (normally about 20–30 seconds on a cold boot).

Before provisioning, `idf.py monitor` confirms the setup network is ready:
```text
zt: setup: WiFi 'ZT-device-a-temp' ready; use dashboard Connect device
```

```bash
networksetup -setairportnetwork en0 "ZT-device-a-temp" zt-setup-1234          # join the board's WiFi
networksetup -setairportnetwork en0 "<your-ssid>" "<your-wifi-password>"      # go back
networksetup -listallhardwareports                                            # if WiFi is not en0
```

**Give it WiFi: by hand, no dashboard.** Read this computer's address *before* joining the board's
WiFi, because afterwards it will be a `192.168.4.x` address.
```bash
BROKER=$(ipconfig getifaddr en0)           # 1. while still on your normal WiFi
# 2. join ZT-<device-id> (command above), then:
curl http://192.168.4.1/info               # -> {"device_id":"device-a-temp","mac":"...","mode":"setup"}
curl -X POST http://192.168.4.1/provision -H 'Content-Type: application/json' \
     -d '{"ssid":"<your-ssid>","password":"<your-wifi-password>","broker":"'"$BROKER"'"}'
# 3. rejoin your WiFi; the board reboots and connects
```
The same steps through the gateway (this is what the dashboard calls):
```bash
curl -s http://127.0.0.1:8000/api/provision/network                # this computer's address (ssid is null on macOS 15)
curl -s http://127.0.0.1:8000/api/provision/probe                  # is a board in setup mode reachable?
curl -s -X POST http://127.0.0.1:8000/api/provision/send -H 'Content-Type: application/json' \
     -d '{"ssid":"<your-ssid>","password":"<your-wifi-password>","broker":"'"$BROKER"'"}'
```

**Change or forget a board's network**
- Hold **BOOT** for 5 s **while it is running**. Do not hold it through a reset: that enters the ROM bootloader instead.
- Or wipe the whole chip (saved WiFi *and* the sequence counter), then flash again:
  `idf.py -p /dev/cu.usbserial-0001 erase-flash`

**What a healthy boot looks like in the monitor**
```
zt: nvs: resuming seq=1
zt: creds: using dashboard-provisioned network 'iphone' ...
zt: wifi: CONNECTED, IP=172.20.10.x
zt: sntp: TIME VALID after ~20s uptime          <- nothing publishes before this line
zt: mqtt: CONNECTED (sock=...)
zt: sign: data:22.31|timestamp:...|seq:1
zt: pub : OK devices/device-a-temp/telemetry <- {...}
zt: nvs : seq=2 persisted in ~4000us
```

**Device C: trigger misbehaviour on stage.** Press its **BOOT** button while it runs (toggles it), or
set `#define MISBEHAVE_MODE 1` in `firmware/device-c-actuator/main/main.c` and rebuild and flash.
`MISBEHAVE_BAD_HMAC` (same file) picks the failure: `1` = invalid signature, `0` = replayed sequence.

---

### 4. Run without hardware

```bash
.venv/bin/python tests/device_simulator.py device-a-temp     # or device-b-motion / device-c-actuator; Ctrl+C stops

# the original C simulators (talk to the broker on 127.0.0.1)
cd firmware/sim && mkdir -p build && cd build && cmake .. && make
./device-a-temp                                              # ./device-b-motion, ./device-c-actuator
```
The C `device-c-actuator` also obeys commands. **Changes state**: this quarantines it.
```bash
mosquitto_pub -h 127.0.0.1 -u gateway_admin -P "$GP" -t devices/device-c-actuator/commands -m MISBEHAVE_ON
mosquitto_pub -h 127.0.0.1 -u gateway_admin -P "$GP" -t devices/device-c-actuator/commands -m MISBEHAVE_OFF   # ON / OFF also work
```
If a simulator (or board) has been silent for more than 45 s, its first message costs one
`rate_anomaly` (-10). That is the gateway working as designed.

---

### 5. Attack and recovery demos (all change device state)

**Quarantine / release** from the dashboard buttons, or:
```bash
curl -s -X POST http://127.0.0.1:8000/api/devices/device-a-temp/quarantine \
     -H 'Content-Type: application/json' -d '{"status":"quarantined"}'
curl -s -X POST http://127.0.0.1:8000/api/devices/device-a-temp/release       # score comes back at 50 ("probation")
```

**Forged signature** (`INVALID_HMAC`, -30):
```bash
mosquitto_pub -h 127.0.0.1 -u device-a-temp -P "$(pw DEVICE_A_MQTT_PASS)" -t devices/device-a-temp/telemetry \
  -m '{"data": 22.00, "timestamp": '"$(date +%s)"', "seq": 1, "hmac": "00"}'
```

**Replay** (`REPLAY_SEQUENCE`, -25). Sign one valid message and send the identical bytes twice:
```bash
KEY=$(pw DEVICE_A_KEY); PW=$(pw DEVICE_A_MQTT_PASS); TS=$(date +%s); SEQ=9999
SIG=$(printf %s "data:24.50|timestamp:$TS|seq:$SEQ" | openssl dgst -sha256 -hmac "$KEY" | awk '{print $NF}')
MSG="{\"data\": 24.50, \"timestamp\": $TS, \"seq\": $SEQ, \"hmac\": \"$SIG\"}"
mosquitto_pub -h 127.0.0.1 -u device-a-temp -P "$PW" -t devices/device-a-temp/telemetry -m "$MSG"   # accepted
sleep 2
mosquitto_pub -h 127.0.0.1 -u device-a-temp -P "$PW" -t devices/device-a-temp/telemetry -m "$MSG"   # rejected
```
`tests/mqtt_replay_attack_sim.py` is meant to do this but is **currently broken**: it publishes
without credentials and the broker refuses anonymous clients.

**Reset a device to a clean 100.** Stop the gateway first, and restart it after: it rewrites the ACL
from the database on start, which is what restores broker access.
```bash
sqlite3 gateway/mesh_gateway.db "update devices set trust_score=100, status='trusted', last_seq=0, last_timestamp=0 where device_id='device-a-temp';"
```
To start from a factory-fresh database, stop the gateway and `rm gateway/mesh_gateway.db`. The next
start recreates it and re-seeds the three devices.

---

### 6. Look inside

```bash
curl -s http://127.0.0.1:8000/api/devices | python3 -m json.tool
curl -s http://127.0.0.1:8000/api/devices/device-a-temp | python3 -m json.tool
curl -s 'http://127.0.0.1:8000/api/events?limit=20&device_id=device-a-temp' | python3 -m json.tool
open http://127.0.0.1:8000/docs                     # interactive API docs

# watch live telemetry (the gateway may only subscribe to devices/+/telemetry). -W 30 stops after 30 s.
mosquitto_sub -h 127.0.0.1 -u gateway_admin -P "$GP" -t 'devices/+/telemetry' -v -W 30

sqlite3 -header -column gateway/mesh_gateway.db "select device_id,status,trust_score,last_seq,last_timestamp from devices;"
sqlite3 -header -column gateway/mesh_gateway.db "select datetime(timestamp,'unixepoch','localtime') t, device_id, event_type, message from events order by id desc limit 20;"

cat gateway/broker/acl.conf                         # a "#QUARANTINED#" prefix marks a revoked write permission
tail -f gateway/broker/mosquitto.log
```

---

### 7. Tests and checks

```bash
.venv/bin/python -m pytest tests -q                 # whole suite
python3 tests/test_firmware_signing.py              # firmware sign-string vs the real verifier
python3 -m gateway.core.trust_scorer                # standalone scorer demo + asserts
python3 -m gateway.core.auth_verifier               # standalone verifier demo (see note)
(cd dashboard && npm run build && npm run lint)
```
Note: `auth_verifier`'s standalone demo prints `[FAIL] reused seq`. That case predates the restart
allowance in `docs/protocol-spec.md` §9.3 and is stale. The verifier is right and the pytest suite covers it.

---

### 8. When something is wrong

| Symptom | Fix |
| :--- | :--- |
| Broker: `Address already in use` | An old broker holds :1883 with old rules. `lsof -nP -iTCP:1883 -sTCP:LISTEN`, then `pkill mosquitto` (or `brew services stop mosquitto`). |
| `Connection refused` / `not authorised` / CONNACK 4-5 | Wrong password, or the user is missing from `password_file`. Re-run the `mosquitto_passwd -b` line, then `pkill -HUP mosquitto`. |
| Dashboard: "Can't reach the gateway" | The gateway isn't running, or was started from the wrong folder. Use `.venv/bin/python -m gateway.run` from the repo root. |
| Board connects but never shows up | Gateway prints `UNREGISTERED` (not in the DB); or it is quarantined (`acl.conf`); or `STALE_TIMESTAMP` (clock). |
| Monitor loops on `wifi: DISCONNECTED (reason=201)` or `15` | Wrong SSID or password, or a 5 GHz network. iPhone hotspot: turn on **Maximize Compatibility**. |
| Board keeps `mqtt: CONNECT failed` after setup | This computer's address changed, or a firewall is blocking :1883. Check `nc -vz <address> 1883`. Fix the address by BOOT-holding the board and running setup again. |
| Board stuck on an old network | Hold BOOT for 5 s while it is running. |
| Wizard never finds the board | This computer isn't on `ZT-<device-id>`. `curl http://192.168.4.1/info` must answer. |

---


## Tesing with ananya:

> **Stale.** One teammate's scratch notes from before the broker needed per-device credentials. The
> `esp32-a` user does not exist in `password_file`. Use the **Runbook** above instead.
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





Run these in three separate Terminal windows/tabs:
# Terminal 1 — MQTT broker
cd /Users/philia/IOT/Minor-project-/zerotrust-iot-mesh
mosquitto -c gateway/broker/mosquitto.conf
# Terminal 2 — Gateway API
cd /Users/philia/IOT/Minor-project-/zerotrust-iot-mesh
.venv/bin/python -m gateway.run
# Terminal 3 — Dashboard
cd /Users/philia/IOT/Minor-project-/zerotrust-iot-mesh/dashboard
npm run dev
Then open: http://localhost:5173
Stop all three:
pkill -f 'gateway\.run|vite'; pkill mosquitto