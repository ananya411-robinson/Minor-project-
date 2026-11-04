# Device B — Arduino IDE

Arduino IDE firmware for the physical `device-b-motion` ESP32 (simulated motion
detector: publishes `0` idle / `1` motion every five seconds).

Board setup, libraries, flashing and onboarding are identical to
[Device A](../device-a-temp/README.md). Only these values differ:

| | Device B |
|---|---|
| Sketch | `device-b-motion.ino` |
| Setup WiFi | `ZT-device-b-motion` (password `zt-setup-1234`) |
| Serial publish line | `publish: motion=0 seq=...` |

Hold **BOOT** for five seconds to forget the saved network and reopen setup
mode; the persistent sequence number is kept.
