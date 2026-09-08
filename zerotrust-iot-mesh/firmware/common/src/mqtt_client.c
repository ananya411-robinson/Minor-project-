#include "mqtt_client.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <sys/select.h>
#include <sys/time.h>
#include <errno.h>

int mqtt_connect_broker(const char *host, int port, const char *client_id, const char *password) {
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) {
        perror("Socket creation failed");
        return -1;
    }

    struct hostent *server = gethostbyname(host);
    if (server == NULL) {
        fprintf(stderr, "Error, no such host %s\n", host);
        close(sock);
        return -1;
    }

    struct sockaddr_in serv_addr;
    memset(&serv_addr, 0, sizeof(serv_addr));
    serv_addr.sin_family = AF_INET;
    memcpy(&serv_addr.sin_addr.s_addr, server->h_addr_list[0], server->h_length);
    serv_addr.sin_port = htons(port);

    if (connect(sock, (struct sockaddr *)&serv_addr, sizeof(serv_addr)) < 0) {
        perror("Connection failed");
        close(sock);
        return -1;
    }

    // Build MQTT CONNECT packet.
    //
    // The MQTT username is always the client_id: gateway/broker/acl.conf keys
    // its per-device rules on `user <device_id>`, and the device_id, the MQTT
    // client id and the SQLite devices.device_id are all the same string. The
    // broker sets allow_anonymous false, so a NULL password will be refused
    // with CONNACK code 4 or 5.
    uint8_t packet[512];
    int idx = 0;
    int client_id_len = strlen(client_id);
    int username_len = password ? client_id_len : 0;
    int password_len = password ? (int)strlen(password) : 0;

    int rem_len = 10 + 2 + client_id_len;
    if (password) {
        rem_len += 2 + username_len + 2 + password_len;
    }

    packet[idx++] = 0x10; // Fixed Header: CONNECT

    // Encode remaining length. With credentials this can exceed 127 bytes, so
    // use the full MQTT variable-length encoding rather than a single byte.
    int temp_len = rem_len;
    do {
        uint8_t digit = temp_len % 128;
        temp_len /= 128;
        if (temp_len > 0) digit |= 0x80;
        packet[idx++] = digit;
    } while (temp_len > 0);

    // Protocol Name: "MQTT"
    packet[idx++] = 0x00; // MSB
    packet[idx++] = 0x04; // LSB
    packet[idx++] = 'M';
    packet[idx++] = 'Q';
    packet[idx++] = 'T';
    packet[idx++] = 'T';

    packet[idx++] = 0x04; // Protocol Level: 4 (v3.1.1)
    // Connect Flags: Clean Session (0x02), plus Username (0x80) and
    // Password (0x40) when credentials are supplied.
    packet[idx++] = password ? 0xC2 : 0x02;

    // Keep Alive: 60 seconds
    packet[idx++] = 0x00; // MSB
    packet[idx++] = 0x3C; // LSB

    // Payload: Client Identifier, then Username, then Password (this order is
    // fixed by the MQTT 3.1.1 spec).
    packet[idx++] = (client_id_len >> 8) & 0xFF;
    packet[idx++] = client_id_len & 0xFF;
    memcpy(&packet[idx], client_id, client_id_len);
    idx += client_id_len;

    if (password) {
        packet[idx++] = (username_len >> 8) & 0xFF;
        packet[idx++] = username_len & 0xFF;
        memcpy(&packet[idx], client_id, username_len);
        idx += username_len;

        packet[idx++] = (password_len >> 8) & 0xFF;
        packet[idx++] = password_len & 0xFF;
        memcpy(&packet[idx], password, password_len);
        idx += password_len;
    }

    if (send(sock, packet, idx, 0) < 0) {
        perror("Send CONNECT failed");
        close(sock);
        return -1;
    }

    // Await CONNACK (4 bytes: 0x20, 0x02, session present, return code)
    uint8_t response[4];
    int recvd = recv(sock, response, 4, 0);
    if (recvd != 4 || response[0] != 0x20 || response[1] != 0x02) {
        fprintf(stderr, "Invalid MQTT CONNACK response\n");
        close(sock);
        return -1;
    }

    if (response[3] != 0x00) {
        fprintf(stderr, "Connection refused by broker, code: %d\n", response[3]);
        if (response[3] == 4 || response[3] == 5) {
            fprintf(stderr, "  (bad username/password, or this client is not in "
                            "gateway/broker/password_file)\n");
        }
        close(sock);
        return -1;
    }

    return sock;
}

int mqtt_publish_message(int sock, const char *topic, const char *payload) {
    int topic_len = strlen(topic);
    int payload_len = strlen(payload);
    int rem_len = 2 + topic_len + payload_len;

    // Variable length encoding for remaining length
    uint8_t header[8];
    int h_idx = 0;
    header[h_idx++] = 0x30; // Fixed Header: PUBLISH (QoS 0)

    int temp = rem_len;
    do {
        uint8_t digit = temp % 128;
        temp = temp / 128;
        if (temp > 0) {
            digit |= 0x80;
        }
        header[h_idx++] = digit;
    } while (temp > 0);

    // Send fixed header
    if (send(sock, header, h_idx, 0) < 0) return -1;

    // Send topic length and topic
    uint8_t topic_len_buf[2];
    topic_len_buf[0] = (topic_len >> 8) & 0xFF;
    topic_len_buf[1] = topic_len & 0xFF;
    if (send(sock, topic_len_buf, 2, 0) < 0) return -1;
    if (send(sock, topic, topic_len, 0) < 0) return -1;

    // Send payload
    if (send(sock, payload, payload_len, 0) < 0) return -1;

    return 0;
}

int mqtt_subscribe_topic(int sock, const char *topic) {
    int topic_len = strlen(topic);
    int rem_len = 2 + 2 + topic_len + 1; // Packet ID (2) + Topic Len (2) + Topic + QoS (1)

    uint8_t packet[512];
    int idx = 0;
    packet[idx++] = 0x82; // Fixed Header: SUBSCRIBE (QoS 1)
    packet[idx++] = (uint8_t)rem_len;

    // Packet Identifier
    packet[idx++] = 0x00; // MSB
    packet[idx++] = 0x01; // LSB (Packet ID = 1)

    // Topic Length & Topic
    packet[idx++] = (topic_len >> 8) & 0xFF;
    packet[idx++] = topic_len & 0xFF;
    memcpy(&packet[idx], topic, topic_len);
    idx += topic_len;

    packet[idx++] = 0x00; // Requested QoS: 0

    if (send(sock, packet, idx, 0) < 0) {
        perror("SUBSCRIBE send failed");
        return -1;
    }

    // Await SUBACK (5 bytes)
    uint8_t response[5];
    int recvd = recv(sock, response, 5, 0);
    if (recvd != 5 || response[0] != 0x90) {
        fprintf(stderr, "Invalid MQTT SUBACK response\n");
        return -1;
    }

    return 0;
}

int mqtt_read_message(int sock, char *topic_out, size_t max_topic_len, 
                      char *payload_out, size_t max_payload_len, int timeout_ms) {
    fd_set fds;
    struct timeval tv;
    
    FD_ZERO(&fds);
    FD_SET(sock, &fds);
    
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;

    int result = select(sock + 1, &fds, NULL, NULL, &tv);
    if (result < 0) {
        if (errno == EINTR) return 0; // Interrupted, try again
        return -1; // Error
    } else if (result == 0) {
        return 0; // Timeout, no message
    }

    // Read fixed header byte
    uint8_t header_byte;
    int n = recv(sock, &header_byte, 1, 0);
    if (n <= 0) return -1; // Disconnect/Error

    // Decode Remaining Length
    uint32_t multiplier = 1;
    uint32_t remaining_length = 0;
    uint8_t encoded_byte;
    do {
        n = recv(sock, &encoded_byte, 1, 0);
        if (n <= 0) return -1;
        remaining_length += (encoded_byte & 127) * multiplier;
        multiplier *= 128;
        if (multiplier > 128 * 128 * 128) {
            fprintf(stderr, "Remaining length is too large\n");
            return -1;
        }
    } while ((encoded_byte & 128) != 0);

    // If not a PUBLISH packet, read and discard the payload bytes
    if ((header_byte & 0xF0) != 0x30) {
        uint8_t discard[1024];
        uint32_t bytes_to_discard = remaining_length;
        while (bytes_to_discard > 0) {
            uint32_t chunk = bytes_to_discard > sizeof(discard) ? sizeof(discard) : bytes_to_discard;
            n = recv(sock, discard, chunk, 0);
            if (n <= 0) return -1;
            bytes_to_discard -= n;
        }
        
        // If it was a PINGRESP, return 0
        if (header_byte == 0xD0) {
            return 0;
        }
        return 0;
    }

    // For a PUBLISH packet:
    // Read topic length (2 bytes)
    uint8_t len_bytes[2];
    n = recv(sock, len_bytes, 2, 0);
    if (n != 2) return -1;
    uint32_t topic_len = (len_bytes[0] << 8) | len_bytes[1];

    if (topic_len >= max_topic_len) {
        fprintf(stderr, "Topic too long for buffer\n");
        return -1;
    }

    // Read topic
    uint32_t total_topic_read = 0;
    while (total_topic_read < topic_len) {
        n = recv(sock, topic_out + total_topic_read, topic_len - total_topic_read, 0);
        if (n <= 0) return -1;
        total_topic_read += n;
    }
    topic_out[topic_len] = '\0';

    // Calculate payload size
    uint32_t payload_len = remaining_length - 2 - topic_len;
    if (payload_len >= max_payload_len) {
        fprintf(stderr, "Payload too long for buffer\n");
        return -1;
    }

    // Read payload
    uint32_t total_payload_read = 0;
    while (total_payload_read < payload_len) {
        n = recv(sock, payload_out + total_payload_read, payload_len - total_payload_read, 0);
        if (n <= 0) return -1;
        total_payload_read += n;
    }
    payload_out[payload_len] = '\0';

    return (int)payload_len;
}

int mqtt_ping(int sock) {
    uint8_t packet[2] = {0xC0, 0x00}; // PINGREQ
    if (send(sock, packet, 2, 0) < 0) return -1;
    return 0;
}

void mqtt_disconnect(int sock) {
    uint8_t packet[2] = {0xE0, 0x00}; // DISCONNECT
    send(sock, packet, 2, 0);
    close(sock);
}
