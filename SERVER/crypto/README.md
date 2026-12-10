# GutsNet Crypto Lab

F02 aporta la biblioteca y el adaptador Python con XOR habilitado.
F03 implementa GNC1 y Echo TCP local. La entrega usa un transporte LAN
separado para el protocolo grupal. Las pruebas de F03 conservan su contrato.

## Ubicaciones y compilacion

- `C0DE/sockets/inc/crypto_lab.h` y `src/crypto/crypto_lab.c` (dentro de
  `C0DE/sockets`), API C y registro nativo.
- `C0DE/sockets/out/libgutsnet_crypto.so`, biblioteca de desarrollo.
- `SERVER/crypto/crypto_lab/native.py`, adaptador de la ABI con `ctypes`.
  `ciphers.py` ofrece nombres publicos y consulta la disponibilidad en C.
- `C0DE/sockets/tests/test_crypto_lab.c` y `SERVER/crypto/tests/`, pruebas.
- `SERVER/crypto/crypto_lab/frames.py` codifica GNC1 y lee tramas completas.
  `echo.py` implementa ambos extremos TCP, las claves y la telemetria.
- `lan.py` implementa el protocolo grupal y `websocket.py` los controles del
  propietario. `__main__.py` inicia los listeners.
- `apache/` y `gutsnet-crypto.service` contienen la integracion de despliegue.
  El frontend Catppuccin Mocha vive en `C0DE/web/public/crypto/index.html`,
  con CSS y JS propios en `C0DE/web/public/assets/`.

Desde la raiz del repositorio:

```sh
make -C C0DE/sockets crypto-lab
make -C C0DE/sockets test-crypto-lab
make -C C0DE/sockets test
```

El laboratorio usa el compilador C y Python 3.11 o posterior con su biblioteca
estandar.

## API y registro

Operaciones `seal(key, nonce, header, plaintext) -> (ciphertext, tag)` y
`open(key, nonce, header, ciphertext, tag) -> plaintext` con seleccion
explicita del algoritmo. La ABI acepta punteros y longitudes, datos de
1 a 4096 bytes y un encabezado opaco de exactamente 20 bytes. El llamador
posee el almacenamiento, las entradas y salidas ocupan regiones disjuntas
y la salida de datos tiene la misma longitud que la entrada. El llamador
puede pasar NULL para campos de longitud cero. Para algoritmos sin etiqueta,
la capacidad de la etiqueta en `seal` y su longitud en `open` deben ser cero.
Las comprobaciones de C validan lo que describe el llamador. La validez
del almacenamiento declarado sigue siendo responsabilidad del llamador.

`crypto_lab_get_info` devuelve tamanos y disponibilidad. Los estados de la ABI
son `OK=0`, `UNSUPPORTED=1`, `INVALID_ARGUMENT=2`, `INVALID_LENGTH=3`,
`INVALID_KEY=4`, `BUFFER_TOO_SMALL=5` y `AUTH_FAILED=6`. Las salidas se
conservan ante errores. En Python, los datos son `bytes` y `CryptoLabError.status`
expone el estado. `NativeLibrary` acepta una ruta local a la biblioteca y usa
el binario de desarrollo del repositorio por defecto.

| ID | Nombre WebSocket | Clave por sentido | Nonce | Tag | Estado F03 |
| --- | --- | --- | --- | --- | --- |
| 1 | `xor` | 1 B no nulo | 0 B | 0 B | Habilitado |
| 2 | `chacha20-hmac-sha256` | 32 B ChaCha20 + 32 B HMAC | 12 B | 32 B | Reservado |
| 3 | `aes-128-ctr` | 16 B | 12 B | 0 B | Reservado |
| 4 | `aes-128-gcm` | 16 B | 12 B | 16 B | Reservado |

XOR y CTR son didacticos y carecen de autenticacion. XOR reutiliza `xor_apply`.
ChaCha20 se implementara en C conforme a RFC 8439 sin bibliotecas
criptograficas externas, con HMAC-SHA256 mediante la biblioteca estandar
de Python. CTR reutilizara el bloque AES-128 existente, con bloque inicial
`nonce || uint32_be(1)` e incremento en los ultimos 32 bits. El adaptador
GCM reutilizara la implementacion existente, evitando refactorizaciones
innecesarias.

El servicio Echo genera claves efimeras independientes por algoritmo y
direccion al iniciar. Para los futuros modos con nonce, se usara `prefijo de 4 B || ID de 8 B`; el
contador de intercambio no se recicla bajo las mismas claves. ChaCha20
autentica encabezado, nonce y ciphertext con HMAC antes de descifrar. GCM
usa el encabezado como AAD y verifica la etiqueta antes de entregar texto.

## Transporte GNC1 y Echo

Encabezado de 20 B: magic `GNC1` (4 B), version 1 (1 B), algoritmo (1 B),
tipo (1 B, 1 solicitud o 2 respuesta), reservado cero (1 B), ID de intercambio
(8 B) y longitud de ciphertext (4 B). Los enteros usan orden de red.
El cuerpo es nonce, ciphertext y etiqueta, con tamanos segun la tabla.
Se valida la cabecera antes de leer el cuerpo. Los IDs validos van de 1 a
2^64-1. Cada conexion procesa una solicitud y una respuesta con el mismo ID,
modo y longitud. Las lecturas completan por separado cabecera y cuerpo. Ante
EOF prematuro o una trama fuera de contrato se cierra la conexion.

Backend cifra con clave de ida y envia por TCP local. Echo verifica cuando
aplica, descifra y cifra esos mismos bytes con la clave de vuelta. El
backend valida la respuesta y, cuando aplica, verifica antes de descifrar.
Los dos sentidos usan el mismo formato GNC1. El protocolo prescinde de
UTM-TLS y X25519.

`EchoLab(registry, port=7444, timeout=2.0, max_connections=8)` es un contexto
asincrono que aloja ambos extremos en el mismo proceso y solo escucha en
`127.0.0.1`. Las pruebas usan `port=0` para un puerto asignado por el sistema.
`await lab.exchange("xor", message_bytes)` devuelve los bytes recuperados y
telemetria. El plazo se aplica al intercambio completo del cliente y se
aplica por separado desde la aceptacion del lado servidor. Se limita el
numero de clientes y de conexiones aceptadas, y las excedentes se cierran.

Se asigna un ID creciente antes de cada intento, incluso si el intento falla.
El Echo acepta una sola solicitud por ID pendiente y la asocia al socket
cliente de ese intercambio. Al agotar el espacio de IDs se rechazan nuevos
envios. Las claves solo residen en este proceso, con una distinta para ida
y vuelta. XOR sigue careciendo de autenticacion.

Cada registro de telemetria incluye `header_hex`, `nonce_hex`,
`ciphertext_hex`, `tag_hex`, tamanos parciales y totales, `auth` y tiempos
`seal_ns` y `open_ns` medidos en los extremos que realizan cada operacion.
`tcp_round_trip_ns` cuenta desde el envio hasta completar la lectura de la
respuesta e incluye el procesamiento del Echo remoto. `total_ns` mide el
intercambio completo. Los tiempos usan el reloj monotono. La telemetria
excluye claves y el texto recuperado se devuelve como campo separado.

Las pruebas de Echo se ejecutan con `test-crypto-lab`. Usan conexiones TCP en
loopback para verificar el recorrido, UTF-8 y datos binarios, limites de
tamano, fragmentacion, EOF, tramas invalidas, plazos y concurrencia.

## Entrega LAN y controles web

Cada extremo cifra y descifra con su clave local. En TCP viaja una linea
de hexadecimal ASCII de longitud par, sin espacios, seguida de LF. Se
aceptan mayusculas y minusculas; la salida usa minusculas. El contenido
cifrado admite 1 a 4096 bytes. El origen TCP lo asigna el sistema. El RX
retorna una linea por la misma conexion al pulsar **Volver a cifrar y
retornar Echo**. El texto de TX se codifica en UTF-8. RX y Echo conservan
bytes binarios y los muestran en hexadecimal, con texto si el UTF-8 es
valido. Un error UTF-8 indica que los bytes recuperados no representan
texto UTF-8; una clave incorrecta tambien puede producir texto legible.

El unico modo LAN habilitado es XOR con una clave local de un byte
no nulo, configurada en cada equipo. El protocolo grupal no define
campos para nonce, etiqueta o errores. GNC1 conserva su formato y sus
pruebas locales independientes. Los modos que requieren campos adicionales
estan deshabilitados en la interfaz y el servidor.

Con XOR y una misma clave local para entrada y retorno, en B se cumple
`(C XOR K_B) XOR K_B = C`. Si A y B tienen claves diferentes, B no suele
leer el texto original y aun asi A puede recuperarlo al recibir el Echo.
Esto demuestra que se retornaron los bytes, no que B entendio el contenido
ni que el par o la trama sean autenticos. XOR es un modo didactico.

Apache termina HTTPS y hace proxy de `/ws-crypto` al WebSocket en
`127.0.0.1:8766`. La primera accion WebSocket autentica al propietario con
un token independiente de la clave XOR. Se aceptan solo los origenes HTTPS
configurados. TX, RX, Echo, historial y CSV requieren esa sesion. El puerto
TCP se enlaza a una IPv4 explicita. La lista de redes o peers IP permitidos
aplica a TX y RX y el sistema operativo selecciona el puerto origen.

El proceso mantiene hasta 8 conexiones por sentido, 4 sesiones WebSocket
y 32 eventos de historial en memoria. El plazo de lectura/escritura TCP es
de 5 segundos y el plazo de espera del Echo es de 60 segundos. Un reinicio
borra el historial. CSV agrega fecha UTC, origen, destino, modo, estado,
cifrados y texto/hex recuperados. Los campos de texto que se parecen a
formulas de hojas de calculo se protegen y el hexadecimal conserva los
bytes. Las claves y los tokens quedan fuera de la telemetria y del CSV.

## Despliegue y reversion en Ubuntu

Ejecutar desde la raiz de la copia que contiene los cambios locales de
`feat/crypto-lab`. Esa copia debe estar presente en el servidor. Clonar o
cambiar de rama por si solo no transfiere archivos sin commit. Se requiere
el vhost HTTPS de GutsNet ya operativo, Python 3.11+, GCC, Make y
`python3-venv`. Instalar con APT solo los paquetes faltantes.

### 1. Compilar e instalar la biblioteca y el backend

```sh
make -C C0DE/sockets crypto-lab
sudo install -d -m 0755 /opt/gutsnet-crypto/crypto_lab
sudo install -m 0644 C0DE/sockets/out/libgutsnet_crypto.so /opt/gutsnet-crypto/
sudo install -m 0644 SERVER/crypto/crypto_lab/*.py /opt/gutsnet-crypto/crypto_lab/
```

### 2. Instalar las dependencias Python

```sh
sudo /usr/bin/python3 -m venv /opt/gutsnet-crypto/.venv
sudo /opt/gutsnet-crypto/.venv/bin/pip install -r SERVER/crypto/requirements.txt
```

### 3. Configurar este equipo

Usar `ip -4 -br addr` para identificar la IPv4 real de la LAN y
`sudo ss -ltnp` para verificar que 8766 y el puerto RX elegido estan libres.
Si el RX propuesto (7444) esta ocupado, elegir otro y comunicarlo. El WS
usa 8766 en loopback y el proxy apunta a ese mismo puerto.

```sh
sudo mkdir -p /etc/gutsnet
sudo touch /etc/gutsnet/crypto.env
sudo chmod 0600 /etc/gutsnet/crypto.env
openssl rand -hex 32
sudoedit /etc/gutsnet/crypto.env
```

Ejemplo para el equipo A. Sustituir la IP, los peers, el token generado y
la clave local. Usar el origen HTTPS exacto del navegador, sin barra final.
El certificado debe ser valido para ese nombre y de confianza en el navegador.

```text
GUTSNET_RX_IP=192.168.1.25
GUTSNET_RX_PORT=7444
GUTSNET_PEERS="192.168.1.26/32 192.168.1.27/32"
GUTSNET_WEB_ORIGINS="https://gutsnet.test"
GUTSNET_OWNER_TOKEN=REEMPLAZAR_POR_TOKEN_ALEATORIO
GUTSNET_XOR_KEY_HEX=2a
```

En B, configurar su IPv4, incluir la IP de A entre los peers y usar su
propio token y su propia clave XOR de dos digitos hex, distinta de `00`.
`GUTSNET_PEERS` restringe origenes RX y destinos TX. Cada navegador abre
la web de su propio servidor GutsNet.

### 4. Publicar solo la ruta del laboratorio

```sh
sudo install -d -m 0755 /var/www/gutsnet/public/crypto
sudo install -m 0644 C0DE/web/public/crypto/index.html /var/www/gutsnet/public/crypto/
sudo install -m 0644 C0DE/web/public/assets/css/crypto.css /var/www/gutsnet/public/assets/css/
sudo install -m 0644 C0DE/web/public/assets/js/crypto.js /var/www/gutsnet/public/assets/js/
```

La ruta directa queda disponible. El enlace desde la portada es opcional.
Para publicarlo por el flujo habitual, revisar `make preview` antes de
`make deploy`, que sincroniza el sitio completo.

### 5. Instalar los fragmentos Apache y la unidad systemd

```sh
sudo install -m 0644 SERVER/crypto/apache/crypto-http.conf SERVER/crypto/apache/crypto-https.conf /etc/gutsnet/
sudo install -m 0644 SERVER/crypto/gutsnet-crypto.service /etc/systemd/system/
sudo a2enmod proxy proxy_http proxy_wstunnel headers alias
sudo apache2ctl -S
```

En los vhosts **activos** que indique `apache2ctl -S`, verificar que exista
la linea correspondiente dentro de cada `VirtualHost`. Si falta, agregarla
una sola vez con `sudoedit`, conservando el resto de la configuracion:

- HTTP (80): `IncludeOptional /etc/gutsnet/crypto-http.conf`
- HTTPS (443): `IncludeOptional /etc/gutsnet/crypto-https.conf`

El redirect HTTP apunta a `https://gutsnet.test/crypto/`. Si el servicio usa
otro nombre HTTPS, ajustar ese destino y el origen del paso 3. Conservar el
certificado y vhost HTTPS existentes. El WebSocket publico usa
`wss://gutsnet.test/ws-crypto` a traves del proxy. Confirmar con
`sudo apache2ctl configtest` antes de recargar.

### 6. Abrir solo RX en el firewall activo

Si el host ya usa UFW, registrar las reglas previas y agregar una regla
por companero que aun no tenga acceso. Ejemplo para A:

```sh
sudo ufw status numbered
sudo ufw allow proto tcp from 192.168.1.26 to 192.168.1.25 port 7444
sudo ufw status numbered
```

Ajustar ambas IP y el puerto a los valores reales, y repetir para los demas
peers. Conservar la politica actual si se usa otro firewall y aplicar la
regla equivalente ahi. HTTPS usa el acceso existente por 443. El puerto 8766
queda en loopback y no requiere una regla LAN.

### 7. Arrancar, verificar y diagnosticar

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now gutsnet-crypto.service
sudo apache2ctl configtest && sudo systemctl reload apache2
systemctl status gutsnet-crypto.service --no-pager
sudo ss -ltnp
curl -sSI http://gutsnet.test/crypto/
curl -fsSI https://gutsnet.test/crypto/
sudo journalctl -u gutsnet-crypto.service -n 50 --no-pager
sudo tail -n 50 /var/log/apache2/gutsnet_ssl_error.log
```

Esperar RX en la IPv4 y el puerto elegidos, WS en `127.0.0.1:8766`,
HTTP 302 y HTTPS 200. Iniciar sesion en el navegador y confirmar
`101 Switching Protocols` para `/ws-crypto` en Red > WS. Un 404 indica
que falta revisar el vhost o el proxy. Un 502 indica que se debe revisar
el listener y el journal. Ante 403 revisar el origen exacto. Ante cierre
WebSocket 1008 revisar el token. Tras modificar `crypto.env`, ejecutar
`sudo systemctl restart gutsnet-crypto.service`.

### 8. Probar con dos computadoras y Wireshark

1. Abrir `/crypto/` por HTTPS en ambos servidores e iniciar sesion.
2. En Wireshark capturar la interfaz LAN de A o B. Para RX 7444 usar
   `tcp.port == 7444 && ip.addr == 192.168.1.25 && ip.addr == 192.168.1.26`,
   ajustando a las IP y puerto reales.
3. En A transmitir `Gustavo - Mexico` a la IP y puerto RX de B. En B ver
   el ciphertext, revisar los bytes recuperados y pulsar **Volver a cifrar
   y retornar Echo** en menos de 60 segundos. En A verificar el mensaje
   recuperado y exportar el CSV.
4. En Wireshark seguir el flujo TCP. Debe mostrar una linea ASCII
   hexadecimal terminada en LF en cada sentido, en la misma conexion.
   El resultado de B puede ser UTF-8 invalido con claves distintas. Los
   bytes se conservan en hexadecimal y A puede recuperar su mensaje.

### 9. Revertir solo el laboratorio

```sh
sudo systemctl disable --now gutsnet-crypto.service
sudo mv /etc/gutsnet/crypto-http.conf /etc/gutsnet/crypto-http.conf.disabled
sudo mv /etc/gutsnet/crypto-https.conf /etc/gutsnet/crypto-https.conf.disabled
sudo apache2ctl configtest && sudo systemctl reload apache2
sudo rm -f /var/www/gutsnet/public/crypto/index.html /var/www/gutsnet/public/assets/css/crypto.css /var/www/gutsnet/public/assets/js/crypto.js
sudo rmdir /var/www/gutsnet/public/crypto
```

Eliminar solo las reglas de firewall agregadas en el paso 6. Con UFW,
usar `sudo ufw status numbered` y `sudo ufw delete NUMERO`, consultando
la numeracion despues de cada borrado. Los `IncludeOptional` pueden
permanecer sin sus fragmentos. Si se publico el enlace de portada, retirar
solo ese enlace de la portada activa. Conservar Apache, sus modulos
compartidos y los demas servicios. La unidad queda deshabilitada y la
configuracion local queda disponible para una reactivacion.

## Pruebas de la entrega

`make -C C0DE/sockets test-crypto-lan` usa el entorno Python con
`websockets==16.0`. Prueba dos nodos en direcciones IPv4 distintas de
loopback con claves independientes, acceso WebSocket autorizado, protocolo
TCP y Echo sobre la misma conexion, UTF-8, bytes binarios, limites,
fragmentacion, errores y CSV. `make -C C0DE/sockets test` cubre la
regresion de los sockets existentes, la biblioteca C y el Echo GNC1.
