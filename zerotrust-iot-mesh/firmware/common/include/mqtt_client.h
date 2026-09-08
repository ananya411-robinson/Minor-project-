#ifndef MQTT_CLIENT_H
#define MQTT_CLIENT_H

#include <stdint.h>
#include <stddef.h>

// Connect to MQTT Broker and send CONNECT packet. Returns socket fd or -1 on error.
// The MQTT username is always the client_id (that is the identity the broker
// ACL in gateway/broker/acl.conf is keyed on). Pass password = NULL to connect
// anonymously, which the broker now rejects.
int mqtt_connect_broker(const char *host, int port, const char *client_id, const char *password);

// Publish QoS 0 message to a topic. Returns 0 on success, -1 on error.
int mqtt_publish_message(int sock, const char *topic, const char *payload);

// Subscribe to a topic. Returns 0 on success, -1 on error.
int mqtt_subscribe_topic(int sock, const char *topic);

// Read incoming MQTT message. Fills topic and payload buffers.
// Returns payload length if a message is received, 0 on timeout, and -1 on error/disconnect.
int mqtt_read_message(int sock, char *topic_out, size_t max_topic_len, 
                      char *payload_out, size_t max_payload_len, int timeout_ms);

// Send MQTT PINGREQ to keep connection alive.
int mqtt_ping(int sock);

// Close connection.
void mqtt_disconnect(int sock);

#endif // MQTT_CLIENT_H
