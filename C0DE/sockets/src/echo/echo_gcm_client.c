/* Independent academic encrypted Echo client. Binary message from stdin. */
#include "echo_frame.h"
#include "secure_random.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* Enable the educational trace with GUTSNET_TRACE=1.
 * Each numbered stage below maps to the live terminal trace.
 * AES/CTR/GHASH remain shared modules; secret keys are never printed. */
int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "Uso: %s host [puerto=7443] < mensaje\n", argv[0]);
        return 1;
    }
    uint8_t keys[32] = {0};
    uint8_t *input = malloc(ECHO_GCM_MAX+1), *reply = NULL;
    size_t n = 0, rn = 0;
    int fd = -1, rc = 1;

    /* 1. External keys: first half C->S, second half S->C. */
    if (!input || load_echo_keys(keys) < 0) goto done;
    echo_trace_step("CLIENTE", "1. Dos claves direccionales externas cargadas (no se muestran).");

    /* 2. Read binary input through EOF, with the protocol's size limit. */
    n = fread(input, 1, ECHO_GCM_MAX+1, stdin);
    if (ferror(stdin) || n > ECHO_GCM_MAX) goto done;
    echo_trace_step("CLIENTE", "2. Mensaje leido desde stdin y longitud validada.");
    fd = echo_connect(argv[1], argc == 3 ? argv[2] : "7443");
    if (fd < 0) {
        echo_trace_step("CLIENTE", "ERROR: no se pudo conectar al servidor TCP.");
        goto done;
    }

    /* 3. echo_send reserves a fresh nonce, constructs the authenticated AAD,
     * calls gcm_encrypt (AES-CTR + GHASH), then sends the complete frame. */
    echo_trace_step("CLIENTE", "3. Cifrar y enviar solicitud con la clave cliente->servidor.");
    if (echo_send(fd, keys, 0, input, n) < 0) goto done;

    /* 4. echo_receive validates framing and calls gcm_decrypt with S->C.
     * gcm_decrypt checks the tag BEFORE decrypting or returning plaintext. */
    echo_trace_step("CLIENTE", "4. Recibir, autenticar y descifrar respuesta con la clave servidor->cliente.");
    if (echo_receive(fd, keys+16, 1, &reply, &rn) != 1) goto done;

    /* 5. Even an authenticated reply must match this Echo request. */
    if (rn != n || memcmp(input, reply, n)) {
        echo_trace_step("CLIENTE", "ERROR: respuesta autenticada distinta al mensaje enviado.");
        goto done;
    }
    echo_trace_step("CLIENTE", "5. Eco autenticado coincide con el original; escribir texto en stdout.");
    if (fwrite(reply, 1, rn, stdout) != rn || fflush(stdout)) goto done;
    rc = 0;
done:
    if (rc) fprintf(stderr, "Echo GCM: configuracion, transporte o autenticacion fallida\n");
    if (fd >= 0) close(fd);
    if (input) { secure_clear(input, ECHO_GCM_MAX+1); free(input); }
    if (reply) { secure_clear(reply, rn); free(reply); }
    secure_clear(keys, sizeof(keys));
    echo_trace_step("CLIENTE", "6. Buffers y claves limpiados; fin del intercambio.");
    return rc;
}
