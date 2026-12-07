/* Shared configuration, binary TCP framing and didactic display helpers. */
#define _GNU_SOURCE
#include "echo_xor.h"
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <unistd.h>

static int transfer(int fd, uint8_t *data, size_t len, int writing)
{
    size_t offset = 0;
    while (offset < len) {
        ssize_t n = writing ? send(fd, data+offset, len-offset, MSG_NOSIGNAL)
                            : recv(fd, data+offset, len-offset, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return -1;
        if (n == 0) return offset || writing ? -1 : 0;
        offset += (size_t)n;
    }
    return 1;
}
int xor_load_key(uint8_t *key)
{
    *key = 0;
    const char *path = getenv("GUTSNET_XOR_KEY");
    if (!path) return -1;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return -1;
    struct stat st;
    int valid = fstat(fd, &st) == 0 && S_ISREG(st.st_mode) &&
        st.st_uid == geteuid() && !(st.st_mode & 077) && st.st_nlink == 1 && st.st_size == 1;
    ssize_t n = -1;
    if (valid) {
        do { n = read(fd, key, 1); } while (n < 0 && errno == EINTR);
    }
    close(fd);
    if (!valid || n != 1 || !*key) { xor_clear(key, 1); return -1; }
    return 0;
}
int xor_send_frame(int fd, const uint8_t *cipher, size_t len)
{
    if (len > ECHO_XOR_MAX || (len && !cipher)) return -1;
    uint8_t header[8] = {'G','N','X','1',0,0,0,0};
    for (unsigned i = 0; i < 4; ++i) header[7-i] = (uint8_t)(len >> (8*i));
    /* MSG_NOSIGNAL suppresses SIGPIPE if the peer closes mid-frame. */
    return transfer(fd, header, 8, 1) == 1 &&
        transfer(fd, (uint8_t *)cipher, len, 1) == 1 ? 0 : -1;
}
int xor_receive_frame(int fd, uint8_t **cipher, size_t *len)
{
    *cipher = NULL; *len = 0;
    uint8_t header[8];
    int rc = transfer(fd, header, 8, 0);
    if (rc != 1) return rc;
    if (memcmp(header, "GNX1", 4)) return -1;
    size_t count = 0;
    for (unsigned i = 4; i < 8; ++i) count = (count << 8) | header[i];
    if (count > ECHO_XOR_MAX) return -1;
    uint8_t *buffer = malloc(count ? count : 1);
    if (!buffer) return -1;
    if (transfer(fd, buffer, count, 0) != 1) {
        xor_clear(buffer, count); free(buffer); return -1;
    }
    *cipher = buffer; *len = count;
    return 1;
}
void xor_show(const char *side, const char *stage, const uint8_t *data, size_t len, int hex)
{
    size_t shown = len < 128 ? len : 128;
    fprintf(stderr, "[%s] %s (%zu bytes): ", side, stage, len);
    if (!hex) fputc('"', stderr);
    for (size_t i = 0; i < shown; ++i) {
        unsigned c = data[i];
        if (hex) fprintf(stderr, "%s%02X", i ? " " : "", c);
        else if (c == '"' || c == '\\') fprintf(stderr, "\\%c", c);
        else if (c >= 32 && c <= 126) fputc((int)c, stderr);
        else fprintf(stderr, "\\x%02X", c);
    }
    if (!hex) fputc('"', stderr);
    if (shown < len) fputs(" ... [solo primeros 128 bytes]", stderr);
    if (!len && hex) fputs("[vacio]", stderr);
    fputc('\n', stderr);
}
int xor_timeout(int fd)
{
    struct timeval t = {.tv_sec = 5};
    return setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t)) == 0 &&
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &t, sizeof(t)) == 0 ? 0 : -1;
}
static int endpoint(const char *host, const char *port, int listening)
{
    char *end;
    errno = 0;
    unsigned long value = strtoul(port, &end, 10);
    if (errno || !*port || *end || !value || value > 65535) return -1;
    struct addrinfo hints = {0}, *all = NULL;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_family = listening ? AF_INET : AF_UNSPEC;
    hints.ai_flags = listening ? AI_PASSIVE : 0;
    if (getaddrinfo(host, port, &hints, &all)) return -1;
    int fd = -1;
    for (struct addrinfo *a = all; a; a = a->ai_next) {
        fd = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (fd < 0) continue;
        int reuse = 1;
        if (listening) setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));
        if (xor_timeout(fd) == 0 && (listening ?
            (bind(fd, a->ai_addr, a->ai_addrlen) == 0 && listen(fd, 16) == 0) :
            connect(fd, a->ai_addr, a->ai_addrlen) == 0)) break;
        close(fd); fd = -1;
    }
    freeaddrinfo(all);
    return fd;
}
int xor_connect(const char *host, const char *port) { return endpoint(host, port, 0); }
int xor_listen(const char *port) { return endpoint(NULL, port, 1); }
