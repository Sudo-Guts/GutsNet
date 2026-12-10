import os
import unittest

from crypto_lab.ciphers import CipherRegistry
from crypto_lab.native import CryptoLabError, NativeLibrary, Status


class CipherTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    cls.native = NativeLibrary(os.environ.get("GUTSNET_CRYPTO_LIB"))
    cls.registry = CipherRegistry(cls.native)
    cls.header = bytes(20)

  def assert_status(self, expected, operation, *args):
    with self.assertRaises(CryptoLabError) as raised:
      operation(*args)
    self.assertIs(raised.exception.status, expected)

  def test_known_vector_and_binary_bytes(self):
    plain = b"Hola\x00\xff"
    ciphertext, tag = self.registry.seal("xor", b"\x2a", b"", self.header, plain)
    self.assertEqual(ciphertext, bytes.fromhex("62 45 46 4b 2a d5"))
    self.assertEqual(tag, b"")
    self.assertEqual(self.registry.open("xor", b"\x2a", b"", self.header,
                                        ciphertext, tag), plain)

  def test_maximum_payload(self):
    plain = bytes(range(256)) * 16
    ciphertext, tag = self.registry.seal("xor", b"\xff", b"", self.header, plain)
    self.assertEqual(ciphertext[:3], b"\xff\xfe\xfd")
    self.assertEqual(self.registry.open("xor", b"\xff", b"", self.header,
                                        ciphertext, tag), plain)

  def test_disabled_and_unknown_algorithms(self):
    self.assertEqual(self.registry.enabled, ("xor",))
    for name in ("chacha20-hmac-sha256", "aes-128-ctr", "aes-128-gcm", "unknown"):
      with self.subTest(name=name):
        self.assert_status(Status.UNSUPPORTED, self.registry.seal,
                           name, b"\x01", b"", self.header, b"x")
    self.assert_status(Status.INVALID_ARGUMENT, self.native.info, 2**32+1)

  def test_validation_and_native_error(self):
    seal = self.registry.seal
    for invalid in (b"", bytes(4097)):
      self.assert_status(Status.INVALID_LENGTH, seal, "xor", b"\x01", b"",
                         self.header, invalid)
    self.assert_status(Status.INVALID_LENGTH, seal, "xor", b"\x01", b"x",
                       self.header, b"x")
    self.assert_status(Status.INVALID_LENGTH, seal, "xor", b"\x01", b"", b"", b"x")
    self.assert_status(Status.INVALID_LENGTH, seal, "xor", b"xx", b"", self.header, b"x")
    self.assert_status(Status.INVALID_ARGUMENT, seal, "xor", b"\x01", b"",
                       self.header, "x")
    self.assert_status(Status.INVALID_KEY, seal, "xor", b"\x00", b"", self.header, b"x")
    self.assert_status(Status.INVALID_LENGTH, self.registry.open,
                       "xor", b"\x01", b"", self.header, b"x", b"x")
