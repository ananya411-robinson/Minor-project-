// Device A -- temperature sensor.
//
// Signs data with "%.2f": the payload carries a JSON float, so
// auth_verifier.py takes its f"{data:.2f}" branch (tested BEFORE the bool
// branch). 24.8 must go on the wire as 24.80 or every HMAC check fails.
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_random.h"
#include "esp_log.h"

#include "zt_device.h"
#include "device_config.h"

static const char *TAG = "dev-a";

void app_main(void)
{
    zt_begin(DEVICE_A_ID, DEVICE_A_KEY, DEVICE_A_MQTT_PASS);

    float temp_c = 22.0f;

    while (1) {
        // Poll the gate. vTaskDelay is a FreeRTOS tick yield, not a busy wait:
        // the WiFi/SNTP/MQTT stacks all run while this task sleeps.
        if (!zt_ready()) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }

        // Simulated sensor: random walk clamped to a plausible indoor range.
        temp_c += ((float)(esp_random() % 81) - 40.0f) / 100.0f;
        if (temp_c < 18.0f) temp_c = 18.0f;
        if (temp_c > 28.0f) temp_c = 28.0f;

        char data_str[16];
        snprintf(data_str, sizeof(data_str), "%.2f", temp_c);

        ESP_LOGI(TAG, "reading %s C (seq %lu)", data_str, (unsigned long)zt_seq());
        zt_publish(data_str, false, -1);

        vTaskDelay(pdMS_TO_TICKS(TELEMETRY_INTERVAL_SEC * 1000));
    }
}
