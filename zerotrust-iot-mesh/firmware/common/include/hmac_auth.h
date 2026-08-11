#ifndef HMAC_AUTH_H
#define HMAC_AUTH_H

#include <stdint.h>
#include <stddef.h>

#define SHA256_BLOCK_SIZE 32

// Compute SHA-256 hash of data
void sha256_hash(const uint8_t *data, size_t len, uint8_t *hash);

// Compute HMAC-SHA256 of data using key
void hmac_sha256(const uint8_t *key, size_t key_len, 
                 const uint8_t *data, size_t data_len, 
                 uint8_t *mac);

// Helper to compute HMAC-SHA256 and return it as a 64-char hex string (+ null terminator)
void hmac_sha256_hex(const char *key, const char *data, char *hex_output);

#endif // HMAC_AUTH_H
