// Device C -- actuator, plus the live quarantine demo trigger.
//
// MISBEHAVE_MODE is compile-time, as you asked. Flash it to 0 for the clean
// run, reflash with 1 on stage. The BOOT button (GPIO0) is also wired up as a
// runtime toggle -- it is on every ESP32 devkit and needs no external parts, so
// it was 15 lines to add and saves a reflash mid-demo. Ignore it if unwanted:
// leave MISBEHAVE_MODE at 0 and never press it.
//
// It does NOT subscribe to devices/device-c-actuator/commands. acl.conf grants
// read there, but nothing in gateway/ ever publishes to that topic.
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "esp_random.h"
#include "esp_log.h"

#include "zt_device.h"
#include "device_config.h"

static const char *TAG = "dev-c";

// 0 = behave at boot, 1 = misbehave from the first publish.
#define MISBEHAVE_MODE 0

// Which failure to demo:
//   1 -> INVALID_HMAC    (signature simply doesn't verify -- the cleaner story)
//   0 -> REPLAY_SEQUENCE (replays seq=1, exercising the anti-replay watermark)
#define MISBEHAVE_BAD_HMAC 1

#define BOOT_BUTTON_GPIO 0

static bool boot_button_pressed(void)
{
    static int      prev = 1;
    static uint32_t last_change = 0;

    int now = gpio_get_level(BOOT_BUTTON_GPIO);
    if (now != prev && (esp_log_timestamp() - last_change) > 50) {
        last_change = esp_log_timestamp();
        prev = now;
        return now == 0;   // active low
    }
    return false;
}

void app_main(void)
{
    gpio_config_t btn = {
        .pin_bit_mask = 1ULL << BOOT_BUTTON_GPIO,
        .mode         = GPIO_MODE_INPUT,
        .pull_up_en   = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&btn);

    zt_begin(DEVICE_C_ID, DEVICE_C_KEY, DEVICE_C_MQTT_PASS);

    bool misbehaving = MISBEHAVE_MODE;
    int  state       = 0;
    ESP_LOGI(TAG, "demo: misbehave=%d (press BOOT/GPIO0 to toggle live)", misbehaving);

    TickType_t next_pub = 0;

    while (1) {
        if (boot_button_pressed()) {
            misbehaving = !misbehaving;
            ESP_LOGE(TAG, "*** demo: MISBEHAVE MODE %s ***",
                     misbehaving ? "ARMED" : "disarmed");
        }

        if (!zt_ready()) {
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        // Misbehaving also floods at 1s, under trust_scorer's MIN_INTERVAL, so
        // the rate rule fires alongside the auth failure.
        TickType_t interval = pdMS_TO_TICKS(
            misbehaving ? 1000 : TELEMETRY_INTERVAL_SEC * 1000);

        if (xTaskGetTickCount() < next_pub) {
            vTaskDelay(pdMS_TO_TICKS(50));   // keep the button responsive
            continue;
        }
        next_pub = xTaskGetTickCount() + interval;

        // Simulated actuator: flips occasionally on its own.
        if ((esp_random() % 100) < 15) state = !state;

        char data_str[8];
        snprintf(data_str, sizeof(data_str), "%d", state);

        if (!misbehaving) {
            ESP_LOGI(TAG, "state=%d (seq %lu)", state, (unsigned long)zt_seq());
            zt_publish(data_str, false, -1);
        } else if (MISBEHAVE_BAD_HMAC) {
            ESP_LOGE(TAG, "demo: publishing a deliberately INVALID HMAC");
            zt_publish(data_str, true, -1);
        } else {
            ESP_LOGE(TAG, "demo: replaying seq=1 (corrupted counter)");
            zt_publish(data_str, false, 1);
        }
    }
}
