# Firmware Simulators (Desktop Target)

This folder contains simulated C firmware for three IoT devices:
- **Device A (Temperature Sensor)**: Publishes temperature telemetry.
- **Device B (Motion Detector)**: Publishes motion state telemetry.
- **Device C (Smart Actuator)**: Subscribes to commands (`ON`/`OFF`) and publishes state. Includes a command-triggered `MISBEHAVE_ON` mode.

All devices use standard BSD socket programming to communicate directly with the local MQTT broker, bypassing complex client library installations. They also share a clean, self-contained implementation of SHA-256 and HMAC-SHA256.

---

## Compilation

To compile the binaries on macOS or Linux, ensure you have CMake and a C compiler (GCC or Clang) installed:

```bash
# From this directory
mkdir -p build && cd build
cmake ..
make
```

This compiles and builds three binaries inside the `build/` subdirectory:
- `./device-a-temp/device-a-temp`
- `./device-b-motion/device-b-motion`
- `./device-c-actuator/device-c-actuator`

---

## Running the Simulators

Before running any device, make sure your MQTT broker is active (e.g. running Mosquitto on local port 1883).

Run each device in its own terminal window:

```bash
# Run Device A (Temperature Sensor)
./device-a-temp/device-a-temp

# Run Device B (Motion Detector)
./device-b-motion/device-b-motion

# Run Device C (Smart Actuator)
./device-c-actuator/device-c-actuator
```
