# Zero-Trust IoT Mesh — Protocol Specification (Phase 1, as-built)

**Status:** as-built. Every topic, field name, function signature and constant
below was read out of the code in this repository, not from a design draft.
Verified against a live Mosquitto 2.1.2 broker.

**Scope:** Weeks 1–3 — broker, credentials, message authentication, trust
scoring, quarantine enforcement. The FastAPI/WebSocket layer under
`gateway/api/` is Week 4 and is not specified here.

> **Known defects are listed in §9.** At least one (§9.1) causes healthy
> devices to be quarantined. Read §9 before running a demo.

---

## 1. Identities and devices

Three device identities exist. The same string is used as the MQTT client id,
the MQTT username, the ACL `user` name, and the `devices.device_id` primary key
— one name for a device everywhere in the system.

| device_id | Role | Telemetry publish interval | Source |
| :--- | :--- | :--- | :--- |
| `device-a-temp` | Temperature sensor | 3 s (`sleep(3)`) | `firmware/device-a-temp/main/main.c` |
| `device-b-motion` | Motion detector | 4 s (`sleep(4)`) | `firmware/device-b-motion/main/main.c` |
| `device-c-actuator` | Smart actuator | 5 s normal / 1 s in misbehave mode | `firmware/device-c-actuator/main/main.c` |

Plus one non-device identity:

| Username | Role |
| :--- | :--- |
| `gateway_admin` | The gateway's MQTT listener (`gateway/core/mqtt_listener.py`). Only identity with cross-device access. |

Devices are seeded into SQLite by `db_models.init_db()`.

---

## 2. Topic structure

| Topic | Direction | Notes |
| :--- | :--- | :--- |
| `devices/<device_id>/telemetry` | Device → Broker → Gateway | Signed sensor readings. |
| `devices/<device_id>/commands` | Gateway → Broker → Device | Plain text, **unsigned** (see §9.4). Only `device-c-actuator` subscribes. |

The gateway subscribes to `devices/+/telemetry`.

Command payloads currently in use: `ON`, `OFF`, `MISBEHAVE_ON`, `MISBEHAVE_OFF`.

---

## 3. The two credentials

Every device holds **two independent secrets**. They protect different things
and are deliberately never mixed.

| | MQTT password | HMAC pre-shared key |
| :--- | :--- | :--- |
| **Example** | `pw_device_a_temp` | `key_device_a_secret_temp_sensor` |
| **Stored in** | `gateway/broker/password_file` (hashed by `mosquitto_passwd`) | `devices.shared_key` column in SQLite |
| **Does the broker see it?** | Yes — it checks it | **No, never** |
| **Checked by** | Mosquitto, at CONNECT | `gateway/core/auth_verifier.py`, per message |
| **Proves** | "this *connection* belongs to device-a-temp" | "this *specific reading* was produced by device-a-temp and has not been altered or replayed" |
| **Granularity** | Per session | Per message |
| **Failure code** | CONNACK 4 / 5 | `INVALID_HMAC` |
| **Device-side source** | `DEVICE_A_MQTT_PASS` in `firmware/common/include/device_config.h` | `DEVICE_A_KEY` in the same file |

### Why both are required

**The MQTT password alone is not enough.** It authenticates a TCP session, not
the bytes flowing over it. A compromised device, or anyone who has extracted the
password from firmware, can publish arbitrary readings on its own topic all day
— every one of them correctly "authenticated". It also says nothing about
whether a message is fresh, so captured traffic can be replayed verbatim.

**The HMAC key alone is not enough.** Without broker credentials the broker
cannot distinguish clients, and Mosquitto ACLs can only be keyed on a `user` —
there is **no per-client-id ACL directive**. With `allow_anonymous true` there
is therefore no way to revoke one specific device's publish rights: quarantine
would be advisory only, enforced after the message already reached the gateway.

So: the password makes quarantine *enforceable at the broker* (§7); the HMAC
makes each message *individually trustworthy* (§5). Zero trust means both, at
different layers. Compromising one does not defeat the other.

---

## 4. Message payload

Telemetry payloads are JSON objects with exactly four fields.

| Field | Type | Description |
| :--- | :--- | :--- |
| `data` | number | Sensor reading. Float for `device-a-temp`; integer `0`/`1` for `device-b-motion` and `device-c-actuator`. |
| `timestamp` | integer | Unix epoch seconds at message creation, from the **device's** clock. |
| `seq` | integer | Monotonically increasing counter, starts at 1, resets to 1 on device restart (see §9.3). |
| `hmac` | string | Lowercase 64-char hex HMAC-SHA256 over the sign string in §5.1. |

### Example (device-a-temp)

```json
{"data": 24.80, "timestamp": 1788828600, "seq": 142, "hmac": "ebf56cd134f2c338574e884fcc55dc430209b3e0eda7f0628ac2d958f6141cf7"}
```

`device-b-motion` / `device-c-actuator` send `"data": 0` or `"data": 1`.

---

## 5. Message authentication

### 5.1 Sign string

```
data:<data_str>|timestamp:<timestamp>|seq:<seq>
```

For the example above: `data:24.80|timestamp:1788828600|seq:142`

`data_str` must be byte-identical on both sides. The rule as actually
implemented in `auth_verifier.verify_message()`:

| Python type after `json.loads` | Formatting | C side |
| :--- | :--- | :--- |
| `float` | `f"{data:.2f}"` → `24.80` | `sprintf("%.2f")` |
| `bool` | `"1"` / `"0"` | *(no firmware sends JSON booleans)* |
| anything else (`int`, `str`) | `str(data)` → `0` | `sprintf("%d")` |

The `float` branch is tested **before** the `bool` branch. Integers take the
`str()` path, so `0` signs as `"0"`, not `"0.00"`.

### 5.2 Signature

```
hmac = HMAC-SHA256(shared_key, sign_string)   # lowercase hex, 64 chars
```

Compared with `hmac.compare_digest()` (constant time).

Device side: `hmac_sha256_hex()` in `firmware/common/src/hmac_auth.c`.

### 5.3 `verify_message(device_id, payload)`

`gateway/core/auth_verifier.py`. Returns `(is_valid: bool, reason: str | None)`.
On success: `(True, None)`.

Checks run **in this order** — the first failure short-circuits, so the reason
code tells you which check fired:

| # | Check | Reason on failure |
| :--- | :--- | :--- |
| 1 | All of `data`, `timestamp`, `seq`, `hmac` present | `MISSING_FIELDS` |
| 2 | Device exists in the `devices` table | `UNKNOWN_DEVICE` |
| 3 | Device status is not `quarantined` | `DEVICE_QUARANTINED` |
| 4 | HMAC matches | `INVALID_HMAC` |
| 5 | `abs(gateway_now - timestamp) <= 10` | `STALE_TIMESTAMP` |
| 6 | `seq > devices.last_seq` | `REPLAY_SEQUENCE` |

Because check 3 precedes 4, a quarantined device's messages are rejected
without the HMAC ever being computed. This is the application-layer half of
quarantine enforcement (§7).

`devices.last_seq` and `devices.last_timestamp` are advanced by
`db_models.update_device_metrics()` **only on a fully valid message**, so a
rejected message cannot move the replay watermark.

---

## 6. Trust scoring

`gateway/core/trust_scorer.py`. Pure — no MQTT, no database imports, no clock.
All state the caller does not supply lives in one module-level dict.

### 6.1 `update_score(current_score, verify_result)`

Returns the new score, clamped to `0..100`. `verify_result` may be the
`(is_valid, reason)` tuple from `verify_message()`, a bare reason string,
`None`/`"ok"` for success, or a dict with a `reason` key.

| Reason | Delta | Rationale |
| :--- | ---: | :--- |
| *(success)* | **+5** | Slow recovery. Asymmetric against the penalties by design. |
| `INVALID_HMAC` | **−30** | No benign cause; the key never leaves the device. |
| `UNKNOWN_DEVICE` | **−30** | An unenrolled identity has no reason to publish. |
| `REPLAY_SEQUENCE` | **−25** | Valid signature, reused counter → active attacker. |
| `STALE_TIMESTAMP` | **−20** | Same attack shape, but clock drift is a real benign cause. |
| `MISSING_FIELDS` | **−15** | Broken firmware, nothing forged. |
| `rate_anomaly` | **−10** | Circumstantial timing evidence only. |
| `DEVICE_QUARANTINED` | **0** | Not in the table — an already-quarantined device is not punished further. |
| *anything unrecognised* | **0** | Unknown codes are a no-op, never a guessed penalty. |

### 6.2 `get_status(score)`

| Score | Status |
| :--- | :--- |
| `>= 50` | `TRUSTED` |
| `20 – 49` | `SUSPICIOUS` |
| `< 20` | `QUARANTINED` |

Returned **uppercase**; `mqtt_listener` lowercases before storing (the database
and dashboard use lowercase). The 30-point gap between the thresholds is exactly
one `INVALID_HMAC`, so no single failure can take a device from `TRUSTED`
straight to `QUARANTINED`.

### 6.3 `check_rate_anomaly(device_id, now_timestamp, last_seen_timestamp=None)`

Returns `"rate_anomaly"` or `None`, and records `now_timestamp` as the device's
last-seen time either way. Omit `last_seen_timestamp` to use the module's
internal `_last_seen` dict; pass it explicitly to test without touching state.

```
interval = now_timestamp - previous
anomaly if interval < MIN_INTERVAL (5)  or  interval > MAX_INTERVAL (45)
```

The first heartbeat from a device is never an anomaly. **See §9.1 — these
bounds are wrong for the firmware's actual publish rates.**

---

## 7. Quarantine enforcement

`gateway/core/quarantine_manager.py`. Enforcement is two-layered because
either layer alone has a hole.

### Layer 1 — broker ACL

`gateway/broker/acl.conf` is a **generated file**. Each device gets a stanza:

```
# --- device-a-temp ---
user device-a-temp
topic write devices/device-a-temp/telemetry
topic read devices/device-a-temp/commands
```

Quarantine comments the write line out with a marker prefix:

```
#QUARANTINED# topic write devices/device-a-temp/telemetry
```

**Comment out, not delete** — release strips the marker and restores the line
byte-for-byte, with no template to rebuild from and nothing silently dropped.
The marker also makes the file self-documenting.

Read access to the device's own `commands` topic is **left intact**, so the
gateway can still address a quarantined device. Cutting it off from
instructions would make it unrecoverable without physical access.

The gateway's stanza:

```
user gateway_admin
topic read devices/+/telemetry
topic write devices/+/commands
```

**Reload:** `killall -HUP mosquitto`. Verified on Mosquitto 2.1.2 — the ACL is
re-checked on **every publish**, so revocation binds on the very next message
even over a TCP session the broker already accepted. No restart needed. An ACL
denial at QoS 0 is **silent**: the publisher gets `rc=0` and no error, and the
message is simply dropped. The absence of the message on the gateway side is
the only observable.

**All ACL writes are atomic**: temp file in the same directory → `flush` →
`fsync` → `os.replace()`. A crash mid-write leaves either the complete old file
or the complete new one, never a truncated one (which would break the broker).

### Layer 2 — application

`verify_message()` check 3 rejects everything from a device whose SQLite status
is `quarantined`. This is the backstop: it holds if the ACL write fails, if the
broker restarts from a stale config, or if a broker version stops honouring
SIGHUP. The gateway never relies on the broker alone to know a device is
untrusted.

### 7.1 Functions

| Function | Effect |
| :--- | :--- |
| `quarantine_device(device_id, acl_path=ACL_PATH)` | Comments out the ACL write line → SIGHUP → sets score `0` / status `quarantined` → logs `QUARANTINED`. ACL first: never records a quarantine the broker isn't enforcing. |
| `release_device(device_id, acl_path=ACL_PATH)` | Uncomments the line → SIGHUP → sets score **50** / status `trusted` → logs `RELEASED`. |
| `apply_quarantine_rules(acl_path=ACL_PATH)` | Regenerates the whole ACL from the `devices` table. Bootstrap/resync path; runs at gateway startup. |

**Why release resets to 50, not 100:** 50 is exactly the `TRUSTED` threshold, so
the device is served again but sits on the boundary — one further
`INVALID_HMAC` drops it to `SUSPICIOUS`, two put it back in quarantine. It
re-earns the remaining 50 points five at a time. A released device does not get
a free pass back to full trust.

---

## 8. Message processing pipeline

`gateway/core/mqtt_listener.py`, `on_message` → `process_heartbeat`:

1. Parse topic `devices/<device_id>/telemetry` → `device_id`.
2. Parse JSON. Unparseable → log `auth_failure`, score as `MISSING_FIELDS`.
3. `auth_verifier.verify_message(device_id, payload)` → `(is_valid, reason)`.
4. Look up the device. Not in the registry → log and drop; no row is created.
5. `trust_scorer.check_rate_anomaly(device_id, payload["timestamp"])` — the
   device's own claimed timestamp drives the interval, falling back to the
   gateway clock if absent. If anomalous, apply `update_score(..., "rate_anomaly")`.
6. `update_score(..., reason)` for the cryptographic verdict.
7. Persist via `db_models.update_device_trust(device_id, score)`.
8. `get_status(score).lower()`; compare with the previous status.
9. If changed → persist status, log a `status_change` event, and if the new
   status is `quarantined`, call `quarantine_manager.quarantine_device()`.
10. On a valid message only: `update_device_metrics()` advances `last_seq` /
    `last_timestamp`, and a `telemetry` event is logged.
11. Print one line: `[device-a-temp] score= 70 status=trusted     INVALID_HMAC`

A rate anomaly and a crypto failure on the same message stack (e.g.
`rate_anomaly,INVALID_HMAC` → −40).

---

## 9. Known issues

Tracked here so they are not lost. **Status is stated per item.** Items still
open are scheduled for Week 4 or later; 9.7 must be closed before this
repository is ever made public.

### 9.1 Rate-anomaly bounds contradicted the publish rates — **RESOLVED**

*Was:* `MIN_INTERVAL` was 5 s while `device-a-temp` published every 3 s and
`device-b-motion` every 4 s, so both tripped `rate_anomaly` on **every**
heartbeat. Net −5 per clean beat; a healthy `device-a-temp` reached
`QUARANTINED` after 17 beats (~51 s). The threshold sat above the nominal
cadence instead of bracketing it.

*Fixed by:*

1. **Standardising the cadence.** `TELEMETRY_INTERVAL_SEC = 5` in
   `firmware/common/include/device_config.h` is now the single source of truth;
   all three simulators use it (`sleep(TELEMETRY_INTERVAL_SEC)`, and
   `misbehave_mode ? 1 : TELEMETRY_INTERVAL_SEC` for the actuator). No device in
   this design has a legitimate reason to run at a different normal cadence, and
   one nominal value is what makes a single anomaly threshold defensible — with
   a 3/4/5 s mix there is no number both loose enough for the slowest device and
   tight enough for the fastest.
2. **Re-deriving the bounds to bracket it.** `MIN_INTERVAL = 3`,
   `NOMINAL_INTERVAL = 5`, `MAX_INTERVAL = 45`. A healthy device's interval must
   be cut nearly in half before flooding is declared, while the actuator's 1 s
   `MISBEHAVE_ON` flood is still caught immediately.

The two numbers are a pair: if the firmware cadence changes, both must be
re-derived. `tests/test_trust_scorer.py::test_nominal_firmware_cadence_is_not_an_anomaly`
asserts `MIN_INTERVAL < NOMINAL_INTERVAL < MAX_INTERVAL` and that the nominal
interval plus jitter is never an anomaly, so this defect cannot silently return.

### 9.2 Telemetry range checking was removed *(regression)* — **OPEN**

The pre-Week-3 `trust_scorer.py` had a `DATA_LIMITS` table (temp −10..50,
motion/actuator 0..1) that penalised out-of-bounds readings by 10 points. The
Week 3 rewrite followed a specification that did not mention it, so **it no
longer exists**. `device-c-actuator`'s `MISBEHAVE_ON` mode sends `data: 999`,
which is now scored purely on its invalid HMAC — the compromise demo still
works, but a device sending physically impossible readings with a *valid*
signature is no longer penalised at all.

### 9.3 `seq` resets to 1 on device restart — **RESOLVED**

*Was:* all three simulators initialise `int seq = 1` at boot while `last_seq`
persists in SQLite, so every restart produced a run of `REPLAY_SEQUENCE`
rejections (−25 each). A device restarted at `last_seq = 20` quarantined long
before its counter climbed back past the watermark.

*Rejected fix:* "if `seq` is lower than `last_seq`, assume a restart and accept."
That is precisely the attack a replay check exists to stop — capture a valid
message with `seq=5` while `last_seq=200`, resend it, and the gateway resets its
own watermark and accepts. It removes the protection rather than fixing it.

*Fixed by:* **a monotonic signed timestamp as the anti-replay watermark.** Step 7
of `verify_message()` now reads:

```
if seq <= last_seq:
    if timestamp > last_timestamp:
        return True, "SESSION_RESTART"     # device rebooted
    return False, "REPLAY_SEQUENCE"        # genuine replay
```

This is safe because the timestamp is covered by the HMAC, which step 5 has
already verified. An attacker cannot forge a newer timestamp without the key, and
a replayed packet by definition carries the **original** timestamp — which is
`<= last_timestamp`, the watermark recorded when that message was first accepted.
So a replay can never take the restart path, while a genuine reboot (clock has
moved forward, counter has not) always can.

`last_timestamp` was already present in the schema and fetched by
`verify_message()` but previously unused, so this needed no new payload field, no
schema change, and no firmware change. It is the same shape as a DTLS epoch or a
LoRaWAN frame counter. Timestamps have 1-second resolution and devices publish
every 5 s, so a legitimate message never shares a timestamp with its predecessor.

`SESSION_RESTART` is scored as a success (+5, not a penalty) and logged by
`mqtt_listener` as a `session_restart` event — a burst of them from one device
indicates a crash loop, and a burst across many devices indicates a power event.

Covered by `tests/test_replay_restart.py`, which asserts that a reboot is
accepted, a replay inside the freshness window is still rejected, a forged
low-`seq` message is rejected at the HMAC check, and a quarantined device cannot
use the restart path.

**Note on an amended test:** `tests/test_auth_verifier.py::test_verify_message_replay_sequence`
previously built its "replay" by *re-signing* a stale `seq` with a **fresh**
timestamp — something no replay attacker can do without the HMAC key. That is now
the legitimate restart case. The test was corrected to model a real replay (the
original timestamp, reused), which still fails as `REPLAY_SEQUENCE`.

### 9.4 Command messages are unauthenticated — **OPEN** (Week 4+)

`devices/<id>/commands` payloads are bare strings (`ON`, `MISBEHAVE_ON`) with no
HMAC, timestamp, or sequence number. The ACL restricts *writing* to
`gateway_admin`, so this is not trivially exploitable, but the "never trust,
always verify" property claimed for telemetry does **not** hold for commands.
The gateway→device direction is unverified.

### 9.5 Event type naming is inconsistent — **OPEN** (Week 4)

Three naming conventions coexist in the `events` table:

| Emitted by | Values |
| :--- | :--- |
| `quarantine_manager.py` (Week 3) | `QUARANTINED`, `RELEASED` *(uppercase)* |
| `mqtt_listener.py` (Week 3) | `status_change`, `session_restart` |
| `gateway/api/routes_devices.py` | `quarantine`, `unquarantine`, `command` |
| `db_models.py` seeding | `system` |

`dashboard/src/components/EventLog.jsx` switches on the **lowercase** forms only,
so `QUARANTINED`, `RELEASED` and `status_change` render with default styling and
no icon. The `anomaly` type the dashboard handles is no longer emitted by
anything (it came from the removed scorer in §9.2).

### 9.6 `SUSPICIOUS` has no representation in the UI — **OPEN** (Week 4)

`get_status()` introduces a third state, stored as `suspicious`.
`DeviceCard.jsx` only tests `status === 'quarantined'`, so a suspicious device
renders as fully trusted. The middle band is invisible to the operator — which
defeats the reason it exists. Week 4 work.

### 9.7 Credentials are hard-coded in source — **OPEN, blocks any public repo**

`GATEWAY_PASS = "pw_gateway_admin"` in `mqtt_listener.py`, and the three
`DEVICE_*_MQTT_PASS` macros in `device_config.h`, alongside the HMAC keys. Both
credential types are in version control. Acceptable for a local college demo;
must be stated as a limitation in the report rather than presented as a design.

### 9.8 Stale `password_file.week2.bak` — **OPEN** (cosmetic)

`gateway/broker/password_file.week2.bak` contains a single user `esp32-a`, which
is not a `device_id` anywhere in the current codebase. It is a leftover from
Week 1 testing and is not referenced by any config.

### 9.9 Environment: FastAPI not installable on Python 3.14 — **OPEN** (blocks Week 4)

`pydantic-core` has no wheel for the Python 3.14 interpreter in `.venv`, so
FastAPI and uvicorn are **not installed**. `gateway/run.py` and everything under
`gateway/api/` cannot start until that is resolved. Nothing in §1–§8 depends on
them.

### 9.10 Device time synchronisation before telemetry — **RESOLVED (design/investigation)**

A standalone Arduino IDE sanity test measured the device clock behaviour before
MQTT, HMAC, or telemetry were involved:

- Cold-boot NTP synchronisation reached valid wall-clock time in approximately
  **19–21 seconds**.
- A soft reset reached valid wall-clock time in approximately **4–5 seconds**.
- `millis()` was confirmed monotonic and is suitable for uptime, elapsed-time,
  timeout, and retry logic. It is **not** a wall-clock source and must not be
  used for telemetry timestamps.

Both measured synchronisation times are well below the trust scorer's
`MAX_INTERVAL = 45` second rate-anomaly threshold. Consequently, waiting for a
valid clock after either a cold boot or soft reset does not conflict with the
existing missed-heartbeat boundary. This is an intentional fit between the
measured startup behaviour and the already-defined trust boundary, not a reason
to relax that boundary.

**Firmware rule going forward:** gate all telemetry publishing on a
`time_valid` flag. Set it to `true` only after `configTime()` has been called and
`getLocalTime()` succeeds. Until then, publish no telemetry: an unsynchronised
timestamp would fail the gateway's freshness check and could also undermine the
signed-timestamp restart protection described in §9.3. Drive the NTP timeout
and retries with elapsed `millis()` comparisons rather than `delay()`, so the
device remains responsive while waiting. Use an initial timeout of approximately
**30 seconds** before beginning retry attempts; that comfortably exceeds the
observed 19–21 second cold-boot result while still detecting a genuine NTP
failure promptly.

This issue is resolved at the **design and investigation level** by the
standalone clock sanity test. Full integration verification remains a Week 5/6
firmware task: wire this rule into real telemetry publishing, then confirm on
hardware that no MQTT/HMAC telemetry is emitted before `time_valid` becomes
true.
