#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <time.h>
#include <string.h>
#include "mqtt_client.h"
#include "hmac_auth.h"
#include "device_config.h"

int main() {
    // MQTT password comes from the environment (see gateway/broker/setup_broker_users.sh)
    const char *mqtt_password = getenv("ZT_DEVICE_A_PASSWORD");
    if (mqtt_password == NULL) {
        fprintf(stderr, "ZT_DEVICE_A_PASSWORD is not set. Load gateway/broker/credentials.env first.\n");
        return 1;
    }

    printf("Starting Device A (Temperature Sensor Simulator)...\n");
    int sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_A_ID, DEVICE_A_ID, mqtt_password);
    if (sock < 0) {
        fprintf(stderr, "Failed to connect to MQTT broker at %s:%d\n", MQTT_BROKER_HOST, MQTT_BROKER_PORT);
        return 1;
    }
    printf("Connected to broker.\n");

    int seq = 1;
    srand(time(NULL));
    float temp = 22.0f;

    while (1) {
        // Random walk of temperature between 18C and 28C
        float noise = ((float)rand() / (float)RAND_MAX - 0.5f) * 0.4f;
        temp += noise;
        if (temp < 15.0f) temp = 15.0f;
        if (temp > 35.0f) temp = 35.0f;

        time_t now = time(NULL);

        // Format data string (match Python's JSON float representation)
        char data_str[32];
        sprintf(data_str, "%.2f", temp);

        // Sign string format: data:<value>|timestamp:<timestamp>|seq:<seq>
        char sign_str[256];
        sprintf(sign_str, "data:%s|timestamp:%ld|seq:%d", data_str, now, seq);

        // Compute HMAC
        char hmac_hex[65];
        hmac_sha256_hex(DEVICE_A_KEY, sign_str, hmac_hex);

        // Build JSON payload
        char payload[512];
        sprintf(payload, "{\"data\": %s, \"timestamp\": %ld, \"seq\": %d, \"hmac\": \"%s\"}", 
                data_str, now, seq, hmac_hex);

        printf("[%s] Publishing: %s\n", DEVICE_A_ID, payload);
        if (mqtt_publish_message(sock, DEVICE_A_TELEMETRY_TOPIC, payload) < 0) {
            fprintf(stderr, "Publish failed, reconnecting in 2 seconds...\n");
            close(sock);
            sleep(2);
            sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_A_ID, DEVICE_A_ID, mqtt_password);
            if (sock < 0) continue;
        }

        seq++;
        sleep(3);
    }

    mqtt_disconnect(sock);
    return 0;
}
