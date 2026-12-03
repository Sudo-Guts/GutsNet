/* Academic AES-128, FIPS 197. Only the forward cipher is needed by CTR. */
#ifndef GUTSNET_AES128_H
#define GUTSNET_AES128_H
#include <stddef.h>
#include <stdint.h>
typedef struct { uint8_t round_keys[176]; } aes128_ctx;
void secure_clear(void *p, size_t n);
void aes128_init(aes128_ctx *ctx, const uint8_t key[16]);
void aes128_encrypt(const aes128_ctx *ctx, const uint8_t in[16], uint8_t out[16]);
#endif
