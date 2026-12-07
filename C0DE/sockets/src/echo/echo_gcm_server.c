/* Independent academic encrypted Echo server: one exchange per connection. */
#include "echo_frame.h"
#include "secure_random.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>
/* Enable the educational trace with GUTSNET_TRACE=1.
 * No plaintext is passed to Echo before successful GCM authentication. */
int main(int argc, char **argv)
{
    if (argc > 2) {
        fprintf(stderr, "Uso: %s [puerto=7443]\n", argv[0]);
        return 1;
    }
    uint8_t keys[32] = {0};
    if (load_echo_keys(keys) < 0) {
        fprintf(stderr, "Claves externas invalidas\n");
        return 1;
    }
    echo_trace_step("SERVIDOR", "1. Dos claves direccionales externas cargadas (no se muestran).");
    int server = echo_listen(argc == 2 ? argv[1] : "7443");
    if (server < 0) { secure_clear(keys, 32); perror("listen"); return 1; }
    puts("Echo GCM listo");
    fflush(stdout);
    for (;;) {
        int fd = accept(server, NULL, NULL);
        if (fd < 0) { if (errno == EINTR) continue; break; }
        uint8_t *plain = NULL;
        size_t n = 0;

        /* 2. Receive C->S frame: validate AAD structure and length, verify
         * tag, then decrypt via AES-CTR. On failure plain remains NULL. */
        echo_trace_step("SERVIDOR", "2. Conexion aceptada; recibir y autenticar solicitud cliente->servidor.");
        if (echo_timeout(fd) == 0 && echo_receive(fd, keys, 0, &plain, &n) == 1) {
            /* 3. Echo processes only authenticated bytes: return unchanged. */
            echo_trace_step("SERVIDOR", "3. Solicitud autenticada y descifrada; Echo conserva sus bytes.");

            /* 4. The opposite key and a freshly reserved nonce protect the
             * reply. echo_send runs gcm_encrypt and complete TCP writes. */
            echo_trace_step("SERVIDOR", "4. Cifrar respuesta con la clave servidor->cliente y un nonce nuevo.");
            if (echo_send(fd, keys+16, 1, plain, n) < 0)
                fprintf(stderr, "Respuesta GCM fallida\n");
        } else {
            echo_trace_step("SERVIDOR", "Solicitud no aceptada; no se procesa ni devuelve texto plano.");
        }
        /* 5. No decrypted bytes survive normal per-connection cleanup. */
        if (plain) { secure_clear(plain, n); free(plain); }
        close(fd);
        echo_trace_step("SERVIDOR", "5. Buffer limpiado y conexion cerrada; esperar otro cliente.");
    }
    close(server);
    secure_clear(keys, 32);
    return 1;
}
