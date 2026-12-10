"""One-process GNC1 TCP Echo for the lab. Both peers use IPv4 loopback."""

import asyncio
import math
import secrets
from dataclasses import dataclass
from time import perf_counter_ns

from .ciphers import CipherRegistry
from .frames import (
  HEADER, MAX_EXCHANGE_ID, MAX_PAYLOAD, REQUEST, RESPONSE,
  Frame, FrameError, Header, read_body, read_header,
)
from .native import CryptoLabError, Status


LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 7444


class EchoError(RuntimeError):
  def __init__(self, code: str):
    self.code = code
    super().__init__(code)


@dataclass(frozen=True)
class FrameTelemetry:
  header_hex: str
  nonce_hex: str
  ciphertext_hex: str
  tag_hex: str
  header_bytes: int
  nonce_bytes: int
  ciphertext_bytes: int
  tag_bytes: int
  wire_bytes: int
  auth: str
  seal_ns: int
  open_ns: int


@dataclass(frozen=True)
class EchoResult:
  algorithm: str
  exchange_id: int
  plaintext: bytes
  request: FrameTelemetry
  response: FrameTelemetry
  tcp_round_trip_ns: int
  total_ns: int


@dataclass(frozen=True, repr=False)
class _Direction:
  key: bytes
  prefix: bytes

  def nonce(self, exchange_id: int) -> bytes:
    if not self.prefix:
      return b""
    return self.prefix + exchange_id.to_bytes(8, "big")


def _direction(algorithm: str, key_size: int, nonce_size: int) -> _Direction:
  key = (bytes([secrets.randbelow(255) + 1]) if algorithm == "xor"
         else secrets.token_bytes(key_size))
  return _Direction(key, secrets.token_bytes(4) if nonce_size else b"")


@dataclass
class _Pending:
  header: Header
  peer: tuple[str, int]
  request_open_ns: int | None = None
  response_seal_ns: int | None = None
  claimed: bool = False


def _telemetry(frame: Frame, wire: bytes, seal_ns: int, open_ns: int) -> FrameTelemetry:
  return FrameTelemetry(
    wire[:HEADER.size].hex(), frame.nonce.hex(), frame.ciphertext.hex(), frame.tag.hex(),
    HEADER.size, len(frame.nonce), len(frame.ciphertext), len(frame.tag), len(wire),
    "verified" if frame.tag else "not_applicable", seal_ns, open_ns,
  )


class EchoLab:
  """Owns both peers and their ephemeral keys on one asyncio event loop."""

  def __init__(self, registry: CipherRegistry, *, port: int = DEFAULT_PORT,
               timeout: float = 2.0, max_connections: int = 8):
    if (type(port) is not int or not 0 <= port <= 65535
        or type(timeout) not in (int, float) or not 0 < timeout <= 60
        or not math.isfinite(timeout)
        or type(max_connections) is not int or not 1 <= max_connections <= 64):
      raise ValueError("invalid Echo configuration")
    self._registry = registry
    self._port = port
    self._timeout = timeout
    self._limit = max_connections
    self._listener: asyncio.Server | None = None
    self._keys: dict[str, tuple[_Direction, _Direction]] = {}
    self._pending: dict[int, _Pending] = {}
    self._peers: dict[asyncio.Task, asyncio.StreamWriter] = {}
    self._clients = 0
    self._last_id = 0

  @property
  def port(self) -> int:
    if self._listener is None:
      raise RuntimeError("EchoLab is not running")
    return self._listener.sockets[0].getsockname()[1]

  async def __aenter__(self) -> "EchoLab":
    if self._listener is not None or self._clients:
      raise RuntimeError("EchoLab is already in use")
    keys = {}
    for algorithm in self._registry.enabled:
      info = self._registry.info(algorithm)
      if info.nonce_size not in (0, 12):
        raise ValueError("unsupported Echo nonce size")
      request = _direction(algorithm, info.key_size, info.nonce_size)
      response = _direction(algorithm, info.key_size, info.nonce_size)
      while request.key == response.key:
        response = _direction(algorithm, info.key_size, info.nonce_size)
      keys[algorithm] = (request, response)
    self._listener = await asyncio.start_server(
      self._accept, LOOPBACK, self._port, backlog=self._limit, limit=MAX_PAYLOAD,
    )
    self._keys = keys
    return self

  async def __aexit__(self, exc_type, exc, tb) -> None:
    listener = self._listener
    self._listener = None
    listener.close()
    peers = tuple(self._peers.items())
    for task, writer in peers:
      writer.transport.abort()
      task.cancel()
    if peers:
      await asyncio.gather(*(task for task, _ in peers), return_exceptions=True)
    await listener.wait_closed()
    self._keys.clear()

  def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    if len(self._peers) >= self._limit or self._listener is None:
      writer.transport.abort()
      return
    task = asyncio.create_task(self._serve(reader, writer))
    self._peers[task] = writer
    task.add_done_callback(self._peers.pop)

  def _seal(self, header: Header, direction: _Direction, plaintext: bytes) -> tuple[Frame, int]:
    raw_header = header.encode(self._registry)
    nonce = direction.nonce(header.exchange_id)
    started = perf_counter_ns()
    ciphertext, tag = self._registry.seal(
      header.algorithm, direction.key, nonce, raw_header, plaintext,
    )
    return Frame(header, nonce, ciphertext, tag), perf_counter_ns() - started

  def _open(self, frame: Frame, direction: _Direction) -> tuple[bytes, int]:
    header = frame.header
    if frame.nonce != direction.nonce(header.exchange_id):
      raise FrameError()
    raw_header = header.encode(self._registry)
    started = perf_counter_ns()
    plaintext = self._registry.open(
      header.algorithm, direction.key, frame.nonce, raw_header, frame.ciphertext, frame.tag,
    )
    return plaintext, perf_counter_ns() - started

  async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
      async with asyncio.timeout(self._timeout):
        header = await read_header(reader, self._registry)
        pending = self._pending.get(header.exchange_id)
        if (pending is None or pending.header != header or pending.claimed
            or writer.get_extra_info("peername") != pending.peer or header.kind != REQUEST):
          raise FrameError()
        pending.claimed = True
        request = await read_body(reader, self._registry, header)
        receive_key, return_key = self._keys[header.algorithm]
        plaintext, pending.request_open_ns = self._open(request, receive_key)
        reply_header = Header(header.algorithm, RESPONSE, header.exchange_id, len(plaintext))
        reply, pending.response_seal_ns = self._seal(reply_header, return_key, plaintext)
        writer.write(reply.encode(self._registry))
        await writer.drain()
        writer.close()
        await writer.wait_closed()
    except (FrameError, CryptoLabError, OSError, TimeoutError):
      # This binary protocol has no error response frames.
      pass
    finally:
      writer.transport.abort()

  async def exchange(self, algorithm: str, plaintext: bytes) -> EchoResult:
    """Encrypt, exchange one GNC1 frame pair, and recover the echoed bytes."""
    if self._listener is None:
      raise EchoError("unavailable")
    if type(algorithm) is not str or algorithm not in self._keys:
      raise EchoError("unsupported_algorithm")
    if type(plaintext) is not bytes or not 1 <= len(plaintext) <= MAX_PAYLOAD:
      raise EchoError("invalid_request")
    if self._clients >= self._limit:
      raise EchoError("busy")
    if self._last_id == MAX_EXCHANGE_ID:
      raise EchoError("exchange_id_exhausted")

    self._last_id += 1
    exchange_id = self._last_id
    self._clients += 1
    writer = None
    started = perf_counter_ns()
    try:
      async with asyncio.timeout(self._timeout):
        send_key, receive_key = self._keys[algorithm]
        header = Header(algorithm, REQUEST, exchange_id, len(plaintext))
        request, request_seal_ns = self._seal(header, send_key, plaintext)
        request_wire = request.encode(self._registry)
        reader, writer = await asyncio.open_connection(LOOPBACK, self.port, limit=MAX_PAYLOAD)
        pending = _Pending(header, writer.get_extra_info("sockname"))
        self._pending[exchange_id] = pending
        tcp_started = perf_counter_ns()
        writer.write(request_wire)
        await writer.drain()
        reply_header = await read_header(reader, self._registry)
        if reply_header != Header(algorithm, RESPONSE, exchange_id, len(plaintext)):
          raise FrameError()
        reply = await read_body(reader, self._registry, reply_header)
        tcp_ns = perf_counter_ns() - tcp_started
        recovered, response_open_ns = self._open(reply, receive_key)
        if recovered != plaintext or pending.request_open_ns is None or pending.response_seal_ns is None:
          raise FrameError()
        response_wire = reply.encode(self._registry)
        return EchoResult(
          algorithm, exchange_id, recovered,
          _telemetry(request, request_wire, request_seal_ns, pending.request_open_ns),
          _telemetry(reply, response_wire, pending.response_seal_ns, response_open_ns),
          tcp_ns, perf_counter_ns() - started,
        )
    except TimeoutError as error:
      raise EchoError("timeout") from error
    except FrameError as error:
      raise EchoError(error.code) from error
    except CryptoLabError as error:
      code = "auth_failed" if error.status == Status.AUTH_FAILED else "invalid_frame"
      raise EchoError(code) from error
    except OSError as error:
      raise EchoError("transport_error") from error
    finally:
      self._pending.pop(exchange_id, None)
      self._clients -= 1
      if writer is not None:
        writer.transport.abort()
