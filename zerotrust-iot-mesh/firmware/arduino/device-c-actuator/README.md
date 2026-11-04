# Device C — Arduino IDE

Arduino IDE firmware for the physical `device-c-actuator` ESP32 (simulated
actuator publishing `0`/`1` every five seconds) and the **live quarantine demo**.

Board setup, libraries, flashing and onboarding are identical to
[Device A](../device-a-temp/README.md). Only these values differ:

| | Device C |
|---|---|
| Sketch | `device-c-actuator.ino` |
| Setup WiFi | `ZT-device-c-actuator` (password `zt-setup-1234`) |
| Serial publish line | `publish: state=0 seq=...` |

## BOOT button (GPIO0)

| Action | Effect |
|---|---|
| Short press | Toggle misbehave mode (`demo: *** MISBEHAVE MODE ARMED ***`) |
| Hold 5 s | Forget saved network, reopen setup mode (sequence number kept) |

## Attack demo

Misbehave mode publishes every **1 s** (below the gateway's 3 s minimum, so
`rate_anomaly` −10 fires every message) plus one of, chosen at the top of the
sketch with `MISBEHAVE_BAD_HMAC`:

| `MISBEHAVE_BAD_HMAC` | What it sends | Gateway verdict |
|---|---|---|
| `1` (default) | Fresh reading with a garbage HMAC | `INVALID_HMAC` −30 |
| `0` | The last valid packet, byte-for-byte | `REPLAY_SEQUENCE` −25, then `STALE_TIMESTAMP` −20 after 10 s |

From a score of 100 the device reaches quarantine (<20) in about three
messages. Once quarantined, Mosquitto silently drops its publishes. Short-press
BOOT to disarm, then click **Release** on the dashboard; forged packets never
advance the sequence counter, so clean telemetry resumes immediately.

Set `MISBEHAVE_MODE 1` to start misbehaving from the first publish without
touching the button.
