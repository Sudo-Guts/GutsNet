/* GutsNet - Academic XOR Echo client. Binary input from stdin.
 * XOR is not authenticated encryption; it only demonstrates reversibility. */
#include "echo_xor.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "Uso: %s host [puerto=7443] < mensaje\n", argv[0]);
        return 1;
    }
    uint8_t key = 0, *original = NULL, *cipher = NULL, *reply = NULL;
    size_t len = 0, reply_len = 0;
    int fd = -1, result = 1;
    if (xor_load_key(&key) < 0) {
        fprintf(stderr, "Clave XOR invalida: configure GUTSNET_XOR_KEY (archivo privado de 1 byte no nulo).\n");
        goto done;
    }
    original = malloc(ECHO_XOR_MAX+1);
    cipher = malloc(ECHO_XOR_MAX+1);
    if (!original || !cipher) goto done;

    /* 1. Receive the user's binary message, bounded before any transmission. */
    len = fread(original, 1, ECHO_XOR_MAX+1, stdin);
    if (ferror(stdin) || len > ECHO_XOR_MAX) {
        fprintf(stderr, "Mensaje invalido o mayor a 1 MiB.\n"); goto done;
    }
    xor_show("CLIENTE", "1. Mensaje original", original, len, 0);

    /* 2. ENCRYPT HERE: ciphertext[i] = original[i] XOR key. */
    fprintf(stderr, "[CLIENTE] 2. Cifrando: C[i] = P[i] XOR K\n");
    xor_apply(cipher, original, len, key);
    xor_show("CLIENTE", "Mensaje cifrado (hex)", cipher, len, 1);

    /* 3. Only ciphertext and the public frame header travel over TCP. */
    fd = xor_connect(argv[1], argc == 3 ? argv[2] : "7443");
    if (fd < 0) { fprintf(stderr, "No se pudo conectar al servidor XOR.\n"); goto done; }
    if (xor_send_frame(fd, cipher, len) < 0) goto done;
    fprintf(stderr, "[CLIENTE] 3. Mensaje cifrado enviado; esperando respuesta.\n");
    if (xor_receive_frame(fd, &reply, &reply_len) != 1) goto done;
    xor_show("CLIENTE", "4. Respuesta cifrada recibida (hex)", reply, reply_len, 1);

    /* 5. DECRYPT HERE: applying the same XOR restores the original bytes.
     * There is NO tag verification, integrity or peer authentication in XOR. */
    fprintf(stderr, "[CLIENTE] 5. Descifrando: P[i] = C[i] XOR K (sin autenticacion)\n");
    xor_apply(reply, reply, reply_len, key);
    xor_show("CLIENTE", "Mensaje descifrado", reply, reply_len, 0);
    if (reply_len != len || memcmp(original, reply, len)) {
        fprintf(stderr, "El eco no coincide con el mensaje original.\n"); goto done;
    }
    if (fwrite(reply, 1, reply_len, stdout) != reply_len || fflush(stdout)) goto done;
    result = 0;
done:
    if (result) fprintf(stderr, "Echo XOR: intercambio fallido.\n");
    if (fd >= 0) close(fd);
    if (original) { xor_clear(original, ECHO_XOR_MAX+1); free(original); }
    if (cipher) { xor_clear(cipher, ECHO_XOR_MAX+1); free(cipher); }
    if (reply) { xor_clear(reply, reply_len); free(reply); }
    xor_clear(&key, sizeof(key));
    return result;
}
