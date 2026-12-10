"""Binary adapter for the GutsNet native library."""

import ctypes as ct
from enum import IntEnum
from pathlib import Path


class Status(IntEnum):
  OK = 0
  UNSUPPORTED = 1
  INVALID_ARGUMENT = 2
  INVALID_LENGTH = 3
  INVALID_KEY = 4
  BUFFER_TOO_SMALL = 5
  AUTH_FAILED = 6


class CryptoLabError(ValueError):
  def __init__(self, status: Status):
    self.status = status
    super().__init__(status.name)


BytePointer = ct.POINTER(ct.c_uint8)


class AlgorithmInfo(ct.Structure):
  _fields_ = [
    ("key_size", ct.c_uint32),
    ("nonce_size", ct.c_uint32),
    ("tag_size", ct.c_uint32),
  ]


class Input(ct.Structure):
  _fields_ = [
    ("key", BytePointer), ("key_len", ct.c_size_t),
    ("nonce", BytePointer), ("nonce_len", ct.c_size_t),
    ("header", BytePointer), ("header_len", ct.c_size_t),
    ("data", BytePointer), ("data_len", ct.c_size_t),
  ]


def _buffer(data: bytes):
  if not data:
    return None
  return (ct.c_uint8 * len(data)).from_buffer_copy(data)


class NativeLibrary:
  def __init__(self, path: str | Path | None = None):
    if path is None:
      root = Path(__file__).resolve().parents[3]
      path = root / "C0DE/sockets/out/libgutsnet_crypto.so"
    self._lib = ct.CDLL(str(Path(path).resolve()))
    self._lib.crypto_lab_get_info.argtypes = [ct.c_uint32, ct.POINTER(AlgorithmInfo)]
    self._lib.crypto_lab_get_info.restype = ct.c_int
    operation_args = [
      ct.c_uint32, ct.POINTER(Input), BytePointer, ct.c_size_t,
      BytePointer, ct.c_size_t,
    ]
    for operation in (self._lib.crypto_lab_seal, self._lib.crypto_lab_open):
      operation.argtypes = operation_args
      operation.restype = ct.c_int

  @staticmethod
  def _check(code: int) -> None:
    if code != Status.OK:
      raise CryptoLabError(Status(code))

  def info(self, algorithm: int) -> AlgorithmInfo:
    if type(algorithm) is not int or not 0 <= algorithm <= 0xFFFFFFFF:
      raise CryptoLabError(Status.INVALID_ARGUMENT)
    result = AlgorithmInfo()
    self._check(self._lib.crypto_lab_get_info(algorithm, ct.byref(result)))
    return result

  @staticmethod
  def _prepare(info: AlgorithmInfo, key: bytes, nonce: bytes,
               header: bytes, data: bytes) -> Input:
    if any(type(value) is not bytes for value in (key, nonce, header, data)):
      raise CryptoLabError(Status.INVALID_ARGUMENT)
    if (len(key) != info.key_size or len(nonce) != info.nonce_size
        or len(header) != 20 or not 1 <= len(data) <= 4096):
      raise CryptoLabError(Status.INVALID_LENGTH)
    # ctypes keeps the arrays referenced by this structure alive for the call.
    return Input(_buffer(key), len(key), _buffer(nonce), len(nonce),
                 _buffer(header), len(header), _buffer(data), len(data))

  def seal(self, algorithm: int, key: bytes, nonce: bytes, header: bytes,
           plaintext: bytes) -> tuple[bytes, bytes]:
    info = self.info(algorithm)
    request = self._prepare(info, key, nonce, header, plaintext)
    ciphertext = (ct.c_uint8 * request.data_len)()
    tag = (ct.c_uint8 * info.tag_size)() if info.tag_size else None
    self._check(self._lib.crypto_lab_seal(
      algorithm, ct.byref(request), ciphertext, len(ciphertext), tag, info.tag_size,
    ))
    return bytes(ciphertext), bytes(tag) if tag is not None else b""

  def open(self, algorithm: int, key: bytes, nonce: bytes, header: bytes,
           ciphertext: bytes, tag: bytes) -> bytes:
    info = self.info(algorithm)
    request = self._prepare(info, key, nonce, header, ciphertext)
    if type(tag) is not bytes:
      raise CryptoLabError(Status.INVALID_ARGUMENT)
    if len(tag) != info.tag_size:
      raise CryptoLabError(Status.INVALID_LENGTH)
    plaintext = (ct.c_uint8 * request.data_len)()
    self._check(self._lib.crypto_lab_open(
      algorithm, ct.byref(request), _buffer(tag), len(tag), plaintext, len(plaintext),
    ))
    return bytes(plaintext)
