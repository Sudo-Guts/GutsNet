#ifndef GUTSNET_RANDOM_H
#define GUTSNET_RANDOM_H
#include "aes128.h"
int secure_random(void *p, size_t n);
int load_echo_keys(uint8_t keys[32]);
/* Reserve and fsync a random nonce before use. All senders sharing any key
 * must use the same persistent ledger on a filesystem supporting flock/fsync. */
int reserve_nonce(const uint8_t key[16], uint8_t nonce[12]);
#endif
