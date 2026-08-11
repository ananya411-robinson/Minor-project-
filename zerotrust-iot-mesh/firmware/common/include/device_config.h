#ifndef DEVICE_CONFIG_H
#define DEVICE_CONFIG_H

#define MQTT_BROKER_HOST "127.0.0.1"
#define MQTT_BROKER_PORT 1883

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
