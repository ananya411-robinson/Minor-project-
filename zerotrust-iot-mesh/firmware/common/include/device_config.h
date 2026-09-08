#ifndef DEVICE_CONFIG_H
#define DEVICE_CONFIG_H

#define MQTT_BROKER_HOST "127.0.0.1"
#define MQTT_BROKER_PORT 1883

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
