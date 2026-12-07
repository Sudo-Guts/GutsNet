/* Academic XOR Echo. No confidentiality or authentication guarantees. */
#ifndef GUTSNET_ECHO_XOR_H
#define GUTSNET_ECHO_XOR_H
#include <stddef.h>
#include <stdint.h>
#define ECHO_XOR_MAX (1024u * 1024u)
/* Same operation encrypts and decrypts; exact in-place buffers are allowed. */
void xor_apply(uint8_t *out, const uint8_t *in, size_t len, uint8_t key);
void xor_clear(void *data, size_t len);
/* Read exactly one nonzero byte from a private GUTSNET_XOR_KEY file. */
int xor_load_key(uint8_t *key);
/* GNX1 + uint32 length in network byte order + ciphertext. No tag/nonce.
 * Receive returns 1=complete, 0=clean EOF, -1=invalid/truncated/error. */
int xor_send_frame(int fd, const uint8_t *cipher, size_t len);
int xor_receive_frame(int fd, uint8_t **cipher, size_t *len);
int xor_connect(const char *host, const char *port);
int xor_listen(const char *port);
int xor_timeout(int fd);
/* Always-on didactic logs to stderr, capped at 128 bytes per field.
 * Text uses escaping to prevent control bytes from affecting the terminal. */
void xor_show(const char *side, const char *stage, const uint8_t *data, size_t len, int hex);
#endif
