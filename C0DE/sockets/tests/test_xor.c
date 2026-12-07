/* Known example, full byte range, framing, partial writes and EINTR. */
#define _POSIX_C_SOURCE 200809L
#include "echo_xor.h"
#include <assert.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static volatile sig_atomic_t interruptions;
static void tick(int sig) { (void)sig; ++interruptions; }
int main(void)
{
    uint8_t result[256], input[256], expected[4] = {0x62,0x45,0x46,0x4b};
    xor_apply(result, (const uint8_t *)"Hola", 4, 0x2a);
    assert(!memcmp(result, expected, 4));
    for (unsigned i = 0; i < 256; ++i) input[i] = (uint8_t)i;
    for (unsigned key = 1; key < 256; ++key) {
        xor_apply(result, input, 256, (uint8_t)key);
        for (unsigned i = 0; i < 256; ++i) assert(result[i] == (input[i] ^ key));
        xor_apply(result, result, 256, (uint8_t)key);
        assert(!memcmp(result, input, 256));
    }
    xor_apply(NULL, NULL, 0, 42);
    xor_clear(result, sizeof(result));
    for (unsigned i = 0; i < 256; ++i) assert(!result[i]);

    int pair[2]; assert(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    int small = 512;
    assert(setsockopt(pair[1], SOL_SOCKET, SO_SNDBUF, &small, sizeof(small)) == 0);
    uint8_t *large = malloc(65536); assert(large);
    for (size_t i = 0; i < 65536; ++i) large[i] = (uint8_t)i;
    assert(xor_send_frame(pair[1], large, ECHO_XOR_MAX+1) < 0);
    pid_t pid = fork(); assert(pid >= 0);
    if (!pid) {
        close(pair[0]);
        struct timespec delay = {.tv_nsec = 50000000}; nanosleep(&delay, NULL);
        int rc = xor_send_frame(pair[1], large, 65536);
        close(pair[1]); _exit(rc ? 1 : 0);
    }
    close(pair[1]);
    struct sigaction action = {0}, previous;
    action.sa_handler = tick; sigemptyset(&action.sa_mask);
    assert(sigaction(SIGALRM, &action, &previous) == 0);
    struct itimerval timer = {.it_value={.tv_usec=1000}, .it_interval={.tv_usec=1000}};
    assert(setitimer(ITIMER_REAL, &timer, NULL) == 0);
    uint8_t *received = NULL; size_t len = 0;
    assert(xor_receive_frame(pair[0], &received, &len) == 1);
    assert(len == 65536 && !memcmp(received, large, len) && interruptions > 0);
    memset(&timer, 0, sizeof(timer)); assert(setitimer(ITIMER_REAL, &timer, NULL) == 0);
    assert(sigaction(SIGALRM, &previous, NULL) == 0);
    free(received);
    assert(xor_receive_frame(pair[0], &received, &len) == 0 && !received && len == 0);
    close(pair[0]); free(large);
    int status;
    assert(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0);
    puts("XOR: Hola example, 256 bytes x 255 keys, in-place, empty, partial I/O and EINTR: OK");
    return 0;
}
