/* GutsNet - Academic XOR Echo server. One request/reply per connection.
 * Displays the entire encrypt/decrypt path for short demonstration messages. */
#include "echo_xor.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc > 2) { fprintf(stderr, "Uso: %s [puerto=7443]\n", argv[0]); return 1; }
    uint8_t key = 0;
    if (xor_load_key(&key) < 0) {
        fprintf(stderr, "Clave XOR invalida: configure GUTSNET_XOR_KEY (archivo privado de 1 byte no nulo).\n");
        return 1;
    }
    int server = xor_listen(argc == 2 ? argv[1] : "7443");
    if (server < 0) { perror("listen XOR"); xor_clear(&key, 1); return 1; }
    puts("Echo XOR listo"); fflush(stdout);
    for (;;) {
        int fd = accept(server, NULL, NULL);
        if (fd < 0) { if (errno == EINTR) continue; break; }
        uint8_t *message = NULL;
        size_t len = 0;

        /* 1. Reject incomplete/oversized frames; this is structural validation,
         * not authentication. The same key must be configured on both peers. */
        if (xor_timeout(fd) == 0 && xor_receive_frame(fd, &message, &len) == 1) {
            xor_show("SERVIDOR", "1. Mensaje cifrado recibido (hex)", message, len, 1);

            /* 2. DECRYPT HERE: plaintext[i] = ciphertext[i] XOR key. */
            fprintf(stderr, "[SERVIDOR] 2. Descifrando: P[i] = C[i] XOR K (sin autenticacion)\n");
            xor_apply(message, message, len, key);
            xor_show("SERVIDOR", "Mensaje descifrado", message, len, 0);

            /* 3. Echo preserves all decrypted bytes, including zero bytes. */
            fprintf(stderr, "[SERVIDOR] 3. Echo conserva el mensaje para responder.\n");

            /* 4. ENCRYPT HERE again before sending the Echo response. */
            fprintf(stderr, "[SERVIDOR] 4. Cifrando respuesta: C[i] = P[i] XOR K\n");
            xor_apply(message, message, len, key);
            xor_show("SERVIDOR", "Respuesta cifrada (hex)", message, len, 1);
            if (xor_send_frame(fd, message, len) < 0)
                fprintf(stderr, "[SERVIDOR] Error al enviar respuesta.\n");
            else fprintf(stderr, "[SERVIDOR] 5. Respuesta cifrada enviada.\n");
        } else fprintf(stderr, "[SERVIDOR] Frame incompleto/invalido o error TCP; conexion cerrada.\n");
        if (message) { xor_clear(message, len); free(message); }
        close(fd);
    }
    close(server); xor_clear(&key, 1);
    return 1;
}
