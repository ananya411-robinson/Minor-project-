# Firmware

Two targets share `common/`:

| Path | Target | Built with |
| :--- | :--- | :--- |
| `device-a-temp/`, `device-b-motion/`, `device-c-actuator/` | **ESP32 hardware** | `idf.py` (ESP-IDF) |
| `sim/` | macOS / Linux host | `cmake` + `make` |

`common/` serves both. It is an ESP-IDF component (`common/CMakeLists.txt`) for
the board builds, and a plain source directory for the host build.

| File | ESP32 | Host sim |
| :--- | :--- | :--- |
| `common/include/device_config.h` | yes | yes (`MQTT_BROKER_HOST` differs via `#ifdef ESP_PLATFORM`) |
| `common/src/mqtt_client.c` | yes — BSD sockets work over lwIP | yes |
| `common/src/zt_device.c` | yes — WiFi, SNTP, NVS, mbedTLS HMAC | no |
| `common/src/hmac_auth.c` | no — mbedTLS is used instead | yes |

---

## ESP32 firmware

Target is `esp32` (WROOM-32). Each device directory is a **separate ESP-IDF
project** and is built independently:

```bash
cd device-a-temp
idf.py set-target esp32      # once per project
idf.py build
idf.py -p /dev/cu.usbserial-0001 flash monitor
```

**No WiFi credentials go in the source.** Leave `WIFI_SSID` / `WIFI_PASS` empty
in `common/include/device_config.h`. A board with no saved network asks the
dashboard for one (below). Per-device MQTT credentials and HMAC keys are already
in that file and already match `gateway/broker/{acl.conf,password_file}` —
nothing to change per board.

### Connecting a board to a network (setup mode)

A fresh board cannot reach the dashboard over any network, so it becomes one:

```
 ESP32 (no saved WiFi)                    Computer running the dashboard
 ────────────────────                    ───────────────────────────────
 starts WiFi  "ZT-<device-id>"   <────── 1. operator joins it (pw: zt-setup-1234)
 serves GET /info, POST /provision       2. Dashboard -> Connect device finds it
                                         3. operator clicks "Authorize & connect"
 saves SSID + password + broker  <────── gateway POSTs them (gateway/api/routes_provision.py)
 reboots as a normal station
 joins the network, syncs the clock, connects to the broker, publishes telemetry
                                         4. operator rejoins their WiFi; device shows Online
```

The dashboard tells the board the broker's address on that network too, so
nothing is recompiled when the network changes. Credentials live in NVS, next to
`seq`.

| Situation | What happens |
| :--- | :--- |
| No saved network | Setup mode: WiFi `ZT-<device-id>`, password `zt-setup-1234` |
| Wrong password typed in the dashboard | After ~10 failed attempts the board wipes it and reopens setup mode |
| Moving to a different network | Hold **BOOT** for 5s *while it is running* (not through a reset: that enters the ROM bootloader) |
| This computer's IP changes after setup | The board still targets the old broker address. Hold BOOT and run setup again |

Compile-time `WIFI_SSID` still works as a bench fallback for a board with nothing
saved, and is never auto-wiped.

**Limits:** the setup WiFi password is a shared constant, not a per-device PIN,
and the board must already exist in the gateway's `devices` table (the wizard
warns if it does not). The setup-mode firmware compiles but has only been
exercised against a fake board (`tests/test_provision.py`), not real hardware.

`device-c-actuator/main/main.c` has `MISBEHAVE_MODE` (compile-time) and a
BOOT/GPIO0 runtime toggle for demonstrating live quarantine.

---

## Host simulators

The original desktop simulators, kept as the reference implementation of the
wire format. They use the hand-rolled SHA-256 and MQTT packet assembly in
`common/src`, and talk to a loopback broker.

```bash
cd sim && mkdir -p build && cd build && cmake .. && make
./device-a-temp
```

A Python equivalent covering all three devices lives in
`tests/device_simulator.py`.

---

## Wire format

Guarded by `tests/test_firmware_signing.py`, which feeds the exact bytes this
firmware emits through the real `gateway/core/auth_verifier.py`:

```
sign string : data:<data_str>|timestamp:<epoch>|seq:<n>
payload     : {"data": <v>, "timestamp": <epoch>, "seq": <n>, "hmac": "<64 hex>"}
topic       : devices/<device_id>/telemetry
```

`data_str` is `%.2f` for device A (JSON float) and `%d` for devices B and C
(JSON int). Timestamps are epoch **UTC**; the gateway enforces a ±10s window.
