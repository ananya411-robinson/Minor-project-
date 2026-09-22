// Shared ESP32 runtime for all three zero-trust mesh devices.
//
// Everything that must be identical across the boards lives here: WiFi bring-up,
// the SNTP time gate, the NVS-backed sequence counter, and above all the HMAC
// sign-string construction, which has to stay byte-identical to
// gateway/core/auth_verifier.py. The per-device main.c files only decide what
// their fake sensor reads.
//
// This is ESP32-only. The host simulators in ../sim use hmac_auth.c instead.
#ifndef ZT_DEVICE_H
#define ZT_DEVICE_H

#include <stdbool.h>
#include <stdint.h>

// Bring up NVS, WiFi, SNTP and the MQTT settings for one device. Returns as
// soon as the asynchronous parts are started -- it never blocks waiting for
// an IP or for the clock. Call once from app_main().
//
// If no network is saved (and device_config.h WIFI_SSID is empty) the board
// enters SETUP MODE instead: a WPA2 SoftAP "ZT-<device_id>" plus an HTTP server
// that the dashboard's gateway uses to hand over the real network's SSID,
// password and broker address. zt_ready() stays false the whole time, so the
// device loops simply idle until the board reboots into normal operation.
void zt_begin(const char *device_id, const char *hmac_key, const char *mqtt_pass);

// True only when it is safe to publish: WiFi up, SNTP landed, MQTT connected.
// Reconnects MQTT (rate-limited) as a side effect. Poll this from the device
// task; it never blocks.
bool zt_ready(void);

// Sign and publish one telemetry message to devices/<device_id>/telemetry.
//
// data_str must already be formatted exactly as the gateway will re-format the
// value after json.loads: "%.2f" for floats (device A), "%d" for ints
// (devices B and C). See auth_verifier.py steps 3-4.
//
// bad_hmac / seq_override are device C's misbehave hooks. Pass
// (data, false, -1) for a normal publish; only a normal publish advances and
// persists the sequence counter.
void zt_publish(const char *data_str, bool bad_hmac, int32_t seq_override);

// Current sequence counter (next value to be sent).
uint32_t zt_seq(void);

#endif // ZT_DEVICE_H
