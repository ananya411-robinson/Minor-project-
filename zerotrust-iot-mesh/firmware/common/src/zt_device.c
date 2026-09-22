#include "zt_device.h"

#include <string.h>
#include <stdio.h>
#include <time.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_sntp.h"
#include "esp_http_server.h"
#include "cJSON.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "mbedtls/md.h"

#include "device_config.h"
// NOTE: this is firmware/common/include/mqtt_client.h -- the hand-rolled BSD
// socket wrapper, NOT ESP-IDF's esp-mqtt component header of the same name.
// The two never collide because no component here REQUIRES `mqtt`, so esp-mqtt's
// include directory is never on this component's search path. If you ever add
// `mqtt` to REQUIRES, rename one of them first.
#include "mqtt_client.h"

static const char *TAG = "zt";

static const char *s_id   = NULL;   // device id == MQTT username == ACL user
static const char *s_key  = NULL;   // HMAC pre-shared key (broker never sees it)
static const char *s_pass = NULL;   // MQTT password

static int        s_sock       = -1;
static bool       s_wifi_up    = false;
static bool       s_time_valid = false;
static uint32_t   s_seq        = 1;
static nvs_handle_t s_nvs      = 0;
static char       s_topic[96]  = {0};

// Network credentials. Source of truth is NVS, written by the dashboard through
// the setup-mode HTTP endpoint below; device_config.h WIFI_SSID is only a
// fallback seed for bench work. Nothing here is a device *identity* secret --
// the MQTT password and HMAC key stay compiled in per device.
static char s_ssid[33]   = {0};
static char s_wpass[65]  = {0};
static char s_broker[64] = {0};     // "" -> fall back to MQTT_BROKER_HOST
static bool s_from_nvs   = false;   // creds were provisioned (not compile-time)
static bool s_confirmed  = false;   // ...and have produced an IP at least once
static bool s_setup_mode = false;   // no creds: SoftAP + HTTP, no telemetry

// ---------------------------------------------------------------------------
// Credential storage
// ---------------------------------------------------------------------------
static bool nvs_read_str(const char *key, char *buf, size_t cap)
{
    size_t len = cap;
    return nvs_get_str(s_nvs, key, buf, &len) == ESP_OK;
}

static void creds_load(void)
{
    if (nvs_read_str("ssid", s_ssid, sizeof(s_ssid)) && s_ssid[0]) {
        nvs_read_str("pass",   s_wpass,  sizeof(s_wpass));   // "" = open network
        nvs_read_str("broker", s_broker, sizeof(s_broker));
        uint8_t ok = 0;
        nvs_get_u8(s_nvs, "wifi_ok", &ok);
        s_from_nvs  = true;
        s_confirmed = ok;
        ESP_LOGI(TAG, "creds: using dashboard-provisioned network '%s' (broker %s, %s)",
                 s_ssid, s_broker[0] ? s_broker : "<default>",
                 s_confirmed ? "confirmed working" : "not yet confirmed");
    } else if (sizeof(WIFI_SSID) > 1) {
        strlcpy(s_ssid,  WIFI_SSID, sizeof(s_ssid));
        strlcpy(s_wpass, WIFI_PASS, sizeof(s_wpass));
        s_confirmed = true;   // compile-time creds are never auto-wiped
        ESP_LOGI(TAG, "creds: using compile-time network '%s' from device_config.h", s_ssid);
    }
}

static void creds_erase_and_restart(const char *why)
{
    ESP_LOGE(TAG, "creds: ERASING saved network (%s) -> restarting into setup mode", why);
    nvs_erase_key(s_nvs, "ssid");
    nvs_erase_key(s_nvs, "pass");
    nvs_erase_key(s_nvs, "broker");
    nvs_erase_key(s_nvs, "wifi_ok");
    nvs_commit(s_nvs);   // "seq" is deliberately kept: replay protection outlives the network
    vTaskDelay(pdMS_TO_TICKS(300));
    esp_restart();
}

// Hold BOOT (GPIO0) for 5s while the firmware is running to forget the network.
// It has to be while running: holding BOOT through a reset enters the ROM
// serial bootloader instead of the app. This is its own task so a normal
// five-second telemetry sleep cannot make a five-second hold get missed.
static void boot_button_task(void *arg)
{
    int64_t held_since = 0;
    while (true) {
        if (gpio_get_level(ZT_RESET_GPIO) == 0) {
            int64_t now = esp_timer_get_time();
            if (held_since == 0) {
                held_since = now;
                ESP_LOGI(TAG, "boot: hold BOOT for 5s to reopen setup mode");
            } else if (now - held_since >= 5000000) {
                creds_erase_and_restart("BOOT button held 5s");
            }
        } else {
            held_since = 0;
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

// ---------------------------------------------------------------------------
// WiFi -- ESP-IDF station pattern (examples/wifi/getting_started/station).
// The event handler owns reconnection, so a dropped AP never hangs the device
// task: it just stops being zt_ready() until the IP comes back.
// ---------------------------------------------------------------------------
static void wifi_event_handler(void *arg, esp_event_base_t base,
                               int32_t event_id, void *event_data)
{
    static int retries = 0;

    if (base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        ESP_LOGI(TAG, "wifi: station started, connecting to SSID '%s'", s_ssid);
        esp_wifi_connect();

    } else if (base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        s_wifi_up = false;
        wifi_event_sta_disconnected_t *d = (wifi_event_sta_disconnected_t *)event_data;
        ESP_LOGE(TAG, "wifi: DISCONNECTED (reason=%d), retry %d", d->reason, ++retries);

        // Provisioned creds that have NEVER produced an IP are almost certainly
        // a typo'd password or the wrong network. Don't retry forever: wipe and
        // go back to setup mode so the dashboard can be asked again.
        if (s_from_nvs && !s_confirmed && retries >= 2 * WIFI_MAX_RETRY) {
            creds_erase_and_restart("provisioned network never connected");
        }

        if (retries % WIFI_MAX_RETRY == 0) {
            // Back off one beat so a wrong password doesn't spin the radio flat.
            ESP_LOGE(TAG, "wifi: %d consecutive failures, pausing 5s "
                          "(check the SSID/password, and that the AP is 2.4GHz)",
                     WIFI_MAX_RETRY);
            vTaskDelay(pdMS_TO_TICKS(5000));
        }
        esp_wifi_connect();

    } else if (base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *e = (ip_event_got_ip_t *)event_data;
        retries = 0;
        s_wifi_up = true;
        ESP_LOGI(TAG, "wifi: CONNECTED, IP=" IPSTR, IP2STR(&e->ip_info.ip));
        if (s_from_nvs && !s_confirmed) {
            s_confirmed = true;
            nvs_set_u8(s_nvs, "wifi_ok", 1);
            nvs_commit(s_nvs);
            ESP_LOGI(TAG, "creds: network confirmed working, saved");
        }
    }
}

static void wifi_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL, NULL));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL, NULL));

    wifi_config_t wc = { 0 };
    strlcpy((char *)wc.sta.ssid,     s_ssid,  sizeof(wc.sta.ssid));
    strlcpy((char *)wc.sta.password, s_wpass, sizeof(wc.sta.password));
    // An empty password means an open network; anything else needs WPA2 or better.
    wc.sta.threshold.authmode = s_wpass[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wc));
    ESP_ERROR_CHECK(esp_wifi_start());
}

// ---------------------------------------------------------------------------
// Setup mode. No saved network -> the board cannot reach the dashboard over
// any network yet, so it becomes one: a WPA2 SoftAP plus two HTTP endpoints.
// The gateway (which the operator's computer is running) joins that AP, sees
// this device announce itself via GET /info, and -- once the operator clicks
// Authorize in the dashboard -- POSTs the real network's SSID/password and the
// broker's address to /provision. The board saves them and reboots as a normal
// station.
// ---------------------------------------------------------------------------
static void hmac_hex(const char *key, const char *msg, char *out65);

static esp_err_t info_get_handler(httpd_req_t *req)
{
    char query[96] = {0};
    char challenge[65] = {0};
    char proof[65] = {0};
    if (httpd_req_get_url_query_len(req) > 0 &&
        httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK &&
        httpd_query_key_value(query, "challenge", challenge, sizeof(challenge)) == ESP_OK &&
        strlen(challenge) >= 16) {
        char signed_identity[128];
        snprintf(signed_identity, sizeof(signed_identity),
                 "onboard:%s|challenge:%s", s_id, challenge);
        hmac_hex(s_key, signed_identity, proof);
    }

    uint8_t mac[6];
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    char body[256];
    snprintf(body, sizeof(body),
             "{\"device_id\":\"%s\",\"mac\":\"%02x:%02x:%02x:%02x:%02x:%02x\","
             "\"mode\":\"setup\",\"proof\":\"%s\"}",
             s_id, mac[0], mac[1], mac[2], mac[3], mac[4], mac[5], proof);
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_send(req, body, HTTPD_RESP_USE_STRLEN);
}

static void restart_task(void *arg)
{
    vTaskDelay(pdMS_TO_TICKS(1500));   // let the HTTP response flush first
    esp_restart();
}

static esp_err_t provision_post_handler(httpd_req_t *req)
{
    char buf[320];
    if (req->content_len == 0 || req->content_len >= sizeof(buf)) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "bad body length");
        return ESP_FAIL;
    }
    size_t got = 0;
    while (got < req->content_len) {
        int r = httpd_req_recv(req, buf + got, req->content_len - got);
        if (r <= 0) {
            httpd_resp_send_err(req, HTTPD_408_REQ_TIMEOUT, "receive failed");
            return ESP_FAIL;
        }
        got += r;
    }
    buf[got] = '\0';

    cJSON *j = cJSON_Parse(buf);
    const cJSON *ssid   = cJSON_GetObjectItemCaseSensitive(j, "ssid");
    const cJSON *pass   = cJSON_GetObjectItemCaseSensitive(j, "password");
    const cJSON *broker = cJSON_GetObjectItemCaseSensitive(j, "broker");

    bool ok = cJSON_IsString(ssid) && cJSON_IsString(pass) && cJSON_IsString(broker)
           && strlen(ssid->valuestring) >= 1 && strlen(ssid->valuestring) <= 32
           && (strlen(pass->valuestring) == 0 ||
               (strlen(pass->valuestring) >= 8 && strlen(pass->valuestring) <= 63))
           && strlen(broker->valuestring) >= 1 && strlen(broker->valuestring) <= 63;
    if (!ok) {
        ESP_LOGE(TAG, "prov: rejected malformed /provision request");
        cJSON_Delete(j);
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "need ssid, password (8-63 or empty), broker");
        return ESP_FAIL;
    }

    ESP_LOGI(TAG, "prov: AUTHORIZED by dashboard -> network '%s', broker %s",
             ssid->valuestring, broker->valuestring);   // password deliberately not logged
    nvs_set_str(s_nvs, "ssid",   ssid->valuestring);
    nvs_set_str(s_nvs, "pass",   pass->valuestring);
    nvs_set_str(s_nvs, "broker", broker->valuestring);
    nvs_set_u8 (s_nvs, "wifi_ok", 0);   // unconfirmed until it gets an IP
    nvs_commit(s_nvs);
    cJSON_Delete(j);

    httpd_resp_set_type(req, "application/json");
    httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
    xTaskCreate(restart_task, "zt_restart", 2048, NULL, 5, NULL);
    return ESP_OK;
}

static void setup_mode_start(void)
{
    s_setup_mode = true;

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    wifi_config_t wc = { 0 };
    snprintf((char *)wc.ap.ssid, sizeof(wc.ap.ssid), "ZT-%s", s_id);
    wc.ap.ssid_len       = strlen((char *)wc.ap.ssid);
    strlcpy((char *)wc.ap.password, ZT_SETUP_AP_PASS, sizeof(wc.ap.password));
    wc.ap.channel        = 1;
    wc.ap.max_connection = 2;
    wc.ap.authmode       = WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &wc));
    ESP_ERROR_CHECK(esp_wifi_start());

    httpd_handle_t srv = NULL;
    httpd_config_t hc = HTTPD_DEFAULT_CONFIG();
    hc.lru_purge_enable = true;
    ESP_ERROR_CHECK(httpd_start(&srv, &hc));
    httpd_uri_t info = { .uri = "/info",      .method = HTTP_GET,  .handler = info_get_handler };
    httpd_uri_t prov = { .uri = "/provision", .method = HTTP_POST, .handler = provision_post_handler };
    httpd_register_uri_handler(srv, &info);
    httpd_register_uri_handler(srv, &prov);

    ESP_LOGW(TAG, "================ SETUP MODE (no WiFi credentials saved) ================");
    ESP_LOGW(TAG, " 1. On the computer running the dashboard, join WiFi '%s'", (char *)wc.ap.ssid);
    ESP_LOGW(TAG, "    password: %s", ZT_SETUP_AP_PASS);
    ESP_LOGW(TAG, " 2. Dashboard -> Connect device; identity is verified over this WiFi");
    ESP_LOGW(TAG, " (hold BOOT for 5s at any time to forget a saved network)");
    ESP_LOGW(TAG, "========================================================================");
}

// ---------------------------------------------------------------------------
// SNTP. Started once, then polled -- never waited on. Re-kicked only after
// NTP_RETRY_MS, which sits past the measured ~19-21s cold-boot sync time.
// ---------------------------------------------------------------------------
static void sntp_start(void)
{
    esp_sntp_setoperatingmode(ESP_SNTP_OPMODE_POLL);
    esp_sntp_setservername(0, NTP_SERVER);
    esp_sntp_init();
    // (0, 0) = UTC, no local offset. Deliberate: auth_verifier.py compares the
    // timestamp against int(time.time()), which is epoch UTC. Any local offset
    // here blows the +/-10s freshness window and reads as STALE_TIMESTAMP.
    setenv("TZ", "UTC0", 1);
    tzset();
    ESP_LOGI(TAG, "sntp: started against %s (polling, not blocking)", NTP_SERVER);
}

static void time_check(void)
{
    if (s_time_valid) return;
    if (!s_wifi_up)   return;

    if (time(NULL) > ZT_EPOCH_SANE) {
        s_time_valid = true;
        ESP_LOGI(TAG, "sntp: TIME VALID after %lus uptime (epoch=%lu) -- publishing enabled",
                 (unsigned long)(esp_log_timestamp() / 1000),
                 (unsigned long)time(NULL));
        return;
    }

    static uint32_t last_kick = 0;
    uint32_t now_ms = esp_log_timestamp();
    if (now_ms - last_kick >= NTP_RETRY_MS) {
        last_kick = now_ms;
        ESP_LOGE(TAG, "sntp: still unsynced at %lus, re-requesting",
                 (unsigned long)(now_ms / 1000));
        esp_sntp_restart();
    }
}

// ---------------------------------------------------------------------------
// MQTT, via the existing common/src/mqtt_client.c wrapper. Rate-limited so a
// refused CONNECT (quarantine!) doesn't hammer the broker.
// ---------------------------------------------------------------------------
static bool mqtt_ensure(void)
{
    if (s_sock >= 0) return true;

    static uint32_t last_try = 0;
    uint32_t now_ms = esp_log_timestamp();
    if (last_try != 0 && now_ms - last_try < 3000) return false;
    last_try = now_ms;

    // The dashboard tells the board where the broker is on THIS network; the
    // compiled-in address is only a fallback for bench builds.
    const char *host = s_broker[0] ? s_broker : MQTT_BROKER_HOST;
    ESP_LOGI(TAG, "mqtt: connecting to %s:%d as user '%s'", host, MQTT_BROKER_PORT, s_id);
    s_sock = mqtt_connect_broker(host, MQTT_BROKER_PORT, s_id, s_pass);
    if (s_sock < 0) {
        // CONNACK 4/5 here is also what broker-enforced quarantine looks like
        // from the device side -- the wrapper prints the specific code.
        ESP_LOGE(TAG, "mqtt: CONNECT failed (broker down, wrong password, or quarantined)");
        return false;
    }
    ESP_LOGI(TAG, "mqtt: CONNECTED (sock=%d)", s_sock);
    return true;
}

// ---------------------------------------------------------------------------
// HMAC-SHA256 -> lowercase hex, via mbedTLS (bundled with ESP-IDF).
// ---------------------------------------------------------------------------
static void hmac_hex(const char *key, const char *msg, char *out65)
{
    uint8_t mac[32];
    mbedtls_md_context_t ctx;
    mbedtls_md_init(&ctx);
    mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1 /* hmac */);
    mbedtls_md_hmac_starts(&ctx, (const uint8_t *)key, strlen(key));
    mbedtls_md_hmac_update(&ctx, (const uint8_t *)msg, strlen(msg));
    mbedtls_md_hmac_finish(&ctx, mac);
    mbedtls_md_free(&ctx);

    for (int i = 0; i < 32; i++) sprintf(out65 + i * 2, "%02x", mac[i]);
    out65[64] = '\0';
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------
void zt_begin(const char *device_id, const char *hmac_key, const char *mqtt_pass)
{
    s_id = device_id; s_key = hmac_key; s_pass = mqtt_pass;
    snprintf(s_topic, sizeof(s_topic), "devices/%s/telemetry", s_id);

    ESP_LOGI(TAG, "==== zero-trust mesh device: %s ====", s_id);

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    // seq must keep climbing across reboots. auth_verifier.py does tolerate a
    // reset through its SESSION_RESTART path, but only when the timestamp is
    // strictly newer -- persisting means we never lean on that fallback.
    // ponytail: one NVS write per publish (every 5s). Fine for a demo; if these
    // boards ever run for months, reserve seq+100 on boot instead.
    ESP_ERROR_CHECK(nvs_open("zt", NVS_READWRITE, &s_nvs));
    if (nvs_get_u32(s_nvs, "seq", &s_seq) != ESP_OK) s_seq = 1;
    ESP_LOGI(TAG, "nvs: resuming seq=%lu", (unsigned long)s_seq);

    gpio_config_t btn = {
        .pin_bit_mask = 1ULL << ZT_RESET_GPIO,
        .mode         = GPIO_MODE_INPUT,
        .pull_up_en   = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&btn);
    xTaskCreate(boot_button_task, "zt_boot", 2048, NULL, 4, NULL);

    creds_load();
    if (s_ssid[0] == '\0') {
        setup_mode_start();   // never falls through to telemetry
        return;
    }

    wifi_start();
    sntp_start();
}

bool zt_ready(void)
{
    if (s_setup_mode)  return false;   // waiting for the dashboard
    time_check();
    if (!s_wifi_up)    return false;
    if (!s_time_valid) return false;   // the hard gate
    return mqtt_ensure();
}

uint32_t zt_seq(void) { return s_seq; }

void zt_publish(const char *data_str, bool bad_hmac, int32_t seq_override)
{
    uint32_t seq = (seq_override >= 0) ? (uint32_t)seq_override : s_seq;
    uint32_t ts  = (uint32_t)time(NULL);

    char sign_str[128], hmac[65], payload[256];

    // EXACT format from gateway/core/auth_verifier.py:44
    //     sign_str = f"data:{data_str}|timestamp:{timestamp}|seq:{seq}"
    snprintf(sign_str, sizeof(sign_str), "data:%s|timestamp:%lu|seq:%lu",
             data_str, (unsigned long)ts, (unsigned long)seq);

    if (bad_hmac) {
        strcpy(hmac, "deadbeefdeadbeefdeadbeefdeadbeef"
                     "deadbeefdeadbeefdeadbeefdeadbeef");
    } else {
        hmac_hex(s_key, sign_str, hmac);
    }

    snprintf(payload, sizeof(payload),
             "{\"data\": %s, \"timestamp\": %lu, \"seq\": %lu, \"hmac\": \"%s\"}",
             data_str, (unsigned long)ts, (unsigned long)seq, hmac);

    ESP_LOGI(TAG, "sign: %s", sign_str);
    if (mqtt_publish_message(s_sock, s_topic, payload) < 0) {
        ESP_LOGE(TAG, "pub : FAILED on %s -- dropping socket, will reconnect", s_topic);
        mqtt_disconnect(s_sock);
        s_sock = -1;
        return;
    }
    ESP_LOGI(TAG, "pub : OK %s <- %s", s_topic, payload);

    if (seq_override < 0) {
        // Synchronous, in this same task, AFTER the publish and AFTER the
        // timestamp above was taken. That ordering is what makes it harmless
        // to the gateway's rate check: the cost lands in the GAP between this
        // message's timestamp and the next one's, so it can only stretch the
        // measured interval, never compress it. trust_scorer's flood branch
        // fires below MIN_INTERVAL=3s, i.e. on intervals that are too SHORT.
        // Instrumented so `idf.py monitor` shows the real number on real
        // hardware rather than an estimate -- see the nvs_us figure below.
        int64_t t0 = esp_timer_get_time();
        s_seq++;
        nvs_set_u32(s_nvs, "seq", s_seq);
        nvs_commit(s_nvs);
        int64_t nvs_us = esp_timer_get_time() - t0;

        // A page-compaction pass is the only thing here that costs real time.
        // Warn loudly if it ever approaches the 2s of headroom between the 5s
        // nominal cadence and the 3s floor.
        if (nvs_us > 100000) {
            ESP_LOGE(TAG, "nvs : seq=%lu took %lldus (>100ms, unusual -- page compaction?)",
                     (unsigned long)s_seq, nvs_us);
        } else {
            ESP_LOGI(TAG, "nvs : seq=%lu persisted in %lldus", (unsigned long)s_seq, nvs_us);
        }
    }
}
