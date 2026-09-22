# Device A — Arduino IDE

This is the Arduino IDE firmware for the physical `device-a-temp` ESP32.
It is a standalone sketch; do not open the neighbouring ESP-IDF CMake project
in Arduino IDE.

## One-time Arduino setup

1. In **Arduino IDE → Settings**, add this to **Additional Boards Manager URLs**:

   ```text
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```

2. In **Tools → Board → Boards Manager**, install **esp32 by Espressif Systems**.
3. In **Sketch → Include Library → Manage Libraries**, install:
   - **PubSubClient** by Nick O'Leary
   - **ArduinoJson** by Benoit Blanchon
4. Select **Tools → Board → esp32 → ESP32 Dev Module**, **Tools → Flash Size →
   2 MB (16 Mb)**, **Tools → Partition Scheme → Minimal (1.3MB APP/700KB
   SPIFFS)**, and the board's serial port. Use
   **Tools → Erase All Flash Before Sketch Upload → Disabled** so the persistent
   telemetry sequence is retained during ordinary code updates.

   The sketch fits the built-in Minimal layout and does not need a custom
   partition file. If Arduino still reports the
   old 1,695,353-byte sketch, close the copied sketch and open this project's
   `firmware/arduino/device-a-temp/device-a-temp.ino` directly.

## Flash and onboard Device A

1. Open `device-a-temp.ino` in Arduino IDE, then click **Upload**.
   If upload waits for a connection, hold **BOOT**, click Upload, then release
   BOOT when `Connecting...` appears.
2. Open **Tools → Serial Monitor** at **115200 baud**.
3. A fresh board prints `setup: WiFi 'ZT-device-a-temp' ready`.
4. Open the dashboard in any modern browser and click **Start device setup**.
5. Enter the router SSID/password, continue, then use the computer's WiFi menu
   to join `ZT-device-a-temp` (password `zt-setup-1234`). The dashboard detects
   the board and verifies its HMAC identity automatically. Click **Authorize**.
6. Rejoin the normal WiFi. Device A restarts, waits for SNTP, connects to MQTT,
   and publishes signed temperature telemetry every five seconds.

To reopen onboarding later, hold the physical **BOOT** button for five seconds
while the firmware is running. This removes only the stored WiFi/broker details;
the persistent telemetry sequence number is kept.

## Expected Serial Monitor sequence

```text
setup: WiFi 'ZT-device-a-temp' ready; use dashboard Connect device
prov: authorized by dashboard -> network '...'
wifi: CONNECTED, IP=...
sntp: TIME VALID ... publishing enabled
mqtt: CONNECTED
publish: OK devices/device-a-temp/telemetry <- ...
nvs: seq=... persisted in ...us
```
