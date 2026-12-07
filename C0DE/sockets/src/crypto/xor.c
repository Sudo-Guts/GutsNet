/* Demonstration: C[i] = P[i] XOR K; P[i] = C[i] XOR K.
 * A repeated one-byte key is intentionally simple and trivially breakable. */
#include "echo_xor.h"
void xor_apply(uint8_t *out, const uint8_t *in, size_t len, uint8_t key)
{
    for (size_t i = 0; i < len; ++i) out[i] = in[i] ^ key;
}
void xor_clear(void *data, size_t len)
{
    volatile uint8_t *p = data;
    while (len--) *p++ = 0;
}
