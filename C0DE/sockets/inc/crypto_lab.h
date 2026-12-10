#ifndef GUTSNET_CRYPTO_LAB_H
#define GUTSNET_CRYPTO_LAB_H

#include <stddef.h>
#include <stdint.h>

#define CRYPTO_LAB_HEADER_SIZE 20u
#define CRYPTO_LAB_MAX_PAYLOAD 4096u

enum crypto_lab_algorithm {
  CRYPTO_LAB_XOR = 1,
  CRYPTO_LAB_CHACHA20_HMAC = 2,
  CRYPTO_LAB_AES128_CTR = 3,
  CRYPTO_LAB_AES128_GCM = 4
};

enum crypto_lab_status {
  CRYPTO_LAB_OK = 0,
  CRYPTO_LAB_UNSUPPORTED = 1,
  CRYPTO_LAB_INVALID_ARGUMENT = 2,
  CRYPTO_LAB_INVALID_LENGTH = 3,
  CRYPTO_LAB_INVALID_KEY = 4,
  CRYPTO_LAB_BUFFER_TOO_SMALL = 5,
  CRYPTO_LAB_AUTH_FAILED = 6
};

struct crypto_lab_algorithm_info {
  uint32_t key_size;
  uint32_t nonce_size;
  uint32_t tag_size;
};

struct crypto_lab_input {
  const uint8_t *key;
  size_t key_len;
  const uint8_t *nonce;
  size_t nonce_len;
  const uint8_t *header;
  size_t header_len;
  const uint8_t *data;
  size_t data_len;
};

/* Disabled and unknown IDs return UNSUPPORTED without writing info. */
int crypto_lab_get_info(uint32_t algorithm, struct crypto_lab_algorithm_info *info);

/* The header is opaque. The caller owns all buffers and supplies valid
 * storage for each declared length. NULL is allowed for zero-length fields.
 * Outputs must not overlap each other or input buffers (including the input
 * descriptor). Data output has data_len bytes, and tag output has tag_size
 * bytes. An algorithm without a tag requires zero tag capacity on seal.
 * Errors do not write to output. */
int crypto_lab_seal(uint32_t algorithm, const struct crypto_lab_input *input,
                    uint8_t *ciphertext, size_t ciphertext_capacity,
                    uint8_t *tag, size_t tag_capacity);
int crypto_lab_open(uint32_t algorithm, const struct crypto_lab_input *input,
                    const uint8_t *tag, size_t tag_len,
                    uint8_t *plaintext, size_t plaintext_capacity);

#endif
