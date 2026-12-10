#include "crypto_lab.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
  const uint8_t key[] = {0x2a};
  const uint8_t zero[] = {0};
  const uint8_t header[CRYPTO_LAB_HEADER_SIZE] = {0};
  const uint8_t message[] = {'H', 'o', 'l', 'a', 0, 0xff};
  const uint8_t expected[] = {0x62, 0x45, 0x46, 0x4b, 0x2a, 0xd5};
  uint8_t cipher[sizeof(message) + 1] = {0};
  uint8_t output[sizeof(message)] = {0};
  struct crypto_lab_input input = {
    .key = key, .key_len = sizeof(key), .header = header, .header_len = sizeof(header),
    .data = message, .data_len = sizeof(message)
  };
  struct crypto_lab_algorithm_info info = {99, 99, 99};

  for (uint32_t id = 2; id <= 5; ++id) {
    assert(crypto_lab_get_info(id, &info) == CRYPTO_LAB_UNSUPPORTED);
    assert(info.key_size == 99);
    assert(crypto_lab_seal(id, &input, cipher, sizeof(cipher), NULL, 0)
           == CRYPTO_LAB_UNSUPPORTED);
    assert(crypto_lab_open(id, &input, NULL, 0, output, sizeof(output))
           == CRYPTO_LAB_UNSUPPORTED);
  }
  assert(crypto_lab_get_info(1, NULL) == CRYPTO_LAB_INVALID_ARGUMENT);
  assert(crypto_lab_get_info(1, &info) == CRYPTO_LAB_OK);
  assert(info.key_size == 1 && !info.nonce_size && !info.tag_size);

  assert(crypto_lab_seal(1, &input, cipher, sizeof(cipher), NULL, 0) == CRYPTO_LAB_OK);
  assert(!memcmp(cipher, expected, sizeof(expected)) && cipher[sizeof(message)] == 0);
  input.data = cipher;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output)) == CRYPTO_LAB_OK);
  assert(!memcmp(output, message, sizeof(message)));

  assert(crypto_lab_open(1, &input, NULL, 0, cipher+1, sizeof(output))
         == CRYPTO_LAB_INVALID_ARGUMENT);
  assert(crypto_lab_open(1, &input, NULL, 0, cipher, sizeof(output))
         == CRYPTO_LAB_INVALID_ARGUMENT);
  assert(!memcmp(cipher, expected, sizeof(expected)) && cipher[sizeof(message)] == 0);

  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output)-1)
         == CRYPTO_LAB_BUFFER_TOO_SMALL);
  assert(crypto_lab_open(1, &input, key, 1, output, sizeof(output))
         == CRYPTO_LAB_INVALID_LENGTH);
  assert(crypto_lab_seal(1, &input, output, sizeof(output), cipher, 1)
         == CRYPTO_LAB_INVALID_LENGTH);
  assert(crypto_lab_open(1, &input, NULL, 0, NULL, sizeof(output))
         == CRYPTO_LAB_INVALID_ARGUMENT);
  assert(crypto_lab_open(1, NULL, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_ARGUMENT);
  input.key = zero;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_KEY);
  assert(crypto_lab_seal(1, &input, output, sizeof(output), NULL, 0)
         == CRYPTO_LAB_INVALID_KEY);
  input.key = NULL;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_ARGUMENT);
  input.key = key;
  input.header_len--;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_LENGTH);
  input.header_len++;
  input.nonce_len = 1;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_LENGTH);
  input.nonce_len = 0;
  input.data_len = 0;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_LENGTH);
  input.data_len = CRYPTO_LAB_MAX_PAYLOAD+1;
  assert(crypto_lab_open(1, &input, NULL, 0, output, sizeof(output))
         == CRYPTO_LAB_INVALID_LENGTH);
  assert(!memcmp(output, message, sizeof(message)));

  puts("crypto_lab C ABI: XOR, discovery, buffer validation and error atomicity OK");
  return 0;
}
