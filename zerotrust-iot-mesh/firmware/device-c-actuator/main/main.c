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
    const char *mqtt_password = getenv("ZT_DEVICE_C_PASSWORD");
    if (mqtt_password == NULL) {
        fprintf(stderr, "ZT_DEVICE_C_PASSWORD is not set. Load gateway/broker/credentials.env first.\n");
        return 1;
    }

    printf("Starting Device C (Smart Actuator Simulator)...\n");
    int sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_C_ID, DEVICE_C_ID, mqtt_password);
    if (sock < 0) {
        fprintf(stderr, "Failed to connect to MQTT broker at %s:%d\n", MQTT_BROKER_HOST, MQTT_BROKER_PORT);
        return 1;
    }
    printf("Connected to broker.\n");

    // Subscribe to commands topic
    if (mqtt_subscribe_topic(sock, DEVICE_C_COMMANDS_TOPIC) < 0) {
        fprintf(stderr, "Failed to subscribe to commands topic: %s\n", DEVICE_C_COMMANDS_TOPIC);
        close(sock);
        return 1;
    }
    printf("Subscribed to command topic: %s\n", DEVICE_C_COMMANDS_TOPIC);

    int seq = 1;
    int state = 0; // 0 = OFF, 1 = ON
    int misbehave_mode = 0; // 0 = Normal, 1 = Compromised/Malfunctioning

    time_t last_publish_time = 0;
    char topic_buf[256];
    char payload_buf[512];

    while (1) {
        // Read incoming commands with a short timeout (500ms)
        int len = mqtt_read_message(sock, topic_buf, sizeof(topic_buf), 
                                    payload_buf, sizeof(payload_buf), 500);
        if (len < 0) {
            fprintf(stderr, "Broker disconnected, reconnecting in 2 seconds...\n");
            close(sock);
            sleep(2);
            sock = mqtt_connect_broker(MQTT_BROKER_HOST, MQTT_BROKER_PORT, DEVICE_C_ID, DEVICE_C_ID, mqtt_password);
            if (sock >= 0) {
                mqtt_subscribe_topic(sock, DEVICE_C_COMMANDS_TOPIC);
            }
            continue;
        } else if (len > 0) {
            printf("[%s] Received command on topic %s: %s\n", DEVICE_C_ID, topic_buf, payload_buf);
            
            if (strcmp(payload_buf, "ON") == 0) {
                state = 1;
                printf("[%s] Actuator turned ON\n", DEVICE_C_ID);
                last_publish_time = 0; // Trigger immediate publish
            } else if (strcmp(payload_buf, "OFF") == 0) {
                state = 0;
                printf("[%s] Actuator turned OFF\n", DEVICE_C_ID);
                last_publish_time = 0; // Trigger immediate publish
            } else if (strcmp(payload_buf, "MISBEHAVE_ON") == 0) {
                misbehave_mode = 1;
                printf("[%s] Compromise simulation activated! Entering misbehave mode.\n", DEVICE_C_ID);
            } else if (strcmp(payload_buf, "MISBEHAVE_OFF") == 0) {
                misbehave_mode = 0;
                state = 0;
                printf("[%s] Misbehave mode deactivated. Resetting to normal.\n", DEVICE_C_ID);
            }
        }

        // Telemetry publish check
        time_t now = time(NULL);
        int interval = misbehave_mode ? 1 : 5; // Flood if misbehave, else 5 seconds
        
        if (now - last_publish_time >= interval) {
            char data_str[32];
            char hmac_hex[65];

            if (misbehave_mode) {
                // Send out of bounds data (999) and an invalid HMAC signature
                sprintf(data_str, "%d", 999);
                
                // Construct invalid signature
                strcpy(hmac_hex, "deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef");
            } else {
                sprintf(data_str, "%d", state);

                // Sign string format: data:<value>|timestamp:<timestamp>|seq:<seq>
                char sign_str[256];
                sprintf(sign_str, "data:%s|timestamp:%ld|seq:%d", data_str, now, seq);

                // Compute HMAC
                hmac_sha256_hex(DEVICE_C_KEY, sign_str, hmac_hex);
            }

            // Build JSON payload
            char payload[512];
            sprintf(payload, "{\"data\": %s, \"timestamp\": %ld, \"seq\": %d, \"hmac\": \"%s\"}", 
                    data_str, now, seq, hmac_hex);

            printf("[%s] Publishing telemetry: %s\n", DEVICE_C_ID, payload);
            if (mqtt_publish_message(sock, DEVICE_C_TELEMETRY_TOPIC, payload) < 0) {
                printf("Publish failed.\n");
            }

            seq++;
            last_publish_time = now;
        }
    }

    mqtt_disconnect(sock);
    return 0;
}
