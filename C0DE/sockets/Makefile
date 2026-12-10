# ============================================================
# GutsNet - Sockets (RFC 862 / RFC 867)
# ============================================================

CC       := gcc
CFLAGS   := -std=c11 -O2 -Wall -Wextra -Wpedantic -Iinc
SRC_ECHO := src/echo
SRC_DAYTIME := src/daytime
OUT      := out

# Destinos externos. Se pueden cambiar al invocar make, sin editar el codigo C.
ECHO_HOST       ?= tcpbin.com
ECHO_PORT       ?= 4242
MESSAGE         ?= Hola desde GutsNet
DAYTIME_HOST    ?= time.nist.gov
DAYTIME_PORT    ?= 13
SOCKET_TIMEOUT  ?= 10s
export ECHO_HOST ECHO_PORT MESSAGE DAYTIME_HOST DAYTIME_PORT SOCKET_TIMEOUT

.PHONY: all help echo-tcp echo-udp daytime daytime-tcp daytime-udp echo-remoto hora-remota test clean

all: echo-tcp echo-udp daytime echo-gcm echo-xor

help:
	@echo "  make crypto-lab / test-crypto-lab  Biblioteca y pruebas del laboratorio"
	@echo "  make test-crypto-lan              Pruebas TCP y WebSocket del laboratorio LAN"
	@echo "GutsNet - comandos desde C0DE/sockets (cd C0DE/sockets desde la raiz)"
	@echo ""
	@echo "  COMPILAR Y PROBAR"
	@echo "  make all         Compilar servicios originales y Echo cifrado"
	@echo "  make echo-xor    Compilar Echo XOR didactico con recorrido visible (7443)"
	@echo "  make test-xor    Probar XOR y su comunicacion TCP"
	@echo "  Guia XOR: README-XOR.md (no requiere claves ni estado GCM)"
	@echo "  make echo-gcm    Compilar Echo AES-128-GCM independiente (7443)"
	@echo "  make test-gcm    Probar criptografia y protocolo cifrado"
	@echo "  Guia cifrada: README-GCM.md"
	@echo "  make echo-tcp    Compilar cliente y servidor Echo TCP"
	@echo "  make echo-udp    Compilar cliente y servidor Echo UDP"
	@echo "  make daytime     Compilar clientes y servidores Daytime TCP/UDP"
	@echo "  make daytime-tcp Compilar cliente y servidor Daytime TCP"
	@echo "  make daytime-udp Compilar cliente y servidor Daytime UDP"
	@echo "  make test        Probar clientes con servidores temporales, sin Internet"
	@echo "  make clean       Eliminar ejecutables generados"
	@echo ""
	@echo "  CONSULTAR IP O NOMBRE DNS Y PUERTO"
	@echo "  Compila primero: make all"
	@echo '  out/echo_tcp_client <IP_o_host> <puerto> "<mensaje>"'
	@echo '  out/echo_udp_client <IP_o_host> <puerto> "<mensaje>"'
	@echo '  out/daytime_tcp_client <IP_o_host> <puerto>'
	@echo '  out/daytime_udp_client <IP_o_host> <puerto>'
	@echo "  Sustituye los argumentos entre < > por tus valores."
	@echo "  Echo devuelve tu mensaje; Daytime muestra la fecha y hora del servidor."
	@echo "  El destino debe ofrecer el servicio en el puerto y transporte elegidos."
	@echo ""
	@echo "  EJEMPLOS TCP Y UDP (192.0.2.10 es una IP de ejemplo; sustituyela)"
	@echo '  out/echo_tcp_client 192.0.2.10 7 "Hola TCP"'
	@echo '  out/echo_udp_client 192.0.2.10 7 "Hola UDP"'
	@echo "  out/daytime_tcp_client 192.0.2.10 13"
	@echo "  out/daytime_udp_client 192.0.2.10 13"
	@echo ""
	@echo "  CONSULTAS TCP CON MAKE (compilan el cliente y realizan la consulta)"
	@echo '  make echo-remoto ECHO_HOST=192.0.2.10 ECHO_PORT=7 MESSAGE="Hola TCP"'
	@echo "  make hora-remota DAYTIME_HOST=192.0.2.10 DAYTIME_PORT=13"
	@echo "  Sin variables: Echo usa tcpbin.com:4242 y Daytime usa time.nist.gov:13."
	@echo "  Agrega SOCKET_TIMEOUT=20s para cambiar el limite de espera de 10s."
	@echo "  Puertos predeterminados de los servidores GutsNet: Echo 7 y Daytime 13."
	@echo "  Guia: SERVER/sockets/README.md desde la raiz del repositorio."

echo-tcp: $(OUT)/echo_tcp_server $(OUT)/echo_tcp_client

echo-udp: $(OUT)/echo_udp_server $(OUT)/echo_udp_client

daytime: daytime-tcp daytime-udp

daytime-tcp: $(OUT)/daytime_tcp_server $(OUT)/daytime_tcp_client

daytime-udp: $(OUT)/daytime_udp_server $(OUT)/daytime_udp_client

echo-remoto: $(OUT)/echo_tcp_client
	@printf 'Echo TCP externo: %s:%s\n' "$$ECHO_HOST" "$$ECHO_PORT"
	@timeout --foreground "$$SOCKET_TIMEOUT" $(OUT)/echo_tcp_client "$$ECHO_HOST" "$$ECHO_PORT" "$$MESSAGE" || \
	  { result=$$?; if [ "$$result" -eq 124 ]; then printf 'Sin respuesta de Echo antes del limite de espera.\n' >&2; fi; exit "$$result"; }
	@printf '\n'

hora-remota: $(OUT)/daytime_tcp_client
	@printf 'Daytime TCP externo: %s:%s\n' "$$DAYTIME_HOST" "$$DAYTIME_PORT"
	@timeout --foreground "$$SOCKET_TIMEOUT" $(OUT)/daytime_tcp_client "$$DAYTIME_HOST" "$$DAYTIME_PORT" || \
	  { result=$$?; if [ "$$result" -eq 124 ]; then printf 'Sin respuesta de Daytime antes del limite de espera.\n' >&2; fi; exit "$$result"; }

test: all test-gcm test-xor test-crypto-lab
	python3 tests/test_clients.py

$(OUT):
	@mkdir -p $(OUT)

$(OUT)/echo_tcp_server: $(SRC_ECHO)/echo_tcp_server.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

$(OUT)/echo_tcp_client: $(SRC_ECHO)/echo_tcp_client.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

$(OUT)/echo_udp_server: $(SRC_ECHO)/echo_udp_server.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

$(OUT)/echo_udp_client: $(SRC_ECHO)/echo_udp_client.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

$(OUT)/daytime_tcp_server: $(SRC_DAYTIME)/daytime_tcp_server.c $(SRC_DAYTIME)/daytime_format.c inc/daytime.h | $(OUT)
	$(CC) $(CFLAGS) $(SRC_DAYTIME)/daytime_tcp_server.c $(SRC_DAYTIME)/daytime_format.c -o $@

$(OUT)/daytime_tcp_client: $(SRC_DAYTIME)/daytime_tcp_client.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

$(OUT)/daytime_udp_server: $(SRC_DAYTIME)/daytime_udp_server.c $(SRC_DAYTIME)/daytime_format.c inc/daytime.h | $(OUT)
	$(CC) $(CFLAGS) $(SRC_DAYTIME)/daytime_udp_server.c $(SRC_DAYTIME)/daytime_format.c -o $@

$(OUT)/daytime_udp_client: $(SRC_DAYTIME)/daytime_udp_client.c | $(OUT)
	$(CC) $(CFLAGS) $< -o $@

clean:
	@rm -f $(LAB_SO) $(OUT)/test_crypto_lab
	@rm -f $(OUT)/echo_xor_client $(OUT)/echo_xor_server $(OUT)/test_xor
	@rm -f $(OUT)/echo_gcm_client $(OUT)/echo_gcm_server $(OUT)/test_gcm
	@rm -f $(OUT)/echo_tcp_server $(OUT)/echo_tcp_client \
	       $(OUT)/echo_udp_server $(OUT)/echo_udp_client \
	       $(OUT)/daytime_tcp_server $(OUT)/daytime_tcp_client \
	       $(OUT)/daytime_udp_server $(OUT)/daytime_udp_client

# Academic encrypted Echo, separate from RFC 862 executables.
GCM_SRC := src/crypto/aes128.c src/crypto/gcm.c src/crypto/secure_random.c src/echo/echo_frame.c
GCM_HDR := inc/aes128.h inc/gcm.h inc/secure_random.h inc/echo_frame.h
.PHONY: echo-gcm test-gcm
echo-gcm: $(OUT)/echo_gcm_client $(OUT)/echo_gcm_server
$(OUT)/echo_gcm_client: src/echo/echo_gcm_client.c $(GCM_SRC) $(GCM_HDR) | $(OUT)
	$(CC) $(CFLAGS) $< $(GCM_SRC) -o $@
$(OUT)/echo_gcm_server: src/echo/echo_gcm_server.c $(GCM_SRC) $(GCM_HDR) | $(OUT)
	$(CC) $(CFLAGS) $< $(GCM_SRC) -o $@
$(OUT)/test_gcm: tests/test_gcm.c $(GCM_SRC) $(GCM_HDR) | $(OUT)
	$(CC) $(CFLAGS) $< $(GCM_SRC) -o $@
test-gcm: all $(OUT)/test_gcm
	$(OUT)/test_gcm
	python3 tests/test_gcm_integration.py

# Simple reversible XOR demonstration; no dependency on AES/GCM.
XOR_SRC := src/crypto/xor.c src/echo/echo_xor_common.c
.PHONY: echo-xor test-xor
echo-xor: $(OUT)/echo_xor_client $(OUT)/echo_xor_server
$(OUT)/echo_xor_client: $(SRC_ECHO)/echo_xor_client.c $(XOR_SRC) inc/echo_xor.h | $(OUT)
	$(CC) $(CFLAGS) $< $(XOR_SRC) -o $@
$(OUT)/echo_xor_server: $(SRC_ECHO)/echo_xor_server.c $(XOR_SRC) inc/echo_xor.h | $(OUT)
	$(CC) $(CFLAGS) $< $(XOR_SRC) -o $@
$(OUT)/test_xor: tests/test_xor.c $(XOR_SRC) inc/echo_xor.h | $(OUT)
	$(CC) $(CFLAGS) $< $(XOR_SRC) -o $@
test-xor: echo-xor $(OUT)/test_xor
	$(OUT)/test_xor
	python3 tests/test_xor.py

# F02 native API. Keep the lab independent of deployed socket servers.
LAB_SRC := src/crypto/crypto_lab.c src/crypto/xor.c
LAB_HDR := inc/crypto_lab.h inc/echo_xor.h
LAB_SO := $(OUT)/libgutsnet_crypto.so
.PHONY: crypto-lab test-crypto-lab
crypto-lab: $(LAB_SO)

$(LAB_SO): $(LAB_SRC) $(LAB_HDR) | $(OUT)
	$(CC) $(CFLAGS) $(LDFLAGS) -fPIC -shared $(LAB_SRC) -o $@

$(OUT)/test_crypto_lab: tests/test_crypto_lab.c $(LAB_HDR) $(LAB_SO) | $(OUT)
	$(CC) $(CFLAGS) $(LDFLAGS) $< -L$(OUT) -lgutsnet_crypto -Wl,-rpath,'$$ORIGIN' -o $@

test-crypto-lab: $(OUT)/test_crypto_lab
	$(OUT)/test_crypto_lab
	GUTSNET_CRYPTO_LIB="$(abspath $(LAB_SO))" PYTHONPATH=../../SERVER/crypto python3 -B -m unittest discover -s ../../SERVER/crypto/tests

.PHONY: test-crypto-lan
test-crypto-lan: $(LAB_SO)
	GUTSNET_CRYPTO_LIB="$(abspath $(LAB_SO))" PYTHONPATH=../../SERVER/crypto python3 -B -m unittest discover -s ../../SERVER/crypto/integration
