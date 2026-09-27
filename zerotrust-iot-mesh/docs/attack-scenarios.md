# Zero-Trust IoT Mesh: Threat Model & Attack Scenarios

This document outlines the threat model, attack mitigations, scoring penalties, and quarantine enforcement lifecycle implemented in the Zero-Trust IoT Mesh gateway.

---

## 1. Threat Landscape & Mitigations

### 1.1 Replay Attacks
* **Threat**: An attacker captures a valid, signed telemetry packet on the local network and retransmits it later (e.g., repeating an old "door open" or temperature reading).
* **Defense**:
  * **Freshness window**: The gateway rejects any packet where `|gateway_time - timestamp| > 10` seconds (`STALE_TIMESTAMP`).
  * **Monotonic sequence counters & signed timestamps**: The gateway tracks `last_seq` and `last_timestamp`. A replayed packet carries its original timestamp (`timestamp <= last_timestamp`) and a sequence number `seq <= last_seq`, triggering immediate rejection (`REPLAY_SEQUENCE`).
  * **Reboot allowance**: If a power-cycled device resets its sequence counter to 1, the message is accepted only if its HMAC-signed timestamp is strictly newer than `last_timestamp` (`SESSION_RESTART`). An attacker cannot forge this without the HMAC key.
* **Penalty**: `REPLAY_SEQUENCE` deducts **25 points**; `STALE_TIMESTAMP` deducts **20 points**.

### 1.2 Payload Tampering & Spoofing
* **Threat**: An attacker on the local network attempts to inject false telemetry by modifying payloads in flight or impersonating legitimate nodes.
* **Defense**:
  * **HMAC-SHA256 authentication**: Every message signs `data:<data>|timestamp:<ts>|seq:<seq>` using a device-unique pre-shared key (PSK) that never traverses the broker.
  * **Constant-time verification**: Comparison uses timing-safe checks (`hmac.compare_digest`) to prevent timing attacks.
* **Penalty**: `INVALID_HMAC` deducts **30 points**. Two forged packets immediately drop a healthy device from `TRUSTED` to `SUSPICIOUS`, and four trigger an outright quarantine.

### 1.3 Unregistered Device Injection
* **Threat**: An unauthorized node joins the local Wi-Fi or connects to the broker and attempts to publish telemetry.
* **Defense**:
  * **Broker authentication**: Mosquitto rejects anonymous connections (`allow_anonymous false`).
  * **Registry verification**: The gateway drops any telemetry from device IDs missing from SQLite (`UNKNOWN_DEVICE`).
* **Penalty**: `UNKNOWN_DEVICE` deducts **30 points** and logs an authentication failure event.

### 1.4 Telemetry Flooding & Timing Anomalies
* **Threat**: A compromised device or faulty loop floods the broker with packets, starving network bandwidth or gateway compute.
* **Defense**:
  * **Cadence tracking**: All mesh devices publish on a standardized 5-second interval (`TELEMETRY_INTERVAL_SEC = 5`).
  * **Rate anomaly window**: The gateway flags intervals shorter than 3 seconds (flooding) or longer than 45 seconds (missed heartbeats / potential node tampering).
* **Penalty**: `rate_anomaly` deducts **10 points**. A single network hiccup or jitter will not cause quarantine; consistent anomalies degrade trust steadily.

---

## 2. Trust Scoring Rules

The gateway maintains a dynamic scalar score between `0` and `100` for each enrolled device:

| Event Code | Penalty / Reward | Rationale |
| :--- | :---: | :--- |
| *Clean heartbeat* | **+5** | Slow, asymmetric recovery. Re-earning trust requires sustained good behavior. |
| `INVALID_HMAC` | **-30** | Severe signal: PSK is either compromised or message was forged. |
| `UNKNOWN_DEVICE` | **-30** | Unenrolled identity has no valid reason to publish. |
| `REPLAY_SEQUENCE`| **-25** | Valid signature with stale sequence counter indicates captured traffic. |
| `STALE_TIMESTAMP`| **-20** | Expired freshness window; often clock drift or network buffering. |
| `MISSING_FIELDS` | **-15** | Malformed JSON or invalid data types; broken firmware behavior. |
| `rate_anomaly`   | **-10** | Timing out of expected bounds (interval < 3s or > 45s). |

---

## 3. Policy Thresholds & Quarantine Lifecycle

```mermaid
stateDiagram-v2
    [*] --> TRUSTED: Enrolled (Score = 100)
    TRUSTED --> SUSPICIOUS: Score drops below 50
    SUSPICIOUS --> TRUSTED: Consecutive clean beats (Score >= 50)
    SUSPICIOUS --> QUARANTINED: Score drops below 20
    QUARANTINED --> TRUSTED: Operator Release (Score reset to 50 probation)
```

### 3.1 Policy States
* **`TRUSTED` (Score 50 – 100)**: Device operates with full publish permissions.
* **`SUSPICIOUS` (Score 20 – 49)**: Device is flagged on the operator dashboard. Traffic is still ingested, but alerts notify operators of degradation before a cutoff occurs.
* **`QUARANTINED` (Score 0 – 19)**: Device publish rights are revoked at both the broker and gateway layers.

### 3.2 Dual-Layer Quarantine Enforcement
When a device score falls below 20:
1. **Broker Layer (Mosquitto ACL)**:
   - `quarantine_manager` comments out `topic write devices/<device_id>/telemetry` in `gateway/broker/acl.conf` using `#QUARANTINED#`.
   - Read access to `devices/<device_id>/commands` remains intact so the gateway can still send reconfiguration or reset commands.
   - The gateway sends a `SIGHUP` reload signal to Mosquitto. Mosquitto immediately enforces the updated ACL on the next packet.
2. **Application Layer (FastAPI / Listener Backstop)**:
   - `auth_verifier` checks the device's database status before running cryptographic computations.
   - If marked `quarantined`, the message is rejected with `DEVICE_QUARANTINED`, providing defense-in-depth even if the broker ACL is bypassed or stale.

### 3.3 Operator Release & Probation
* When an operator reviews the security event log and triggers **Release** from the dashboard or API:
  - The `#QUARANTINED#` marker is stripped from `acl.conf` and the broker reloads via `SIGHUP`.
  - The SQLite status is restored to `trusted`.
  - The trust score is set to **50 points** (probationary boundary), not 100.
  - A single additional signature failure drops the device back to `SUSPICIOUS`, requiring 10 consecutive clean heartbeats to return to a full 100 score.
