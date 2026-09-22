#ifndef DEVICE_CONFIG_H
#define DEVICE_CONFIG_H

// Broker address. The desktop simulators in ../sim talk to a loopback broker.
// On the ESP32 boards this is only a FALLBACK: the dashboard hands each board
// the broker's address for whatever network it is on during setup (see
// zt_device.c), so nothing needs recompiling when the network changes.
// mosquitto.conf has a bare `listener 1883`, so the broker is already bound on
// all interfaces.
#ifdef ESP_PLATFORM
  #define MQTT_BROKER_HOST "172.20.10.3"
#else
  #define MQTT_BROKER_HOST "127.0.0.1"
#endif
#define MQTT_BROKER_PORT 1883

// --- WiFi (ESP32 firmware only) ---------------------------------------------
// LEAVE THESE EMPTY. A board with no saved network starts its own setup WiFi
// and waits for the dashboard to hand it the real one (Connect device wizard),
// so no network credential ever needs to live in this tracked file. Fill them
// in only to bench-test without the dashboard; the board then uses them
// whenever it has no dashboard-provisioned network of its own.
// 2.4GHz only -- the ESP32 has no 5GHz radio.
#define WIFI_SSID      ""
#define WIFI_PASS      ""
#define WIFI_MAX_RETRY 5      // consecutive failures before backing off a beat

// --- Setup mode (ESP32 firmware only) ---------------------------------------
// The board's setup WiFi is "ZT-<device_id>", WPA2 with this password. It is a
// shared constant, not a per-device secret: it only keeps passers-by off the
// setup network, and the setup window closes the moment a network is saved.
// ponytail: per-device PIN (e.g. printed on the serial console) if the setup
// window ever has to be open in an untrusted room.
#define ZT_SETUP_AP_PASS "zt-setup-1234"

// Hold this GPIO low for 5s while running to forget the saved network and
// return to setup mode. GPIO0 is the BOOT button on every ESP32 devkit.
#define ZT_RESET_GPIO 0

// --- SNTP / clock (ESP32 firmware only) -------------------------------------
// Measured on the bench: a cold boot needs ~19-21s before wall-clock time is
// valid, a soft reset ~4-5s. So SNTP is started once and simply polled (never
// blocked on), and only re-kicked after NTP_RETRY_MS -- comfortably past the
// cold-boot worst case. ALL telemetry is gated on zt_ready() until the clock
// is good, because a pre-sync timestamp reads as 1970 and auth_verifier.py
// would reject it as STALE_TIMESTAMP.
#define NTP_SERVER    "pool.ntp.org"
#define NTP_RETRY_MS  30000

// Any epoch past this means SNTP has landed (2023-11-14). Cheaper and far more
// version-portable than chasing the esp_sntp sync-status enum across IDF 4/5.
#define ZT_EPOCH_SANE 1700000000

// Telemetry publish cadence, shared by ALL devices.
//
// Deliberately one constant rather than a per-device value: in this design no
// device has a legitimate reason to run at a different normal cadence, and a
// single number is what makes the gateway's rate-anomaly threshold defensible.
// trust_scorer.MIN_INTERVAL is set below this (3s vs 5s) so ordinary scheduler
// jitter and network delay never read as flooding, while a genuine sub-2s
// burst still does. If this value changes, MIN_INTERVAL must be re-checked
// against it -- the two numbers are a pair.
#define TELEMETRY_INTERVAL_SEC 5

// MQTT username/password. The broker no longer accepts anonymous clients
// (gateway/broker/mosquitto.conf: allow_anonymous false) because Mosquitto
// ACLs can only be keyed on a username -- without one there is no way to
// revoke a single quarantined device's publish rights. Each device's MQTT
// username is its client id, so only the password is defined here.
// These are dev credentials for a local broker; they are NOT the HMAC keys
// below, which the broker never sees.
#define DEVICE_A_MQTT_PASS "pw_device_a_temp"
#define DEVICE_B_MQTT_PASS "pw_device_b_motion"
#define DEVICE_C_MQTT_PASS "pw_device_c_actuator"

// Device A: Temperature Sensor
#define DEVICE_A_ID "device-a-temp"
#define DEVICE_A_TELEMETRY_TOPIC "devices/device-a-temp/telemetry"
#define DEVICE_A_KEY "key_device_a_secret_temp_sensor"

// Device B: Motion Detector
#define DEVICE_B_ID "device-b-motion"
#define DEVICE_B_TELEMETRY_TOPIC "devices/device-b-motion/telemetry"
#define DEVICE_B_KEY "key_device_b_secret_motion_detector"

// Device C: Actuator
#define DEVICE_C_ID "device-c-actuator"
#define DEVICE_C_TELEMETRY_TOPIC "devices/device-c-actuator/telemetry"
#define DEVICE_C_COMMANDS_TOPIC "devices/device-c-actuator/commands"
#define DEVICE_C_KEY "key_device_c_secret_smart_actuator"

#endif // DEVICE_CONFIG_H
