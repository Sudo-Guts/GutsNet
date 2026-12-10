"""Stable public identifiers and discovery of enabled native algorithms."""

from .native import AlgorithmInfo, CryptoLabError, NativeLibrary, Status


ALGORITHM_IDS = {
  "xor": 1,
  "chacha20-hmac-sha256": 2,
  "aes-128-ctr": 3,
  "aes-128-gcm": 4,
}


class CipherRegistry:
  def __init__(self, native: NativeLibrary):
    self._native = native
    self._enabled = {}
    for name, algorithm in ALGORITHM_IDS.items():
      try:
        native.info(algorithm)
      except CryptoLabError as error:
        if error.status != Status.UNSUPPORTED:
          raise
      else:
        self._enabled[name] = algorithm

  @property
  def enabled(self) -> tuple[str, ...]:
    return tuple(self._enabled)

  def _resolve(self, name: str) -> int:
    if type(name) is not str:
      raise CryptoLabError(Status.INVALID_ARGUMENT)
    if name not in self._enabled:
      raise CryptoLabError(Status.UNSUPPORTED)
    return self._enabled[name]

  def info(self, name: str) -> AlgorithmInfo:
    return self._native.info(self._resolve(name))

  def seal(self, name: str, key: bytes, nonce: bytes, header: bytes,
           plaintext: bytes) -> tuple[bytes, bytes]:
    return self._native.seal(self._resolve(name), key, nonce, header, plaintext)

  def open(self, name: str, key: bytes, nonce: bytes, header: bytes,
           ciphertext: bytes, tag: bytes) -> bytes:
    return self._native.open(self._resolve(name), key, nonce, header, ciphertext, tag)
