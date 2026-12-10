import asyncio
import os
import unittest
from dataclasses import asdict
from unittest.mock import patch

from crypto_lab.ciphers import CipherRegistry
from crypto_lab.echo import LOOPBACK, EchoError, EchoLab
from crypto_lab.frames import (
  HEADER, MAGIC, MAX_EXCHANGE_ID, MAX_PAYLOAD, REQUEST, RESPONSE, VERSION,
  Frame, FrameError, Header, read_body, read_header,
)
from crypto_lab.native import NativeLibrary


class EchoTests(unittest.IsolatedAsyncioTestCase):
  @classmethod
  def setUpClass(cls):
    cls.registry = CipherRegistry(NativeLibrary(os.environ.get("GUTSNET_CRYPTO_LIB")))

  def test_wire_layout_and_validation(self):
    header = Header("xor", REQUEST, 42, 3)
    raw = bytes.fromhex("474e433101010100000000000000002a00000003")
    self.assertEqual(header.encode(self.registry), raw)
    self.assertEqual(Header.decode(raw, self.registry), header)
    self.assertEqual(Frame(header, b"", b"abc", b"").encode(self.registry), raw+b"abc")
    for encoded in (
        raw[:-1],
        HEADER.pack(b"BAD!", VERSION, 1, REQUEST, 0, 42, 3),
        HEADER.pack(MAGIC, 2, 1, REQUEST, 0, 42, 3),
        HEADER.pack(MAGIC, VERSION, 1, 3, 0, 42, 3),
        HEADER.pack(MAGIC, VERSION, 1, REQUEST, 1, 42, 3),
        HEADER.pack(MAGIC, VERSION, 1, REQUEST, 0, 0, 3),
        HEADER.pack(MAGIC, VERSION, 1, REQUEST, 0, 42, 0),
        HEADER.pack(MAGIC, VERSION, 1, REQUEST, 0, 42, MAX_PAYLOAD+1),
    ):
      with self.subTest(encoded=encoded), self.assertRaises(FrameError):
        Header.decode(encoded, self.registry)
    for algorithm in (2, 3, 4, 255):
      encoded = HEADER.pack(MAGIC, VERSION, algorithm, REQUEST, 0, 42, 3)
      with self.assertRaisesRegex(FrameError, "unsupported_algorithm"):
        Header.decode(encoded, self.registry)
    for frame in (Frame(header, b"x", b"abc", b""),
                  Frame(header, b"", b"ab", b""),
                  Frame(header, b"", b"abc", b"x")):
      with self.assertRaises(FrameError):
        frame.encode(self.registry)

  async def test_utf8_binary_limits_and_telemetry(self):
    lab = EchoLab(self.registry, port=0)
    async with lab:
      for sequence, message in enumerate(
          (b"x", "Mañana 🔐".encode(), bytes(range(256))*16), 1):
        result = await lab.exchange("xor", message)
        self.assertEqual(result.plaintext, message)
        self.assertEqual(result.exchange_id, sequence)
        pair = ((REQUEST, result.request), (RESPONSE, result.response))
        for kind, frame in pair:
          header = Header.decode(bytes.fromhex(frame.header_hex), self.registry)
          self.assertEqual(header, Header("xor", kind, sequence, len(message)))
          self.assertEqual(frame.wire_bytes, HEADER.size+len(message))
          self.assertEqual(frame.ciphertext_bytes, len(message))
          self.assertEqual((frame.nonce_hex, frame.tag_hex, frame.auth),
                           ("", "", "not_applicable"))
          self.assertGreater(frame.seal_ns, 0)
          self.assertGreater(frame.open_ns, 0)
          self.assertNotIn("key", asdict(frame))
        self.assertNotEqual(result.request.ciphertext_hex, result.response.ciphertext_hex)
        self.assertGreater(result.total_ns, result.tcp_round_trip_ns)
        self.assertGreater(result.tcp_round_trip_ns, 0)
      for message in (b"", bytes(MAX_PAYLOAD+1), "text"):
        with self.assertRaisesRegex(EchoError, "invalid_request"):
          await lab.exchange("xor", message)
      with self.assertRaisesRegex(EchoError, "unsupported_algorithm"):
        await lab.exchange("aes-128-gcm", b"x")

  async def test_simultaneous_clients_and_ids(self):
    lab = EchoLab(self.registry, port=0, max_connections=4)
    async with lab:
      results = await asyncio.gather(*(lab.exchange("xor", bytes([i])) for i in range(8)),
                                     return_exceptions=True)
      for i, result in enumerate(results[:4]):
        self.assertEqual(result.exchange_id, i+1)
        self.assertEqual(result.plaintext, bytes([i]))
      for error in results[4:]:
        self.assertIsInstance(error, EchoError)
        self.assertEqual(error.code, "busy")
      self.assertEqual((await lab.exchange("xor", b"again")).exchange_id, 5)
      lab._last_id = MAX_EXCHANGE_ID-1
      self.assertEqual((await lab.exchange("xor", b"last")).exchange_id, MAX_EXCHANGE_ID)
      with self.assertRaisesRegex(EchoError, "exchange_id_exhausted"):
        await lab.exchange("xor", b"overflow")

  async def test_fragmented_valid_exchange(self):
    original = asyncio.open_connection

    class FragmentedWriter:
      def __init__(self, writer):
        self.writer = writer
        self.buffer = b""

      def __getattr__(self, name):
        return getattr(self.writer, name)

      def write(self, data):
        self.buffer += data

      async def drain(self):
        for offset in range(0, len(self.buffer), 3):
          self.writer.write(self.buffer[offset:offset+3])
          await self.writer.drain()
          await asyncio.sleep(0.001)
        self.buffer = b""

    async def fragmented(*args, **kwargs):
      reader, writer = await original(*args, **kwargs)
      return reader, FragmentedWriter(writer)

    async with EchoLab(self.registry, port=0) as lab:
      with patch("crypto_lab.echo.asyncio.open_connection", fragmented):
        self.assertEqual((await lab.exchange("xor", b"fragmented")).plaintext, b"fragmented")

  async def test_fragmented_reader_and_body_eof(self):
    async def send_fragments(wire):
      async def handler(reader, writer):
        try:
          for byte in wire:
            writer.write(bytes([byte]))
            await writer.drain()
            await asyncio.sleep(0.001)
        finally:
          writer.close()
          await writer.wait_closed()
      return await asyncio.start_server(handler, LOOPBACK, 0)

    expected = Header("xor", RESPONSE, 1, 3)
    for body in (b"abc", b"ab"):
      wire = expected.encode(self.registry)+body
      async with await send_fragments(wire) as server:
        reader, writer = await asyncio.open_connection(LOOPBACK, server.sockets[0].getsockname()[1])
        try:
          header = await read_header(reader, self.registry)
          if len(body) == 3:
            self.assertEqual(await read_body(reader, self.registry, header),
                             Frame(expected, b"", body, b""))
          else:
            with self.assertRaises(FrameError):
              await read_body(reader, self.registry, header)
        finally:
          writer.close()
          await writer.wait_closed()

  async def test_listener_rejects_invalid_and_unassigned_frames(self):
    async with EchoLab(self.registry, port=0) as lab:
      valid = Header("xor", REQUEST, 1, 1).encode(self.registry)
      for wire in (b"", b"GNC", b"BAD!"+valid[4:],
                   Header("xor", RESPONSE, 1, 1).encode(self.registry),
                   valid+b"x"):
        reader, writer = await asyncio.open_connection(LOOPBACK, lab.port)
        try:
          writer.write(wire)
          await writer.drain()
          writer.write_eof()
          try:
            self.assertEqual(await asyncio.wait_for(reader.read(1), 1), b"")
          except ConnectionResetError:
            pass
        finally:
          writer.close()
          try:
            await writer.wait_closed()
          except ConnectionResetError:
            pass
      self.assertEqual((await lab.exchange("xor", b"ok")).plaintext, b"ok")

  async def test_unexpected_reply_id(self):
    class WrongReplyLab(EchoLab):
      def _seal(self, header, direction, plaintext):
        if header.kind == RESPONSE:
          header = Header(header.algorithm, RESPONSE, header.exchange_id+1, header.ciphertext_len)
        return super()._seal(header, direction, plaintext)

    async with WrongReplyLab(self.registry, port=0) as lab:
      with self.assertRaisesRegex(EchoError, "invalid_frame"):
        await lab.exchange("xor", b"hello")

  async def test_idle_deadline_and_accept_limit(self):
    async with EchoLab(self.registry, port=0, timeout=0.25, max_connections=1) as lab:
      first, first_writer = await asyncio.open_connection(LOOPBACK, lab.port)
      second, second_writer = await asyncio.open_connection(LOOPBACK, lab.port)
      try:
        self.assertEqual(await asyncio.wait_for(second.read(1), 0.20), b"")
        self.assertEqual(await asyncio.wait_for(first.read(1), 1), b"")
      finally:
        for writer in (first_writer, second_writer):
          writer.close()
          await writer.wait_closed()
      self.assertEqual((await lab.exchange("xor", b"after")).plaintext, b"after")

  async def test_client_deadline(self):
    class SilentLab(EchoLab):
      async def _serve(self, reader, writer):
        try:
          await reader.read()
        finally:
          writer.transport.abort()

    async with SilentLab(self.registry, port=0, timeout=0.10) as lab:
      with self.assertRaisesRegex(EchoError, "timeout"):
        await lab.exchange("xor", b"wait")
      self.assertEqual(lab._pending, {})
