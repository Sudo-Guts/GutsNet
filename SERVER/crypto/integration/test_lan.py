import asyncio
import csv
import io
import json
import os
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedError, InvalidStatus

from crypto_lab.ciphers import CipherRegistry
from crypto_lab.lan import LanError, LanLab, MAX_HEX
from crypto_lab.native import CryptoLabError, NativeLibrary, Status
from crypto_lab.websocket import export_csv, owner_server


ORIGIN = "https://gutsnet.test"
TOKEN = "test-owner-token-" * 3


async def send(ws, **message):
  await ws.send(json.dumps(message))


async def receive(ws):
  return json.loads(await asyncio.wait_for(ws.recv(), 2))


async def wait_until(test):
  async with asyncio.timeout(3):
    while not test():
      await asyncio.sleep(0.005)


class LanIntegration(unittest.IsolatedAsyncioTestCase):
  @classmethod
  def setUpClass(cls):
    cls.registry = CipherRegistry(NativeLibrary(os.environ.get("GUTSNET_CRYPTO_LIB")))

  def lab(self, key, bind="127.0.0.1", **options):
    return LanLab(self.registry, bytes([key]), bind=bind, port=0,
                  peers=("127.0.0.0/8",), **options)

  def uri(self, server, path="/ws-crypto"):
    return f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}{path}"

  async def login(self, ws):
    await send(ws, type="auth", token=TOKEN)
    self.assertEqual((await receive(ws))["algorithms"], ["xor"])

  async def test_two_nodes_with_distinct_keys_from_websocket_to_csv(self):
    async with self.lab(0x19) as a, self.lab(0xC8, "127.0.0.2") as b:
      async with owner_server(a, TOKEN, (ORIGIN,), port=0) as wa:
        async with owner_server(b, TOKEN, (ORIGIN,), port=0) as wb:
          async with connect(self.uri(wa), origin=ORIGIN) as client:
            async with connect(self.uri(wb), origin=ORIGIN) as receiver:
              await self.login(client)
              await self.login(receiver)
              message = '=México\x00\x1b'
              raw = message.encode()
              await send(client, type="tx", ip=b.bind, port=b.port, algorithm="xor",
                         message=message)
              self.assertEqual((await receive(client))["type"], "accepted")
              await wait_until(lambda: bool(b.snapshot()["pending"]))
              await send(receiver, type="state")
              rx = (await receive(receiver))["pending"][0]
              self.assertTrue(rx["origin"].startswith("127.0.0.1:"))
              self.assertEqual(rx["destination"], f"{b.bind}:{b.port}")
              self.assertEqual(rx["ciphertext"], bytes(byte ^ 0x19 for byte in raw).hex())
              self.assertEqual(rx["recovered"]["hex"], bytes(byte ^ 0xD1 for byte in raw).hex())
              self.assertEqual(rx["recovered"]["decode_status"], "invalid_utf8")
              self.assertEqual(rx["auth"], "not_applicable")
              await send(receiver, type="echo", id=rx["id"])
              self.assertEqual((await receive(receiver))["type"], "accepted")
              await wait_until(lambda: a.history[0]["status"] == "echo_received")
              await send(client, type="state")
              tx = (await receive(client))["history"][0]
              self.assertEqual(tx["echo_ciphertext"], rx["ciphertext"])
              self.assertEqual(tx["recovered"]["hex"], raw.hex())
              self.assertTrue(tx["matches_original"])
              self.assertNotIn("key", tx)
              for ws, direction in ((client, "TX"), (receiver, "RX")):
                await send(ws, type="csv")
                reply = await receive(ws)
                row = next(csv.DictReader(io.StringIO(reply["content"])))
                self.assertEqual(row["sentido"], direction)
                self.assertEqual(row["cifrado_hex"], rx["ciphertext"])
                self.assertEqual(row["echo_hex"], rx["ciphertext"])
                self.assertEqual(row["autenticacion"], "not_applicable")
                if direction == "TX":
                  self.assertTrue(row["original"].startswith("'=México"))
                  self.assertEqual(row["recuperado_hex"], raw.hex())
                else:
                  self.assertEqual(row["estado_utf8"], "invalid_utf8")

  async def test_untrusted_origin_path_and_visitor(self):
    async with self.lab(5) as lab, owner_server(lab, TOKEN, (ORIGIN,), port=0) as server:
      for path, origin in (("/other", ORIGIN), ("/ws-crypto", "https://other.test")):
        with self.assertRaises(InvalidStatus):
          async with connect(self.uri(server, path), origin=origin):
            self.fail("handshake accepted")
      for action in ({"type": "tx", "ip": "127.0.0.1", "port": lab.port},
                     {"type": "auth", "token": "wrong"}, {"type": "csv"}):
        async with connect(self.uri(server), origin=ORIGIN) as visitor:
          await send(visitor, **action)
          with self.assertRaises(ConnectionClosedError) as closed:
            await visitor.recv()
          self.assertEqual(closed.exception.rcvd.code, 1008)
      self.assertFalse(lab.history)
      async with connect(self.uri(server), origin=ORIGIN) as client:
        await self.login(client)
        await send(client, type="tx", ip="192.168.5.5", port=7444,
                   algorithm="xor", message="No se debe conectar")
        self.assertEqual((await receive(client))["code"], "destination_not_allowed")

  async def test_wire_format_partial_line_and_return_on_same_socket(self):
    async with self.lab(0x2A) as lab:
      reader, writer = await asyncio.open_connection(lab.bind, lab.port)
      try:
        for part in (b"41", b"00", b"FF", b"\n"):
          writer.write(part)
          await writer.drain()
          await asyncio.sleep(0.005)
        await wait_until(lambda: bool(lab.snapshot()["pending"]))
        item = lab.snapshot()["pending"][0]
        self.assertEqual(item["recovered"]["hex"], "6b2ad5")
        lab.return_echo(item["id"])
        with self.assertRaisesRegex(LanError, "echo_not_pending"):
          lab.return_echo(item["id"])
        self.assertEqual(await asyncio.wait_for(reader.readline(), 1), b"4100ff\n")
      finally:
        writer.close()
        await writer.wait_closed()

  async def test_malformed_eof_timeout_and_real_crypto_error(self):
    async with self.lab(5, io_timeout=0.15, echo_timeout=0.15) as lab:
      for line, error in ((b"ab cd\n", "invalid_hex"), (b"ab\r\n", "invalid_hex"),
                          (b"abc\n", "invalid_hex"), (b"ab", "premature_eof"),
                          (b"a"*(MAX_HEX+2)+b"\n", "message_too_large"),
                          (b"ab\n", "timeout")):
        reader, writer = await asyncio.open_connection(lab.bind, lab.port)
        try:
          writer.write(line)
          await writer.drain()
          if error != "timeout":
            writer.write_eof()
          try:
            self.assertEqual(await asyncio.wait_for(reader.read(), 1), b"")
          except ConnectionResetError:
            pass
          self.assertEqual(lab.history[0]["error"], error)
        finally:
          writer.close()
          try:
            await writer.wait_closed()
          except ConnectionResetError:
            pass
      with patch.object(self.registry, "open", side_effect=CryptoLabError(Status.AUTH_FAILED)):
        reader, writer = await asyncio.open_connection(lab.bind, lab.port)
        writer.write(b"ab\n")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.read(), 1), b"")
        self.assertEqual(lab.history[0]["error"], "auth_failed")
        self.assertNotIn("recovered", lab.history[0])
        writer.close()
        await writer.wait_closed()

  async def test_tx_wire_and_changed_echo(self):
    frames = []

    async def other(reader, writer):
      try:
        frames.append(await reader.readuntil(b"\n"))
        writer.write(b"41\n")
        await writer.drain()
      finally:
        writer.close()
        await writer.wait_closed()

    async with self.lab(0x2A) as lab, await asyncio.start_server(other, "127.0.0.2", 0) as peer:
      port = peer.sockets[0].getsockname()[1]
      lab.transmit("127.0.0.2", port, "xor", "Hola")
      await wait_until(lambda: lab.history[0]["status"] == "echo_received")
      self.assertEqual(frames, [b"6245464b\n"])
      self.assertEqual(lab.history[0]["recovered"]["text"], "k")
      self.assertFalse(lab.history[0]["matches_original"])
      for message in ("", "é"*2049):
        with self.assertRaisesRegex(LanError, "invalid_message"):
          lab.transmit("127.0.0.2", port, "xor", message)

  async def test_full_length_and_connection_limit(self):
    async with self.lab(0x19, limit=1) as a, self.lab(0xC8, "127.0.0.2") as b:
      a.transmit(b.bind, b.port, "xor", "é"*2048)
      with self.assertRaisesRegex(LanError, "busy"):
        a.transmit(b.bind, b.port, "xor", "extra")
      await wait_until(lambda: bool(b.snapshot()["pending"]))
      pending = b.snapshot()["pending"][0]
      self.assertEqual(len(pending["ciphertext"]), MAX_HEX)
      b.return_echo(pending["id"])
      await wait_until(lambda: a.history[0]["status"] == "echo_received")
      self.assertTrue(a.history[0]["matches_original"])

  def test_csv_multiline_quotes_and_formula(self):
    row = {
      "id": 7, "date": "2026", "direction": "TX", "destination": "host",
      "algorithm": "xor", "status": "echo_received", "auth": "not_applicable",
      "original": {"text": '  =SUM("á")\nsegunda línea', "hex": "abcd"},
    }
    parsed = next(csv.DictReader(io.StringIO(export_csv([row]))))
    self.assertEqual(parsed["original"], "'" + row["original"]["text"])
    self.assertEqual(parsed["original_hex"], "abcd")
