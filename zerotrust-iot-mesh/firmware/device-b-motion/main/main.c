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
    const char *mqtt_password = getenv("ZT_DEVICE_B_PASSWORD");
    if (mqtt_password == NULL) {
        fprintf(stderr, "ZT_DEVICE_B_PASSWORD is not set. Load gateway/broker/credentials.env first.\n");
        return 1;
    }

    printf("Starting Device B (Motion Detector Simulator)...\n");
    int sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_B_ID, DEVICE_B_ID, mqtt_password);
    if (sock < 0) {
        fprintf(stderr, "Failed to connect to MQTT broker at %s:%d\n", MQTT_BROKER_HOST, MQTT_BROKER_PORT);
        return 1;
    }
    printf("Connected to broker.\n");

    int seq = 1;
    srand(time(NULL));
    int motion = 0;

    while (1) {
        // Most of the time 0, occasionally 1
        int roll = rand() % 100;
        if (motion == 0 && roll < 20) {
            motion = 1;
        } else if (motion == 1 && roll < 60) {
            motion = 0;
        }

        time_t now = time(NULL);

        // Format data string
        char data_str[32];
        sprintf(data_str, "%d", motion);

        // Sign string format: data:<value>|timestamp:<timestamp>|seq:<seq>
        char sign_str[256];
        sprintf(sign_str, "data:%s|timestamp:%ld|seq:%d", data_str, now, seq);

        // Compute HMAC
        char hmac_hex[65];
        hmac_sha256_hex(DEVICE_B_KEY, sign_str, hmac_hex);

        // Build JSON payload
        char payload[512];
        sprintf(payload, "{\"data\": %s, \"timestamp\": %ld, \"seq\": %d, \"hmac\": \"%s\"}", 
                data_str, now, seq, hmac_hex);

        printf("[%s] Publishing: %s\n", DEVICE_B_ID, payload);
        if (mqtt_publish_message(sock, DEVICE_B_TELEMETRY_TOPIC, payload) < 0) {
            fprintf(stderr, "Publish failed, reconnecting in 2 seconds...\n");
            close(sock);
            sleep(2);
            sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_B_ID, DEVICE_B_ID, mqtt_password);
            if (sock < 0) continue;
        }

        seq++;
        sleep(4);
    }

    mqtt_disconnect(sock);
    return 0;
}
