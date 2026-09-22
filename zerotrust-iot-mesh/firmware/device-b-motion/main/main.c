// Device B -- motion detector.
//
// Signs data with "%d" (0 or 1). The payload carries a JSON int, so
// auth_verifier.py falls through to its str(data) branch -- "0", never "0.00".
// Sending a float here would silently fail every HMAC check.
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_random.h"
#include "esp_log.h"

#include "zt_device.h"
#include "device_config.h"

static const char *TAG = "dev-b";

void app_main(void)
{
    zt_begin(DEVICE_B_ID, DEVICE_B_KEY, DEVICE_B_MQTT_PASS);

    int motion = 0;

    while (1) {
        if (!zt_ready()) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }

        // Simulated sensor: mostly idle, occasional trip that clears again.
        uint32_t roll = esp_random() % 100;
        if (motion == 0 && roll < 20)      motion = 1;
        else if (motion == 1 && roll < 60) motion = 0;

        char data_str[8];
        snprintf(data_str, sizeof(data_str), "%d", motion);

        ESP_LOGI(TAG, "motion=%d (seq %lu)", motion, (unsigned long)zt_seq());
        zt_publish(data_str, false, -1);

        vTaskDelay(pdMS_TO_TICKS(TELEMETRY_INTERVAL_SEC * 1000));
    }
}
