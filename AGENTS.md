# GutsNet

- Conserva la estructura, los comentarios y el estilo de los archivos existentes.
  Usa dos espacios para el codigo nuevo del laboratorio y tabuladores en las
  recetas de Make. Escribe identificadores en ingles y documentacion ASCII.
- Mantiene el laboratorio separado de los servicios de Apache, Cinema, SSH,
  FTP, Echo y Daytime existentes. Trabaja en una rama de funcionalidad y limita
  la integracion y el despliegue a lo autorizado en la tarea.
- Los contratos del laboratorio viven en `SERVER/crypto/README.md`. Conserva
  los identificadores del registro de algoritmos y el formato GNC1. Una
  extension incompatible requiere version nueva y aprobacion explicita.
- Comparte la implementacion criptografica nativa con Python mediante
  `ctypes`. Reutiliza XOR, AES-128 y GCM existentes. ChaCha20 se implementa en
  C conforme a RFC 8439. Conserva la implementacion de GCM salvo cambios
  necesarios para integrarla y respaldados por pruebas.
- Identifica XOR y AES-128-CTR como modos didacticos sin autenticacion.
  Verifica HMAC o la etiqueta GCM antes de entregar texto recuperado en los
  modos autenticados. La interfaz y los logs excluyen claves, material
  derivado y secuencias de cifrado. La bandeja futura es privada para su
  propietario autenticado y el backend aplica esa autorizacion.
- Para cambios en el laboratorio nativo, ejecuta `make -C C0DE/sockets
  test-crypto-lab` y la regresion `make -C C0DE/sockets test`.
