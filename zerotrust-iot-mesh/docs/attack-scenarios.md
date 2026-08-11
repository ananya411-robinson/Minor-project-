# Zero-Trust IoT Mesh: Attack Scenarios (Phase 1)

This document details the threat landscape and attack scenarios handled by the Phase 1 rule-based trust scoring and security engine.

## Threat Landscape & Attack Types

### 1. Replay Attacks
- **Description**: An attacker intercepts a valid, signed message sent by a device (e.g. "motion detected" or "door unlocked") and transmits it again later to trigger unauthorized events.
- **Mitigation**:
  - **Timestamp verification**: Replayed messages with old timestamps are rejected.
  - **Monotonic sequence numbers**: If the attacker replays a message with a timestamp that happens to fall within the 10-second window, the gateway detects that the sequence number is not strictly greater than the last processed sequence number and drops the message.
- **Scoring impact**: Replay attempts deduct **30 points** from the device's trust score.

### 2. Payload Tampering / Message Spoofing
- **Description**: An attacker attempts to inject false sensor data (e.g., reporting fake low temperatures or malicious control commands) by editing intercepted payloads or spoofing a device's identity.
- **Mitigation**:
  - **HMAC validation**: Since the attacker does not possess the device's unique Pre-Shared Key (PSK), they cannot calculate the correct HMAC-SHA256 signature for the modified payload. The gateway detects the invalid signature and rejects the message.
- **Scoring impact**: HMAC signature failures deduct **20 points** from the device's trust score.

### 3. Rate-Limit / Message Flooding
- **Description**: A compromised device or attacker floods the network with telemetry packets to consume gateway resources or network bandwidth.
- **Mitigation**:
  - **Rate limiting**: The gateway monitors the frequency of incoming messages. If a device exceeds the maximum allowable message rate (e.g., more than 5 messages per second), the gateway flags it.
- **Scoring impact**: Flooding incidents deduct **15 points** from the device's trust score.

### 4. Malfunctioning / Out-of-Range Data (Anomalies)
- **Description**: A device hardware fault or sensor failure causes it to report physical readings that are physically impossible or highly abnormal for its context.
- **Mitigation**:
  - **Range bounds checking**: The trust scorer verifies if values fall within logical boundaries (e.g., temperature between -20°C and 60°C).
- **Scoring impact**: Value out-of-range anomalies deduct **10 points** from the device's trust score.

---

## The Quarantine Lifecycle

When a device's trust score falls below the critical threshold of **50 points**:
1. The **Trust Scorer** triggers a quarantine event.
2. The **Quarantine Manager** updates the gateway's SQLite state to mark the device status as `"quarantined"`.
3. The **Quarantine Manager** rewrites the Mosquitto broker's ACL configuration file (`acl.conf`) to revoke all publish/subscribe permissions for that device's Client ID.
4. The gateway sends a `SIGHUP` signal to the Mosquitto broker process, forcing it to reload the ACL rules.
5. The broker immediately terminates active connections for the quarantined device and blocks any subsequent connection or message attempts.
6. The **React Dashboard** displays the device as quarantined in red and shows the security event log in real time.
7. The operator can inspect the event log, resolve the physical issue, and click **"Reset Trust Score"** or **"Unquarantine"** on the dashboard to restore the device to service.
