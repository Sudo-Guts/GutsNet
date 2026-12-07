# Echo TCP con XOR: practica didactica

Esta es la variante sencilla para mostrar el recorrido de cifrado y descifrado
en las terminales del cliente y del servidor. Implementada en C, sin bibliotecas
criptograficas. No cambia Echo TCP original (puerto 7), UDP, Daytime ni Apache.
La implementacion anterior AES-GCM permanece disponible como referencia.

XOR con una clave repetida de un byte es una demostracion reversible, **no un
metodo de proteccion real**. No tiene autenticacion, tag, nonce ni integridad.
No utiliza los archivos de claves AES ni su historial de nonces.

## Compilacion

Desde la raiz de GutsNet:

```sh
make -C C0DE/sockets echo-xor
make -C C0DE/sockets test-xor
# Todos los programas y todas las pruebas, incluidos los anteriores:
make -C C0DE/sockets all test
```

Ejecutables: `out/echo_xor_server` y `out/echo_xor_client`.
Puerto predeterminado TCP 7443; detener el servidor GCM que use ese puerto antes
de iniciar XOR. Alternativamente, indicar otro puerto en ambos ejecutables.

## Preparar una clave externa una sola vez

Ambos programas necesitan el mismo archivo binario de **un byte no nulo**.
Se toma su ruta de `GUTSNET_XOR_KEY`; nunca se recibe la clave por argumentos.
El archivo debe pertenecer al usuario efectivo, ser regular, tener un solo
enlace y carecer de permisos para grupo/otros. Se rechazan enlaces simbolicos,
longitudes distintas de uno y la clave cero (que dejaria todo sin transformar).

Este bloque crea una clave aleatoria fuera del repositorio sin sobrescribir
archivos existentes. No ejecutar otra vez si ya se preparo la clave:

```sh
python3 - <<'PY'
import os
from pathlib import Path
p = Path.home()/'.config/gutsnet-echo'
p.mkdir(mode=0o700, parents=True, exist_ok=True)
p.chmod(0o700)
key = b'\0'
while key == b'\0':
    key = os.getrandom(1)
fd = os.open(p/'xor.key', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'wb') as f:
    f.write(key)
    f.flush()
    os.fsync(f.fileno())
print('Clave XOR preparada. No se muestra su valor.')
PY
```

Si aparece `FileExistsError`, conservar el archivo existente. No borrar ni
modificar `keys.bin` o `nonces.bin` de la practica AES-GCM.
Para una prueba en equipos distintos, provisionar el mismo byte en ambos por
un medio externo. Esta clave solo tiene 255 valores posibles y se recupera
facilmente a partir de un byte conocido del mensaje y su ciphertext.

## Terminal 1: servidor

```sh
cd ~/GutsNet/C0DE/sockets
export GUTSNET_XOR_KEY="$HOME/.config/gutsnet-echo/xor.key"
out/echo_xor_server
```

Debe aparecer `Echo XOR listo` sin regresar al prompt. Dejarlo activo durante
la prueba. `Ctrl+C` lo detiene al finalizar.

## Terminal 2: cliente

```sh
cd ~/GutsNet/C0DE/sockets
export GUTSNET_XOR_KEY="$HOME/.config/gutsnet-echo/xor.key"
printf 'Hola desde GutsNet' | out/echo_xor_client 127.0.0.1
result=$?
printf '\nCodigo del cliente: %s\n' "$result"
```

Las variables deben configurarse en cada terminal. Las etapas se muestran de
forma predeterminada por stderr, sin necesitar `GUTSNET_TRACE`. stdout conserva
exclusivamente el eco binario para permitir redireccionarlo a un archivo.

Para usar un puerto alternativo, por ejemplo 17443:

```sh
# Terminal 1:
out/echo_xor_server 17443
# Terminal 2:
printf 'Hola' | out/echo_xor_client 127.0.0.1 17443
```

## Recorrido en los main

`src/echo/echo_xor_client.c`:

1. Lee el mensaje original de stdin y lo muestra.
2. Ejecuta `xor_apply(cipher, original, len, key)` y muestra ciphertext en hex.
3. Envia el frame binario y recibe la respuesta cifrada.
4. Muestra los bytes cifrados recibidos.
5. Ejecuta `xor_apply(reply, reply, reply_len, key)` para descifrar, muestra el
   mensaje recuperado y comprueba que coincide con el original.

`src/echo/echo_xor_server.c`:

1. Recibe y muestra el ciphertext en hexadecimal.
2. Ejecuta XOR para descifrar y muestra el texto recuperado.
3. Echo conserva los bytes del mensaje.
4. Ejecuta XOR otra vez para cifrar la respuesta y la muestra en hexadecimal.
5. Envia la respuesta y libera el buffer.

`src/crypto/xor.c` contiene la operacion compartida, igual en ambos sentidos:

```c
out[i] = in[i] ^ key;
```

La propiedad es `(P XOR K) XOR K = P`. Por ejemplo **solo de prueba**, usando
K=0x2A, el texto ASCII `Hola` (48 6F 6C 61) se transforma en `62 45 46 4B` y
la segunda aplicacion recupera `Hola`. La clave aleatoria creada arriba tendra
otro valor, asi que los bytes cifrados mostrados pueden ser diferentes.

Las claves no se imprimen. Para evitar secuencias de control en la terminal,
el texto muestra caracteres ASCII imprimibles y escapa los demas como `\xNN`;
tambien escapa comillas y barras. UTF-8 puede aparecer como bytes escapados.
Cada campo muestra hasta 128 bytes, con aviso si se recorto. Se cifra, envia y
descifra el mensaje **completo** aunque la visualizacion sea una muestra.

## Encuadre TCP y modulos

`echo_xor_common.c` comparte configuracion, sockets, framing y visualizacion
entre ambos programas. No enlaza AES, GCM o bibliotecas criptograficas.

| Offset | Bytes | Contenido |
| --- | --- | --- |
| 0 | 4 | Magic ASCII `GNX1` |
| 4 | 4 | Longitud N, big endian, de 0 a 1048576 |
| 8 | N | Ciphertext XOR |

Una solicitud y una respuesta por conexion. Se validan magic, longitud y
transferencias completas. Lectura/escritura TCP reintentan EINTR; distinguen
EOF limpio de truncamiento. Se usa MSG_NOSIGNAL y timeout por operacion de
5 segundos. El timeout no es un plazo total de conexion. El servidor atiende
secuencialmente y por defecto escucha en IPv4 0.0.0.0.

Wireshark: para 127.0.0.1 capturar en `lo`, filtro `tcp.port == 7443`, enviar
un mensaje nuevo y usar Seguir -> Flujo TCP -> Hex Dump. Los ocho bytes del
encabezado son visibles; despues siguen los bytes cifrados. TCP puede dividir
un frame entre varios segmentos.

## Limites de esta practica

- Repetir mensaje y clave repite el mismo ciphertext, incluida la respuesta.
- No detecta claves incorrectas, alteraciones, suplantacion ni replay.
- Un eco correcto **no prueba** que el servidor uso la misma clave: si el
  servidor descifra y recifra con una clave distinta, sus dos XOR se cancelan
  y el cliente aun recupera el original. El servidor habra mostrado un texto
  incorrecto. Esto se comprueba expresamente en una prueba automatizada.
- La comparacion de respuesta con el original solo comprueba esa igualdad;
  no autentica al servidor. La validacion del encabezado es estructural.
- Mostrar texto original y recuperado expone intencionalmente esos mensajes
  en las terminales de la demostracion. No usar informacion privada.
- El borrado volatil de buffers es una limpieza de memoria normal, no una
  garantia de eliminar todas las copias, registros, swap o archivos de log.

## Pruebas

`test_xor.c`: ejemplo Hola/0x2A, los 256 valores de byte con las 255 claves no
nulas, buffers in-place, vacio, limite, transferencias parciales, EINTR y EOF.

`test_xor.py`: ocho pruebas con procesos reales: recorrido de ambas terminales
y ciphertext capturado, vacio/binario/1 MiB/limite excedido, frames fragmentados,
EOF y estructuras invalidas, respuestas truncadas, configuracion de claves,
escape de caracteres de control y demostracion del limite de claves distintas.

El objetivo es comprender la operacion XOR y el transporte TCP. Para estudiar
cifrado autenticado real, consultar la variante anterior en README-GCM.md.
