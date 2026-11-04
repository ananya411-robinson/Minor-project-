/*
  Zero-trust IoT mesh — Device C (actuator + live quarantine demo), Arduino IDE
  edition. Same transport/security stack as device-a-temp.ino; adds a
  misbehave mode that gets this device quarantined on stage.

  Arduino IDE:
    Board: ESP32 Dev Module
    Libraries: PubSubClient by Nick O'Leary, ArduinoJson by Benoit Blanchon

  First boot has no WiFi credentials, so the board creates:
    WiFi: ZT-device-c-actuator   (password: zt-setup-1234)

  The dashboard detects the board over that setup WiFi, then sends the real
  WiFi network and MQTT broker address to POST http://192.168.4.1/provision.

  BOOT button (GPIO0):
    short press  -> toggle misbehave mode (the attack demo)
    hold 5s      -> erase only the saved network and return to setup mode.
                    The persistent telemetry sequence remains.
*/

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <mbedtls/md.h>
#include <ctype.h>
#include <time.h>

// ---------------------------------------------------------------------------
// Device C identity. These must match gateway/core/auth_verifier.py, the
// gateway database, Mosquitto's password_file, and gateway/broker/acl.conf.
// ---------------------------------------------------------------------------
static const char DEVICE_ID[]       = "device-c-actuator";
static const char MQTT_USERNAME[]   = "device-c-actuator";
static const char MQTT_PASSWORD[]   = "pw_device_c_actuator";
static const char HMAC_KEY[]        = "key_device_c_secret_smart_actuator";
static const char TELEMETRY_TOPIC[] = "devices/device-c-actuator/telemetry";

// ---------------------------------------------------------------------------
// Attack demo. Short-press BOOT toggles misbehaving at runtime, so the clean
// run and the attack can happen without a reflash.
//   MISBEHAVE_MODE      1 = misbehave from the first publish after boot.
//   MISBEHAVE_BAD_HMAC  1 = sign with a garbage HMAC      -> INVALID_HMAC  (-30)
//                       0 = resend the last VALID packet  -> REPLAY_SEQUENCE (-25),
//                           then STALE_TIMESTAMP (-20) once it is >10s old.
// Either way it publishes every MISBEHAVE_INTERVAL_MS, under the gateway's
// MIN_INTERVAL (3s), so rate_anomaly (-10) fires on top.
// ---------------------------------------------------------------------------
#define MISBEHAVE_MODE     0
#define MISBEHAVE_BAD_HMAC 1
static constexpr uint32_t MISBEHAVE_INTERVAL_MS = 1000;

// Normal dashboard onboarding leaves these empty: WiFi and broker details are
// collected in the dashboard and saved in Preferences. Set all three only for
// a direct, dashboard-free bench test.
static const char WIFI_SSID_FALLBACK[] = "";
static const char WIFI_PASS_FALLBACK[] = "";
static const char MQTT_BROKER_FALLBACK[] = "";

static constexpr uint16_t MQTT_PORT = 1883;
static constexpr uint32_t TELEMETRY_INTERVAL_MS = 5000;
static constexpr uint32_t WIFI_RETRY_MS = 5000;
static constexpr uint32_t MQTT_RETRY_MS = 3000;
static constexpr uint32_t NTP_RETRY_MS = 30000;
static constexpr time_t EPOCH_SANE = 1700000000;
static constexpr uint8_t BOOT_BUTTON_PIN = 0;

static const char SETUP_AP_PASSWORD[] = "zt-setup-1234";
static const char SETUP_AP_SSID[] = "ZT-device-c-actuator";

Preferences prefs;
WebServer setupServer(80);
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

String savedSsid;
String savedPass;
String savedBroker;
uint32_t nextSeq = 1;
int actuatorState = 0;
bool misbehaving = MISBEHAVE_MODE;
bool bootLongHandled = false;
char lastValidPayload[256] = "";  // replay-demo ammunition

bool setupMode = false;
bool wifiUp = false;
bool timeValid = false;
bool restartPending = false;
uint32_t restartAt = 0;
uint32_t bootPressedAt = 0;
uint32_t lastWifiAttemptAt = 0;
uint32_t lastMqttAttemptAt = 0;
uint32_t lastNtpKickAt = 0;
uint32_t lastPublishAt = 0;

static bool elapsed(uint32_t since, uint32_t interval)
{
  return (uint32_t)(millis() - since) >= interval;
}

static void scheduleRestart(uint32_t afterMs)
{
  restartPending = true;
  restartAt = millis() + afterMs;
}

static void pollScheduledRestart()
{
  if (restartPending && (int32_t)(millis() - restartAt) >= 0) {
    Serial.println("restart: restarting");
    Serial.flush();
    ESP.restart();
  }
}

static void eraseSavedNetwork(const char *why)
{
  Serial.printf("creds: erasing saved network (%s); sequence stays at %lu\n",
                why, (unsigned long)nextSeq);
  prefs.remove("ssid");
  prefs.remove("pass");
  prefs.remove("broker");
  prefs.remove("wifi_ok");
  WiFi.disconnect(true, true);
  scheduleRestart(250);
}

// Short press (released after >50ms debounce, <5s) toggles misbehave mode.
// Holding 5s erases the saved network instead; the release after a long hold
// does NOT also toggle misbehave.
static void pollBootButton()
{
  if (digitalRead(BOOT_BUTTON_PIN) == LOW) {
    if (bootPressedAt == 0) {
      bootPressedAt = millis();
      bootLongHandled = false;
      Serial.println("boot: release now to toggle misbehave, hold 5s to reopen setup mode");
    } else if (!bootLongHandled && elapsed(bootPressedAt, 5000)) {
      bootLongHandled = true;
      eraseSavedNetwork("BOOT button held 5s");
    }
    return;
  }

  if (bootPressedAt != 0 && !bootLongHandled && elapsed(bootPressedAt, 50)) {
    misbehaving = !misbehaving;
    Serial.printf("demo: *** MISBEHAVE MODE %s ***\n", misbehaving ? "ARMED" : "disarmed");
  }
  bootPressedAt = 0;
}

static bool validBroker(const char *broker)
{
  const size_t n = strlen(broker);
  if (n == 0 || n > 63) return false;
  for (size_t i = 0; i < n; ++i) {
    const unsigned char c = static_cast<unsigned char>(broker[i]);
    if (!(isalnum(c) || c == '.' || c == '-')) return false;
  }
  return true;
}

static bool validProvision(const char *ssid, const char *pass, const char *broker)
{
  const size_t ssidLen = strlen(ssid);
  const size_t passLen = strlen(pass);
  return ssidLen >= 1 && ssidLen <= 32 &&
         (passLen == 0 || (passLen >= 8 && passLen <= 63)) &&
         validBroker(broker);
}

static bool hmacSha256Hex(const char *key, const char *message, char out[65]);

static void handleInfo()
{
  const String challenge = setupServer.hasArg("challenge") ? setupServer.arg("challenge") : "";
  char proof[65] = "";
  if (challenge.length() >= 16 && challenge.length() <= 64) {
    char signedIdentity[128];
    snprintf(signedIdentity, sizeof(signedIdentity), "onboard:%s|challenge:%s",
             DEVICE_ID, challenge.c_str());
    hmacSha256Hex(HMAC_KEY, signedIdentity, proof);
  }
  const String body = String("{\"device_id\":\"") + DEVICE_ID +
                      "\",\"mac\":\"" + WiFi.softAPmacAddress() +
                      "\",\"mode\":\"setup\",\"proof\":\"" + proof + "\"}";
  setupServer.send(200, "application/json", body);
}

static void handleProvision()
{
  const String body = setupServer.arg("plain");
  if (body.isEmpty() || body.length() > 300) {
    setupServer.send(400, "text/plain", "bad body length");
    return;
  }

  DynamicJsonDocument doc(256);
  const DeserializationError parseError = deserializeJson(doc, body);
  if (parseError || !doc["ssid"].is<const char *>() ||
      !doc["password"].is<const char *>() || !doc["broker"].is<const char *>()) {
    Serial.println("prov: rejected malformed /provision request");
    setupServer.send(400, "text/plain", "need ssid, password, broker");
    return;
  }

  const char *ssid = doc["ssid"];
  const char *pass = doc["password"];
  const char *broker = doc["broker"];
  if (!validProvision(ssid, pass, broker)) {
    Serial.println("prov: rejected invalid WiFi or broker values");
    setupServer.send(400, "text/plain", "invalid ssid, password, or broker");
    return;
  }

  // Password is deliberately never printed or returned.
  prefs.putString("ssid", ssid);
  prefs.putString("pass", pass);
  prefs.putString("broker", broker);
  prefs.putBool("wifi_ok", false);
  Serial.printf("prov: authorized by dashboard -> network '%s', broker %s\n", ssid, broker);
  setupServer.send(200, "application/json", "{\"ok\":true}");
  scheduleRestart(1500);  // allow the HTTP response to leave before rebooting
}

static void startSetupMode()
{
  setupMode = true;
  WiFi.mode(WIFI_AP);
  if (!WiFi.softAP(SETUP_AP_SSID, SETUP_AP_PASSWORD, 1, false, 2)) {
    Serial.println("setup: failed to start WiFi AP");
  }

  setupServer.on("/info", HTTP_GET, handleInfo);
  setupServer.on("/provision", HTTP_POST, handleProvision);
  setupServer.begin();

  Serial.println("================ SETUP MODE (no WiFi credentials saved) ================");
  Serial.printf("setup: WiFi '%s', password '%s', IP %s\n",
                SETUP_AP_SSID, SETUP_AP_PASSWORD, WiFi.softAPIP().toString().c_str());
  Serial.println("setup: dashboard -> Connect device -> join this setup WiFi");
  Serial.println("setup: hold BOOT for 5s at any time to forget saved network");
  Serial.println("=========================================================================");
}

static void startStation()
{
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);  // reconnect is logged and controlled below
  WiFi.begin(savedSsid.c_str(), savedPass.c_str());
  lastWifiAttemptAt = millis();
  Serial.printf("wifi: connecting to SSID '%s'\n", savedSsid.c_str());
}

static void startTimeSync()
{
  timeValid = false;
  setenv("TZ", "UTC0", 1);
  tzset();
  configTime(0, 0, "pool.ntp.org");
  lastNtpKickAt = millis();
  Serial.println("sntp: started against pool.ntp.org (non-blocking)");
}

static void pollWiFi()
{
  if (WiFi.status() == WL_CONNECTED) {
    if (!wifiUp) {
      wifiUp = true;
      Serial.printf("wifi: CONNECTED, IP=%s\n", WiFi.localIP().toString().c_str());
      startTimeSync();
    }
    return;
  }

  if (wifiUp) {
    wifiUp = false;
    timeValid = false;
    mqtt.disconnect();
    Serial.printf("wifi: DISCONNECTED (status=%d)\n", WiFi.status());
  }

  if (elapsed(lastWifiAttemptAt, WIFI_RETRY_MS)) {
    lastWifiAttemptAt = millis();
    Serial.printf("wifi: retrying SSID '%s'\n", savedSsid.c_str());
    WiFi.disconnect(false, false);
    WiFi.begin(savedSsid.c_str(), savedPass.c_str());
  }
}

static void pollTime()
{
  if (!wifiUp || timeValid) return;

  struct tm timeInfo;
  if (getLocalTime(&timeInfo, 0)) {  // zero timeout: never block the loop
    const time_t now = time(nullptr);
    if (now > EPOCH_SANE) {
      timeValid = true;
      Serial.printf("sntp: TIME VALID after %lus uptime (epoch=%lu); publishing enabled\n",
                    millis() / 1000, (unsigned long)now);
      return;
    }
  }

  if (elapsed(lastNtpKickAt, NTP_RETRY_MS)) {
    lastNtpKickAt = millis();
    Serial.printf("sntp: still unsynced at %lus; re-requesting\n", millis() / 1000);
    configTime(0, 0, "pool.ntp.org");
  }
}

static bool ensureMqtt()
{
  if (mqtt.connected()) return true;
  if (savedBroker.isEmpty()) {
    Serial.println("mqtt: no broker address saved; use dashboard provisioning");
    return false;
  }
  if (!elapsed(lastMqttAttemptAt, MQTT_RETRY_MS)) return false;

  lastMqttAttemptAt = millis();
  mqtt.setServer(savedBroker.c_str(), MQTT_PORT);
  mqtt.setSocketTimeout(3);
  Serial.printf("mqtt: connecting to %s:%u as '%s'\n",
                savedBroker.c_str(), MQTT_PORT, MQTT_USERNAME);
  if (!mqtt.connect(DEVICE_ID, MQTT_USERNAME, MQTT_PASSWORD)) {
    Serial.printf("mqtt: CONNECT failed (state=%d)\n", mqtt.state());
    return false;
  }
  Serial.println("mqtt: CONNECTED");
  return true;
}

static bool hmacSha256Hex(const char *key, const char *message, char out[65])
{
  const mbedtls_md_info_t *info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  if (info == nullptr) return false;

  uint8_t digest[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  int rc = mbedtls_md_setup(&ctx, info, 1);
  rc |= mbedtls_md_hmac_starts(&ctx, reinterpret_cast<const uint8_t *>(key), strlen(key));
  rc |= mbedtls_md_hmac_update(&ctx, reinterpret_cast<const uint8_t *>(message), strlen(message));
  rc |= mbedtls_md_hmac_finish(&ctx, digest);
  mbedtls_md_free(&ctx);
  if (rc != 0) return false;

  for (size_t i = 0; i < sizeof(digest); ++i) {
    snprintf(out + i * 2, 3, "%02x", digest[i]);
  }
  out[64] = '\0';
  return true;
}

static bool publishRaw(const char *payload)
{
  if (!mqtt.publish(TELEMETRY_TOPIC, payload)) {
    Serial.println("publish: FAILED; will reconnect and retry next interval");
    mqtt.disconnect();
    return false;
  }
  Serial.printf("publish: OK %s <- %s\n", TELEMETRY_TOPIC, payload);
  return true;
}

static void publishState()
{
  // Replay demo: resend a captured valid packet byte-for-byte. Same seq and
  // same signed timestamp, so the gateway's restart allowance can't accept it.
  if (misbehaving && !MISBEHAVE_BAD_HMAC) {
    if (lastValidPayload[0] == '\0') {
      Serial.println("demo: no valid packet captured yet; nothing to replay");
      return;
    }
    Serial.println("demo: REPLAYING last valid packet");
    publishRaw(lastValidPayload);
    return;
  }

  // Simulated actuator, same model as firmware/device-c-actuator/main/main.c.
  if (random(100) < 15) actuatorState = !actuatorState;

  char data[8];
  // Critical: a JSON INT ("1", never "1.0"). The gateway signs ints with
  // str(data); a float would be reformatted as "1.00" and fail every HMAC.
  snprintf(data, sizeof(data), "%d", actuatorState);
  const uint32_t timestamp = static_cast<uint32_t>(time(nullptr));

  // Exact gateway/core/auth_verifier.py format — do not reorder or add spaces.
  char signString[128];
  snprintf(signString, sizeof(signString), "data:%s|timestamp:%lu|seq:%lu",
           data, (unsigned long)timestamp, (unsigned long)nextSeq);

  char hmac[65];
  if (misbehaving) {
    Serial.println("demo: publishing a deliberately INVALID HMAC");
    strcpy(hmac, "deadbeefdeadbeefdeadbeefdeadbeef"
                 "deadbeefdeadbeefdeadbeefdeadbeef");
  } else if (!hmacSha256Hex(HMAC_KEY, signString, hmac)) {
    Serial.println("hmac: FAILED; telemetry not published");
    return;
  }

  char payload[256];
  snprintf(payload, sizeof(payload),
           "{\"data\": %s, \"timestamp\": %lu, \"seq\": %lu, \"hmac\": \"%s\"}",
           data, (unsigned long)timestamp, (unsigned long)nextSeq, hmac);

  Serial.printf("publish: state=%s seq=%lu\n", data, (unsigned long)nextSeq);
  Serial.printf("sign: %s\n", signString);
  if (!publishRaw(payload)) return;

  // A forged packet never advances or persists the real counter, so the
  // device publishes cleanly again the moment misbehave is disarmed.
  if (misbehaving) return;

  strcpy(lastValidPayload, payload);
  const uint32_t startedAt = micros();
  ++nextSeq;
  if (prefs.putULong("seq", nextSeq) != sizeof(nextSeq)) {
    Serial.println("nvs: FAILED to persist sequence; gateway restart allowance will recover");
  } else {
    Serial.printf("nvs: seq=%lu persisted in %luus\n",
                  (unsigned long)nextSeq, (unsigned long)(micros() - startedAt));
  }
}

void setup()
{
  Serial.begin(115200);
  pinMode(BOOT_BUTTON_PIN, INPUT_PULLUP);
  prefs.begin("zt", false);

  nextSeq = prefs.getULong("seq", 1);
  savedSsid = prefs.getString("ssid", WIFI_SSID_FALLBACK);
  savedPass = prefs.getString("pass", WIFI_PASS_FALLBACK);
  savedBroker = prefs.getString("broker", MQTT_BROKER_FALLBACK);
  randomSeed(static_cast<uint32_t>(ESP.getEfuseMac()));

  Serial.printf("==== zero-trust mesh device: %s ====\n", DEVICE_ID);
  Serial.printf("nvs: resuming seq=%lu\n", (unsigned long)nextSeq);
  Serial.printf("demo: misbehave=%d (%s); short-press BOOT to toggle\n",
                misbehaving, MISBEHAVE_BAD_HMAC ? "bad HMAC" : "replay");

  if (savedSsid.isEmpty()) {
    startSetupMode();
  } else {
    Serial.printf("creds: using saved network '%s' (broker %s)\n",
                  savedSsid.c_str(), savedBroker.isEmpty() ? "<missing>" : savedBroker.c_str());
    startStation();
  }
}

void loop()
{
  pollBootButton();
  pollScheduledRestart();

  if (setupMode) {
    setupServer.handleClient();
    return;
  }

  pollWiFi();
  pollTime();
  if (!wifiUp || !timeValid) return;  // hard wall-clock gate: never publish early

  if (!ensureMqtt()) return;
  mqtt.loop();
  const uint32_t interval = misbehaving ? MISBEHAVE_INTERVAL_MS : TELEMETRY_INTERVAL_MS;
  if (lastPublishAt == 0 || elapsed(lastPublishAt, interval)) {
    lastPublishAt = millis();
    publishState();
  }
}
