/* AES-128 from FIPS 197. State uses column-major byte order.
 * The S-box is computed in GF(2^8), avoiding secret-indexed lookup tables.
 * This educational implementation has not received side-channel review. */
#include "aes128.h"
#include <string.h>
void secure_clear(void *p, size_t n)
{
    volatile uint8_t *v = p;
    while (n--) *v++ = 0;
}
static uint8_t mul(uint8_t a, uint8_t b)
{
    uint8_t z = 0;
    for (unsigned i = 0; i < 8; ++i) {
        z ^= a & (uint8_t)(0u - (b & 1u));
        a = (uint8_t)((a << 1) ^ (0x1bu & (0u - (a >> 7))));
        b >>= 1;
    }
    return z;
}
static uint8_t rot(uint8_t x, unsigned n)
{
    return (uint8_t)((x << n) | (x >> (8 - n)));
}
static uint8_t sub(uint8_t x)
{
    /* x^254 is the multiplicative inverse; zero maps to zero. */
    uint8_t y = 1, base = x;
    for (unsigned e = 254; e; e >>= 1) {
        if (e & 1) y = mul(y, base); /* Public, fixed exponent. */
        base = mul(base, base);
    }
    return y ^ rot(y, 1) ^ rot(y, 2) ^ rot(y, 3) ^ rot(y, 4) ^ 0x63;
}
void aes128_init(aes128_ctx *ctx, const uint8_t key[16])
{
    memcpy(ctx->round_keys, key, 16);
    uint8_t rc = 1, t[4];
    for (unsigned i = 16; i < 176; i += 4) {
        memcpy(t, ctx->round_keys + i - 4, 4);
        if (i % 16 == 0) {
            uint8_t first = t[0];
            t[0] = sub(t[1]) ^ rc; t[1] = sub(t[2]);
            t[2] = sub(t[3]); t[3] = sub(first);
            rc = mul(rc, 2);
        }
        for (unsigned j = 0; j < 4; ++j)
            ctx->round_keys[i+j] = ctx->round_keys[i+j-16] ^ t[j];
    }
    secure_clear(t, sizeof(t));
}
static void add_round_key(uint8_t s[16], const uint8_t *k)
{
    for (unsigned i = 0; i < 16; ++i) s[i] ^= k[i];
}
static void sub_shift(uint8_t s[16])
{
    uint8_t t[16];
    for (unsigned c = 0; c < 4; ++c)
        for (unsigned row = 0; row < 4; ++row)
            t[4*c+row] = sub(s[4*((c+row)%4)+row]);
    memcpy(s, t, 16);
    secure_clear(t, sizeof(t));
}
static void mix_columns(uint8_t s[16])
{
    for (unsigned c = 0; c < 16; c += 4) {
        uint8_t a=s[c], b=s[c+1], d=s[c+2], e=s[c+3];
        s[c]   = mul(a,2)^mul(b,3)^d^e;
        s[c+1] = a^mul(b,2)^mul(d,3)^e;
        s[c+2] = a^b^mul(d,2)^mul(e,3);
        s[c+3] = mul(a,3)^b^d^mul(e,2);
    }
}
void aes128_encrypt(const aes128_ctx *ctx, const uint8_t in[16], uint8_t out[16])
{
    uint8_t s[16];
    memcpy(s, in, 16);
    add_round_key(s, ctx->round_keys);
    for (unsigned round = 1; round <= 10; ++round) {
        sub_shift(s);
        if (round != 10) mix_columns(s);
        add_round_key(s, ctx->round_keys + 16*round);
    }
    memcpy(out, s, 16);
    secure_clear(s, sizeof(s));
}
