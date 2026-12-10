"""LAN protocol: one ASCII hex line in each direction on the same TCP socket."""

import asyncio
import ipaddress
import re
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone

from .ciphers import CipherRegistry
from .frames import HEADER, MAX_PAYLOAD
from .native import CryptoLabError, Status

MAX_HEX = MAX_PAYLOAD * 2
HEX = re.compile(rb"[0-9a-fA-F]+")
# XOR ignores this opaque ABI input. The LAN wire carries only ciphertext.
LOCAL_HEADER = bytes(HEADER.size)


class LanError(ValueError):
  pass


async def read_line(reader: asyncio.StreamReader) -> bytes:
  try:
    line = await reader.readuntil(b"\n")
  except asyncio.IncompleteReadError as exc:
    raise LanError("premature_eof") from exc
  except asyncio.LimitOverrunError as exc:
    raise LanError("message_too_large") from exc
  body = line[:-1]
  if len(body) > MAX_HEX:
    raise LanError("message_too_large")
  if len(body) % 2 or not HEX.fullmatch(body):
    raise LanError("invalid_hex")
  return bytes.fromhex(body.decode("ascii"))


def display_bytes(data: bytes) -> dict:
  try:
    text = data.decode("utf-8")
  except UnicodeDecodeError:
    return {"text": None, "hex": data.hex(), "decode_status": "invalid_utf8"}
  visible = "".join(char if char.isprintable() or char in "\t\n"
                    else f"\\u{{{ord(char):04x}}}" for char in text)
  return {"text": visible, "hex": data.hex(), "decode_status": "utf8"}


def endpoint(address) -> str:
  return f"{address[0]}:{address[1]}"


@dataclass
class Pending:
  record: dict
  plaintext: bytes
  approved: asyncio.Event


class LanLab:
  def __init__(self, registry: CipherRegistry, key: bytes, *, bind: str, port: int,
               peers: tuple[str, ...], io_timeout: float = 5, echo_timeout: float = 60,
               limit: int = 8):
    address = ipaddress.IPv4Address(bind)
    if address.is_unspecified or address.is_multicast or address.is_reserved:
      raise ValueError("RX requires a specific IPv4 address")
    self.port = port
    self.bind = str(address)
    self.peers = tuple(ipaddress.IPv4Network(peer) for peer in peers)
    if not self.peers or not 0 <= port <= 65535 or not 0 < io_timeout <= 60:
      raise ValueError("invalid LAN configuration")
    if not 0 < echo_timeout <= 600 or not 1 <= limit <= 32:
      raise ValueError("invalid LAN limits")
    self.registry = registry
    self.algorithms = tuple(name for name in registry.enabled if name == "xor")
    if not self.algorithms or type(key) is not bytes or len(key) != 1 or not key[0]:
      raise ValueError("XOR requires a local nonzero one-byte key")
    self._key = key
    self._io_timeout = io_timeout
    self._echo_timeout = echo_timeout
    self._limit = limit
    self._server = None
    self._rx: set[asyncio.Task] = set()
    self._tx: set[asyncio.Task] = set()
    self._pending: dict[int, Pending] = {}
    self.history: deque = deque(maxlen=32)
    self.revision = 0

  def _allowed(self, ip: ipaddress.IPv4Address) -> bool:
    return (not (ip.is_unspecified or ip.is_multicast or ip.is_reserved)
            and any(ip in network for network in self.peers))

  async def __aenter__(self):
    self._server = await asyncio.start_server(
      self._accept, self.bind, self.port, backlog=self._limit, limit=MAX_HEX,
    )
    self.port = self._server.sockets[0].getsockname()[1]
    return self

  async def __aexit__(self, *_):
    self._server.close()
    tasks = tuple(self._rx | self._tx)
    for task in tasks:
      task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await self._server.wait_closed()

  def _update(self, record: dict, **changes) -> None:
    record.update(changes)
    self.revision += 1

  def _record(self, direction: str, **fields) -> dict:
    self.revision += 1
    record = {
      "id": self.revision, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
      "direction": direction, "algorithm": "xor", "auth": "not_applicable", **fields,
    }
    self.history.appendleft(record)
    return record

  def snapshot(self) -> dict:
    # Include active RX even if enough later events have evicted it from history.
    return {
      "revision": self.revision, "listen": f"{self.bind}:{self.port}",
      "history": list(self.history),
      "pending": [item.record for item in self._pending.values()
                  if not item.approved.is_set()],
    }

  def _seal(self, data: bytes) -> bytes:
    ciphertext, tag = self.registry.seal("xor", self._key, b"", LOCAL_HEADER, data)
    if tag:
      raise LanError("unsupported_algorithm")
    return ciphertext

  def _open(self, data: bytes) -> bytes:
    return self.registry.open("xor", self._key, b"", LOCAL_HEADER, data, b"")

  async def _send(self, writer: asyncio.StreamWriter, ciphertext: bytes) -> None:
    async with asyncio.timeout(self._io_timeout):
      writer.write(ciphertext.hex().encode("ascii") + b"\n")
      await writer.drain()

  def transmit(self, ip: str, port: int, algorithm: str, message: str) -> int:
    if type(ip) is not str or len(ip) > 15 or type(port) is not int or not 1 <= port <= 65535:
      raise LanError("invalid_destination")
    try:
      address = ipaddress.IPv4Address(ip)
    except ValueError as exc:
      raise LanError("invalid_destination") from exc
    if not self._allowed(address):
      raise LanError("destination_not_allowed")
    if algorithm not in self.algorithms:
      raise LanError("unsupported_algorithm")
    if type(message) is not str or not 1 <= len(message) <= MAX_PAYLOAD:
      raise LanError("invalid_message")
    try:
      data = message.encode("utf-8")
    except UnicodeEncodeError as exc:
      raise LanError("invalid_message") from exc
    if len(data) > MAX_PAYLOAD:
      raise LanError("invalid_message")
    if len(self._tx) >= self._limit:
      raise LanError("busy")
    record = self._record("TX", origin="", destination=f"{address}:{port}",
                          original=display_bytes(data), status="connecting")
    task = asyncio.create_task(self._transmit(str(address), port, data, record))
    self._tx.add(task)
    task.add_done_callback(self._tx.discard)
    return record["id"]

  def return_echo(self, record_id: int) -> None:
    item = self._pending.get(record_id) if type(record_id) is int else None
    if item is None or item.approved.is_set():
      raise LanError("echo_not_pending")
    item.approved.set()
    self._update(item.record, status="returning_echo")

  def _failure(self, record: dict, error: Exception, decrypting: bool = False) -> None:
    if isinstance(error, LanError):
      code = str(error)
    elif isinstance(error, TimeoutError):
      code = "timeout"
    elif isinstance(error, CryptoLabError):
      code = ("auth_failed" if error.status == Status.AUTH_FAILED
              else "decrypt_failed" if decrypting else "encrypt_failed")
    else:
      code = "connection_refused" if isinstance(error, ConnectionRefusedError) else "tcp_error"
    self._update(record, status="error", error=code)

  async def _transmit(self, ip: str, port: int, data: bytes, record: dict) -> None:
    writer = None
    decrypting = False
    try:
      encrypted = self._seal(data)
      async with asyncio.timeout(self._io_timeout):
        reader, writer = await asyncio.open_connection(ip, port, limit=MAX_HEX)
      self._update(record, origin=endpoint(writer.get_extra_info("sockname")))
      await self._send(writer, encrypted)
      self._update(record, ciphertext=encrypted.hex(), status="waiting_echo")
      async with asyncio.timeout(self._echo_timeout):
        echo = await read_line(reader)
      self._update(record, echo_ciphertext=echo.hex())
      decrypting = True
      result = self._open(echo)
      self._update(record, recovered=display_bytes(result),
                   matches_original=result == data, status="echo_received")
    except (LanError, CryptoLabError, OSError) as error:
      self._failure(record, error, decrypting)
    finally:
      if writer is not None:
        writer.close()

  def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")[0]
    if len(self._rx) >= self._limit or not self._allowed(ipaddress.IPv4Address(peer)):
      writer.transport.abort()
      return
    task = asyncio.create_task(self._receive(reader, writer))
    self._rx.add(task)
    task.add_done_callback(self._rx.discard)

  async def _receive(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    record = self._record("RX", origin=endpoint(writer.get_extra_info("peername")),
                          destination=endpoint(writer.get_extra_info("sockname")), status="receiving")
    decrypting = False
    try:
      async with asyncio.timeout(self._io_timeout):
        ciphertext = await read_line(reader)
      self._update(record, ciphertext=ciphertext.hex())
      decrypting = True
      plaintext = self._open(ciphertext)
      decrypting = False
      pending = Pending(record, plaintext, asyncio.Event())
      self._pending[record["id"]] = pending
      self._update(record, recovered=display_bytes(plaintext), status="waiting_owner")
      async with asyncio.timeout(self._echo_timeout):
        await pending.approved.wait()
      encrypted = self._seal(pending.plaintext)
      await self._send(writer, encrypted)
      self._update(record, echo_ciphertext=encrypted.hex(), status="echo_sent")
    except (LanError, CryptoLabError, OSError) as error:
      self._failure(record, error, decrypting)
    finally:
      self._pending.pop(record["id"], None)
      writer.close()
