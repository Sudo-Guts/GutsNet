"""GNC1 v1 framing, independent of the cipher and the TCP endpoints."""

import asyncio
from dataclasses import dataclass
from struct import Struct

from .ciphers import ALGORITHM_IDS, CipherRegistry


MAGIC = b"GNC1"
VERSION = 1
REQUEST = 1
RESPONSE = 2
MAX_PAYLOAD = 4096
MAX_EXCHANGE_ID = (1 << 64) - 1
HEADER = Struct("!4sBBBBQI")
ALGORITHM_NAMES = {value: name for name, value in ALGORITHM_IDS.items()}


class FrameError(ValueError):
  """Invalid or incomplete GNC1 frame."""

  def __init__(self, code: str = "invalid_frame"):
    self.code = code
    super().__init__(code)


@dataclass(frozen=True)
class Header:
  algorithm: str
  kind: int
  exchange_id: int
  ciphertext_len: int

  def encode(self, registry: CipherRegistry) -> bytes:
    if type(self.algorithm) is not str or self.algorithm not in registry.enabled:
      raise FrameError("unsupported_algorithm")
    if (type(self.kind) is not int or self.kind not in (REQUEST, RESPONSE)
        or type(self.exchange_id) is not int
        or not 1 <= self.exchange_id <= MAX_EXCHANGE_ID
        or type(self.ciphertext_len) is not int
        or not 1 <= self.ciphertext_len <= MAX_PAYLOAD):
      raise FrameError()
    return HEADER.pack(MAGIC, VERSION, ALGORITHM_IDS[self.algorithm], self.kind,
                       0, self.exchange_id, self.ciphertext_len)

  @classmethod
  def decode(cls, data: bytes, registry: CipherRegistry) -> "Header":
    if len(data) != HEADER.size:
      raise FrameError()
    magic, version, algorithm, kind, reserved, exchange_id, length = HEADER.unpack(data)
    if magic != MAGIC or version != VERSION or reserved:
      raise FrameError()
    header = cls(ALGORITHM_NAMES.get(algorithm, ""), kind, exchange_id, length)
    header.encode(registry)
    return header


@dataclass(frozen=True)
class Frame:
  header: Header
  nonce: bytes
  ciphertext: bytes
  tag: bytes

  def encode(self, registry: CipherRegistry) -> bytes:
    raw_header = self.header.encode(registry)
    info = registry.info(self.header.algorithm)
    if (type(self.nonce) is not bytes or len(self.nonce) != info.nonce_size
        or type(self.ciphertext) is not bytes
        or len(self.ciphertext) != self.header.ciphertext_len
        or type(self.tag) is not bytes or len(self.tag) != info.tag_size):
      raise FrameError()
    return raw_header + self.nonce + self.ciphertext + self.tag


async def _read_exactly(reader: asyncio.StreamReader, size: int) -> bytes:
  try:
    return await reader.readexactly(size)
  except asyncio.IncompleteReadError as error:
    raise FrameError() from error


async def read_header(reader: asyncio.StreamReader, registry: CipherRegistry) -> Header:
  return Header.decode(await _read_exactly(reader, HEADER.size), registry)


async def read_body(reader: asyncio.StreamReader, registry: CipherRegistry,
                    header: Header) -> Frame:
  header.encode(registry)
  info = registry.info(header.algorithm)
  ciphertext_end = info.nonce_size + header.ciphertext_len
  body = await _read_exactly(reader, ciphertext_end + info.tag_size)
  return Frame(header, body[:info.nonce_size],
               body[info.nonce_size:ciphertext_end], body[ciphertext_end:])
