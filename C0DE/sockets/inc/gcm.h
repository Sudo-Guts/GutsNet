#ifndef GUTSNET_GCM_H
#define GUTSNET_GCM_H
#include "aes128.h"
/* Nonce must have exactly 12 bytes. Tags always have 16 bytes.
 * Caller owns nonce uniqueness. Buffers may alias exactly, not partially.
 * On authentication/argument failure, decrypt leaves output untouched.
 * NULL data is allowed only with zero length. */
int gcm_encrypt(const uint8_t key[16], const uint8_t *nonce, size_t nonce_len,
    const uint8_t *aad, size_t aad_len, const uint8_t *plain, size_t len,
    uint8_t *cipher, uint8_t tag[16]);
int gcm_decrypt(const uint8_t key[16], const uint8_t *nonce, size_t nonce_len,
    const uint8_t *aad, size_t aad_len, const uint8_t *cipher, size_t len,
    const uint8_t tag[16], uint8_t *plain);
#endif
