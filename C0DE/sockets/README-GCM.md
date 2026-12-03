# Echo TCP con AES-128-GCM (academico)

Variante independiente en TCP 7443, sin dependencias criptograficas externas.
Echo original en puerto 7, UDP y Daytime conservan sus fuentes y protocolos.
No instala servicios ni modifica Apache, HTTPS o la configuracion del sistema.
Esta implementacion no sustituye TLS ni es una biblioteca apta para produccion.

## Compilar y probar

Desde `C0DE/sockets/`, en Linux con GCC, Make y Python 3:

```sh
make all
make test
make help
# Compilacion estricta desde cero:
make clean
make all test CFLAGS='-std=c11 -O2 -Wall -Wextra -Wpedantic -Werror -Iinc'
```

`make echo-gcm` compila solamente los dos ejecutables cifrados.
`make test-gcm` ejecuta las pruebas criptograficas y la integracion cifrada.
`make test` incluye tambien las pruebas existentes de clientes Echo/Daytime.
Las pruebas son locales, sin privilegios y sin Internet. Los vectores incluidos
son datos publicos de prueba, nunca claves de despliegue.

## Claves y registro de nonces

Cada par de peers comparte un archivo binario de **32 bytes**:
bytes 0..15 = clave cliente -> servidor; bytes 16..31 = servidor -> cliente.
Se rechazan claves iguales, archivos de longitud distinta y enlaces simbolicos.
Ambos archivos deben ser regulares, pertenecer al usuario efectivo, tener un
solo enlace y permisos sin acceso para grupo u otros (por ejemplo, 0600).
Sus directorios tambien deben ser privados, para impedir reemplazos del estado.
Los argumentos contienen host/puerto; las variables contienen rutas, no claves.

Crear una configuracion **nueva**, fuera del repositorio, una sola vez:

```sh
python3 - <<'PY'
from pathlib import Path
import os
p = Path.home()/'.config/gutsnet-echo'
p.mkdir(mode=0o700, parents=True, exist_ok=True)
p.chmod(0o700)
for name, data in [('keys.bin', os.getrandom(32)), ('nonces.bin', b'')]:
    fd = os.open(p/name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        raise
fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY)
os.fsync(fd)
os.close(fd)
PY
export GUTSNET_KEYS="$HOME/.config/gutsnet-echo/keys.bin"
export GUTSNET_NONCE_STATE="$HOME/.config/gutsnet-echo/nonces.bin"
```

El modo exclusivo evita sobrescribir claves o historial existentes. Si la
creacion queda incompleta, revisar los archivos antes de continuar. Distribuir
las claves mediante un canal seguro externo; el protocolo no negocia claves.
En otra terminal configurar las mismas variables para la prueba local:

```sh
out/echo_gcm_server                 # 0.0.0.0:7443
# Otra terminal, con las variables configuradas:
printf 'Hola desde GutsNet' | out/echo_gcm_client 127.0.0.1
# Puerto opcional, entrada/salida binaria, sin salto de linea agregado:
out/echo_gcm_server 17443
out/echo_gcm_client 127.0.0.1 17443 < mensaje.bin > respuesta.bin
```

En equipos distintos, cada emisor puede tener su propio historial porque las
direcciones usan claves diferentes. **Todos los emisores que usen la misma
clave direccional deben compartir un unico historial coherente**. No copiar una
misma clave a varias instalaciones emisoras con historiales independientes.
Para multiples clientes independientes, provisionar pares de claves distintos
con sus instancias correspondientes. No se proporciona coordinacion distribuida.

## Modo didactico: etapas en ambas terminales

Los `main` de cliente y servidor comentan cada paso. Para ver el procedimiento
al ejecutar los programas, habilitar `GUTSNET_TRACE=1` en ambas terminales.
Con las rutas de claves/estado ya configuradas y las claves existentes intactas:

```sh
# Terminal 1: dejar el servidor activo.
GUTSNET_TRACE=1 out/echo_gcm_server

# Terminal 2: ejecutar mientras el servidor escucha.
printf 'Hola desde GutsNet' | GUTSNET_TRACE=1 out/echo_gcm_client 127.0.0.1
printf '\n'
```

Las etapas se escriben en **stderr**; **stdout** del cliente conserva solamente
el mensaje autenticado, sin modificar archivos binarios ni el protocolo TCP.
Sin la variable, o con valor distinto de `1`, se conserva el modo silencioso.
Para volver al modo normal, reiniciar el servidor sin la variable y ejecutar
el cliente sin ella (si se exporto globalmente, usar `unset GUTSNET_TRACE`).

Cliente: cargar claves externas, leer mensaje, cifrar y enviar con C->S,
recibir/verificar/descifrar con S->C, comprobar el eco y mostrar el original.
Servidor: recibir/verificar/descifrar con C->S, procesar Echo sobre bytes
autenticados, cifrar con S->C y un nonce nuevo, enviar y limpiar el buffer.

El detalle de `echo_frame.c` muestra nonce, AAD, ciphertext (maximo 32 bytes
en hexadecimal) y tag. Explica expansion AES, CTR y GHASH a nivel de etapas;
no vuelca las rondas internas de AES ni imprime claves, subclaves o texto plano.
Los campos recibidos se identifican como no autenticados hasta comprobar el
tag. Si falla, no aparece una etapa de descifrado exitoso y no se entrega texto.
El nonce y el tag mostrados permiten comparar la terminal con Wireshark.
Las trazas usan el contexto compartido del protocolo sin duplicar criptografia
en los `main`.

## Arquitectura criptografica

- `aes128`: expansion de 176 bytes, 10 rondas, SubBytes, ShiftRows,
  MixColumns y AddRoundKey. Estado por columnas. S-box calculada mediante
  inversion en GF(2^8) y transformacion afin, sin tablas indexadas por secretos.
- `gcm`: AES-CTR para ambas direcciones; contador inicial `nonce || 00000001`,
  incremento de los 32 bits finales antes de cada bloque de texto. GHASH
  multiplica en GF(2^128) y autentica AAD, ciphertext y longitudes en bits.
  No necesita transformaciones inversas AES. Limita el texto a `(2^32-2)*16`
  bytes y comprueba desbordamiento de la longitud AAD.
- La verificacion recorre los 16 bytes del tag sin salida anticipada. Se
  autentica el ciphertext antes de ejecutar CTR de descifrado. En fallo, la
  API no escribe en el buffer de salida; el protocolo no entrega texto plano.
- `secure_random`: `getrandom()` con reintento de EINTR; claves externas y
  reserva persistente de nonces. Sin fallback a fuentes inseguras.
- `echo_frame`: lectura/escritura completa, EINTR, EOF limpio frente a
  truncamiento, limite antes de reservar memoria, timeout de E/S de 5 segundos.
- Cliente/servidor comparten estos modulos. Buffers y claves se limpian con
  escrituras volatiles al terminar su uso normal; no se garantiza el borrado de
  copias del compilador, registros, swap o memoria tras terminacion abrupta.

### Nonces: persistencia y limites

El nonce aleatorio tiene 96 bits. Sin historial, tras q usos de una clave, la
probabilidad aproximada de alguna colision es `q*(q-1)/2^97`; para q=65536 es
aproximadamente `2^-65`. No equivale a una garantia de unicidad.

Por ello, antes de enviar, el emisor bloquea el archivo con `flock(LOCK_EX)`,
genera un nonce y busca coincidencias para la misma clave. Si existe, vuelve a
generarlo (hasta 16 intentos). Agrega un registro de 28 bytes y ejecuta `fsync`
**antes de usar el nonce**. El registro contiene un identificador de clave
`AES_K(0^128)` de 16 bytes y el nonce de 12 bytes. No contiene la clave.
Los identificadores son informacion sensible para correlacion y deben protegerse.
Las claves independientes con identificadores coincidentes se tratan de forma
conservadora como una misma clave para la busqueda de repeticiones.

El archivo admite como maximo 65536 reservas totales (incluye ambas direcciones
si comparten archivo). La busqueda es lineal. Al agotarse, se deben generar
**dos claves nuevas y un historial nuevo**. El estado ausente, mal formado,
ilegible o sin permisos adecuados causa rechazo; nunca se recrea automaticamente.
Una reserva consumida sin enviar permanece consumida. Un registro parcial tras
un fallo causa rechazo, sin truncar ni reparar automaticamente.

La unicidad se mantiene con reinicios y procesos concurrentes siempre que se
conserve el historial completo y el filesystem cumpla `flock`/`fsync`. No borrar,
truncar, reemplazar, restaurar respaldos antiguos ni clonar el historial con las
mismas claves. Ante perdida/rollback del historial, **rotar las dos claves**.
No se detecta restauracion maliciosa de un historial valido, ni se garantizan
semanticas de almacenamiento en NFS o hardware que incumpla sincronizacion.

## Protocolo binario version 1

Una solicitud y una respuesta por conexion. Todos los enteros de varios bytes
se codifican en orden de red (big endian). No hay padding.

| Offset | Bytes | Contenido |
| --- | --- | --- |
| 0 | 4 | Magic ASCII `GNE1` |
| 4 | 1 | Version: 1 |
| 5 | 1 | Direccion: 0 solicitud, 1 respuesta |
| 6 | 2 | Reservado: ambos cero |
| 8 | 4 | Longitud N del ciphertext, 0..1048576 |
| 12 | 12 | Nonce de 96 bits |
| 24 | N | Ciphertext |
| 24+N | 16 | Tag de 128 bits |

Los 24 bytes del encabezado completo son AAD, incluido el nonce. No se devuelve
respuesta a estructuras o etiquetas invalidas. El servidor descifra una
solicitud autenticada y devuelve los mismos bytes cifrados con la otra clave y
un nonce nuevo. El cliente verifica tambien longitud y contenido del eco antes
de imprimir. La entrada se lee hasta EOF, incluidos ceros y mensajes vacios.
Bytes adicionales despues del unico frame no forman una segunda solicitud.

## Pruebas y fuentes

- AES: ejemplo de FIPS 197, clave `000102...0f`, bloque `001122...ff`,
  resultado `69c4e0d86a7b0430d8cdb78070b4c55a`.
- GCM: 150 vectores oficiales CAVP para SP 800-38D. Primeros tres `Count`
  por grupo compatible (AES-128, IV 96, tag 128), tanto encrypt como decrypt,
  incluidos `FAIL`. Fuente y SHA256 del ZIP en `tests/nist_gcm_vectors.h`.
- Longitudes 0..257, buffers in-place, AAD, claves/nonce/tags/ciphertext
  alterados, salida intacta ante errores y parametros invalidos.
- Integracion: binarios reales, vacio/16 bytes/multibloque/1 MiB, fragmentacion
  en ambas direcciones, corrupcion del encabezado/nonce/tag/ciphertext,
  EOF/truncamiento, limites, permisos, procesos concurrentes y reinicio real del
  servidor. Socketpair con buffer de envio reducido y SIGALRM verifica
  transferencias parciales, reintento de EINTR y EOF limpio.
- Diez pruebas existentes de clientes, mas regresion de los cuatro servidores
  originales ejecutados en puertos temporales sin privilegios.

Referencias primarias:
- https://csrc.nist.gov/pubs/fips/197/final
- https://csrc.nist.gov/pubs/sp/800/38/d/final
- https://csrc.nist.gov/Projects/cryptographic-algorithm-validation-program/cavp-testing-block-cipher-modes

## Limitaciones

Implementacion academica sin auditoria criptografica ni certificacion CAVP.
La comparacion de tags tiene recorrido fijo; esto no certifica tiempo constante
de todo el programa ni resistencia a canales laterales del compilador/CPU.
No ofrece autenticacion por certificados, negociacion, forward secrecy,
anti-replay, defensa robusta ante DoS ni coordinacion distribuida de nonces.
Las respuestas antiguas autenticadas para un mismo mensaje pueden reproducirse.
El servidor atiende conexiones secuencialmente; un peer lento puede demorarlo.
El timeout es por operacion de E/S, no un plazo total de conexion. La resolucion
DNS/conexion inicial no tiene un plazo global propio. Usar solamente en un
entorno controlado de estudio. No habilitarlo automaticamente en systemd.

## Verificacion realizada (2026-12-02)

`make clean` seguido de `make all test` con `-std=c11 -O2 -Wall -Wextra
-Wpedantic -Werror -Iinc`: compilacion sin advertencias, vector AES FIPS 197,
150 casos NIST GCM, longitudes 0..257 con ataques, prueba de transporte con
EINTR, ocho pruebas de integracion y diez pruebas existentes: todos aprobados.

Prueba C adicional con `-fsanitize=address,undefined -fno-omit-frame-pointer`:
aprobada con `ASAN_OPTIONS=detect_leaks=0`. LeakSanitizer no puede ejecutarse
bajo el mecanismo ptrace del entorno de trabajo; no se afirma una verificacion
con LeakSanitizer. No se comprobaron servicios de sistema desplegados, cortes
fisicos de energia ni coordinacion de nonces entre equipos distintos.
