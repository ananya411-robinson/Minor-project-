# Zero-Trust IoT Mesh: Protocol Specification (Phase 1)

This document specifies the messaging protocol, serialization format, and cryptographic integrity verification used in Phase 1 of the Zero-Trust IoT Mesh.

## MQTT Topic Structure

All device communications go through the central MQTT broker. The topics are strictly structured to enable fine-grained access control:

1. **Telemetry Topic**
   - Topic: `devices/<device_id>/telemetry`
   - Direction: Device -> Broker -> Gateway
   - Description: Periodic sensor data and status reports from devices.

2. **Commands Topic**
   - Topic: `devices/<device_id>/commands`
   - Direction: Gateway -> Broker -> Device
   - Description: Commands sent from the gateway to devices (e.g. toggling states, triggering test modes, or administrative instructions).

---

## Message Payload Schema

Telemetry payloads are serialized as JSON strings. To guarantee integrity and authenticity, every message must include replay prevention metrics and a SHA-256 HMAC signature.

### JSON Fields

| Field | Type | Description |
| :--- | :--- | :--- |
| `data` | number / string | The actual sensor reading or status representation (e.g., temperature float, motion boolean). |
| `timestamp` | integer | Current Unix timestamp (seconds since epoch) recorded at message creation. |
| `seq` | integer | A monotonically increasing sequence number, starting at 1. |
| `hmac` | string | Hex-encoded HMAC-SHA256 signature validating the authenticity of the message. |

### Payload Example
```json
{
  "data": 24.8,
  "timestamp": 1786524230,
  "seq": 142,
  "hmac": "fa4b6f8490a6e0c65de45e321e14930129037fe1bc38a9da01bd346fa01c3852"
}
```

---

## Cryptographic Authentication & Verification

### 1. Signature Formula
The HMAC signature is calculated over a deterministic, serialized string representing the telemetry payload fields. The order and format of this string must match exactly on both the device and the gateway:

$$\text{SignString} = \text{"data:"} + \text{data\_str} + \text{"|timestamp:"} + \text{timestamp\_str} + \text{"|seq:"} + \text{seq\_str}$$

- **`data_str`**: Float formatted with `%f` (clipped to 2 decimal places, e.g. `24.80`), integer/boolean formatted with `%d`, or raw string.
- **`timestamp_str`**: Decimal string of the epoch timestamp.
- **`seq_str`**: Decimal string of the sequence number.

Example string to sign:
`data:24.80|timestamp:1786524230|seq:142`

The HMAC is calculated using SHA-256 with the device's unique Pre-Shared Key (PSK):

$$\text{HMAC} = \text{HMAC-SHA256}(\text{Key}_{\text{device}}, \text{SignString})$$

The final result is encoded as a lowercase, 64-character hexadecimal string and included in the `"hmac"` payload field.

### 2. Replay Prevention Checks
When the gateway receives a message, it performs two levels of verification before accepting it:
1. **Timestamp Freshness**: The message `timestamp` must be within a **10-second** sliding window relative to the gateway's current wall-clock time:
   $$|t_{\text{gateway}} - t_{\text{message}}| \le 10$$
   *If the message is stale, it is rejected to prevent replay of intercepted messages.*
2. **Monotonic Sequence Check**: The message sequence number `seq` must be strictly greater than the last recorded sequence number for that device stored in the SQLite database:
   $$\text{seq}_{\text{message}} > \text{seq}_{\text{last}}$$
   *If the sequence number is equal to or lower than the database record, it is flagged as a replay attack.*
