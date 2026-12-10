"""Private owner controls over a WebSocket reverse-proxied by Apache."""

import asyncio
import csv
import io
import json
import secrets
from http import HTTPStatus

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from .frames import MAX_PAYLOAD
from .lan import LanError

PATH = "/ws-crypto"


def export_csv(history) -> str:
  output = io.StringIO(newline="")
  writer = csv.writer(output)
  writer.writerow(("id", "fecha_utc", "sentido", "origen", "destino", "algoritmo",
                   "estado", "autenticacion", "original", "original_hex",
                   "cifrado_hex", "recuperado", "recuperado_hex", "estado_utf8",
                   "echo_hex", "coincide", "error"))

  def safe(value):
    if isinstance(value, str) and (value[:1] in ("\t", "\r", "\n")
                                  or value.lstrip()[:1] in ("=", "+", "-", "@")):
      return "'" + value
    return value

  for row in history:
    original = row.get("original", {})
    recovered = row.get("recovered", {})
    writer.writerow(safe(value) for value in (
      row["id"], row["date"], row["direction"], row.get("origin"), row["destination"],
      row["algorithm"], row["status"], row["auth"], original.get("text"),
      original.get("hex"), row.get("ciphertext"), recovered.get("text"),
      recovered.get("hex"), recovered.get("decode_status"), row.get("echo_ciphertext"),
      row.get("matches_original"), row.get("error"),
    ))
  return output.getvalue()


def _decode(raw) -> dict:
  if isinstance(raw, str):
    try:
      message = json.loads(raw)
      if isinstance(message, dict):
        return message
    except (ValueError, RecursionError):
      pass
  raise LanError("invalid_request")


def owner_server(lab, token: str, origins: tuple[str, ...], *, port: int = 8766):
  if not 32 <= len(token) <= 256 or not token.isascii() or not origins:
    raise ValueError("owner token and allowed HTTPS origins are required")
  expected = token.encode("ascii")
  # The library logs rejected handshakes at ERROR, with peer-supplied details.
  # Return policy failures from the handshake before library origin parsing.
  active = 0

  async def send(ws, message):
    async with asyncio.timeout(5):
      await ws.send(json.dumps(message, ensure_ascii=True, separators=(",", ":")))

  def check_path(connection, request):
    if request.path != PATH:
      return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")
    if request.headers.get_all("Origin") not in [[origin] for origin in origins]:
      return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
    return None

  async def handler(ws):
    nonlocal active
    if active >= 4:
      await ws.close(code=1013)
      return
    active += 1
    try:
      async with asyncio.timeout(5):
        try:
          auth = _decode(await ws.recv())
        except LanError:
          auth = {}
        supplied = auth.get("token")
        if (auth.get("type") != "auth" or type(supplied) is not str
            or not supplied.isascii()
            or not secrets.compare_digest(expected, supplied.encode("ascii"))):
          await ws.close(code=1008, reason="unauthorized")
          return
      await send(ws, {"type": "welcome", "algorithms": lab.algorithms, "max_bytes": MAX_PAYLOAD})
      async for raw in ws:
        try:
          message = _decode(raw)
          action = message.get("type")
          if action == "state":
            if message.get("since") != lab.revision:
              await send(ws, {"type": "state", **lab.snapshot()})
          elif action == "tx":
            record_id = lab.transmit(message.get("ip"), message.get("port"),
                                     message.get("algorithm"), message.get("message"))
            await send(ws, {"type": "accepted", "id": record_id})
          elif action == "echo":
            lab.return_echo(message.get("id"))
            await send(ws, {"type": "accepted", "id": message.get("id")})
          elif action == "csv":
            await send(ws, {"type": "csv", "content": export_csv(lab.history)})
          else:
            raise LanError("invalid_request")
        except LanError as error:
          await send(ws, {"type": "error", "code": str(error)})
    except (TimeoutError, ConnectionClosed):
      pass
    finally:
      active -= 1

  return serve(handler, "127.0.0.1", port, origins=origins, process_request=check_path,
               max_size=32768, max_queue=4, open_timeout=5, close_timeout=2,
               compression=None, server_header=None)
