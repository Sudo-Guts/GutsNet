#!/usr/bin/env python3
"""XOR demonstration and its limitations, using real localhost connections."""
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import unittest
from test_clients import tcp_service

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
MAX = 1024*1024

def exact(peer, n):
    data = bytearray()
    while len(data) < n:
        block = peer.recv(n-len(data))
        if not block:
            raise AssertionError("truncated frame")
        data.extend(block)
    return bytes(data)

def packet(data):
    return b"GNX1"+struct.pack("!I", len(data))+data

def receive(peer):
    header = exact(peer, 8)
    assert header[:4] == b"GNX1"
    return exact(peer, struct.unpack("!I", header[4:])[0])

class XorEcho(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = Path(self.tmp.name)/"xor.key"
        self.key.write_bytes(bytes([42])); self.key.chmod(0o600)
        self.env = dict(os.environ, GUTSNET_XOR_KEY=str(self.key))
        # Discard unrelated AES settings: XOR must work independently.
        self.env.pop("GUTSNET_KEYS", None)
        self.env.pop("GUTSNET_NONCE_STATE", None)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]
        # Logs are deliberately verbose; use a file to avoid a blocked pipe.
        self.log = tempfile.TemporaryFile()
        self.addCleanup(self.log.close)
        self.server = subprocess.Popen([str(OUT/"echo_xor_server"), str(self.port)],
            env=self.env, stdout=subprocess.PIPE, stderr=self.log)
        self.addCleanup(self.stop)
        self.assertEqual(self.server.stdout.readline(), b"Echo XOR listo\n")

    def stop(self):
        if self.server.poll() is None:
            self.server.terminate()
        self.server.communicate(timeout=5)

    def client(self, data, port=None, env=None):
        return subprocess.run([str(OUT/"echo_xor_client"), "127.0.0.1", str(port or self.port)],
            input=data, capture_output=True, timeout=10, env=env or self.env)

    def test_visible_path_and_wire_ciphertext(self):
        captured = []
        def relay(peer, _):
            cipher = receive(peer); captured.append(cipher)
            with socket.create_connection(("127.0.0.1", self.port), timeout=3) as upstream:
                upstream.sendall(packet(cipher))
                reply = receive(upstream); captured.append(reply)
                peer.sendall(packet(reply))
        with tcp_service(relay) as port:
            result = self.client(b"Hola", port)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"Hola")
        self.assertEqual(captured, [bytes.fromhex("62 45 46 4B")]*2)
        self.assertIn(b'Mensaje original (4 bytes): "Hola"', result.stderr)
        self.assertIn(b"62 45 46 4B", result.stderr)
        self.assertIn(b'Mensaje descifrado (4 bytes): "Hola"', result.stderr)
        self.assertLess(result.stderr.index(b"Cifrando:"), result.stderr.index(b"Descifrando:"))
        self.stop(); self.log.seek(0); log = self.log.read()
        self.assertIn(b"Mensaje cifrado recibido", log)
        self.assertIn(b'Mensaje descifrado (4 bytes): "Hola"', log)
        self.assertIn(b"Respuesta cifrada", log)
        self.assertLess(log.index(b"Descifrando:"), log.index(b"Cifrando respuesta:"))

    def test_binary_empty_and_size_limits(self):
        for n in [0, 1, 15, 16, 17, 257, 4097, MAX]:
            data = bytes(i%256 for i in range(n))
            result = self.client(data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, data)
            self.assertLess(len(result.stderr), 5000)
        result = self.client(b"x"*(MAX+1))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")

    def test_fragmented_request_and_response(self):
        data = b"fragmented\x00message"
        cipher = bytes(c^42 for c in data)
        with socket.create_connection(("127.0.0.1", self.port), timeout=3) as s:
            for b in packet(cipher):
                s.sendall(bytes([b]))
            self.assertEqual(receive(s), cipher)
        def fragmented(peer, _):
            response = packet(receive(peer))
            for b in response:
                peer.sendall(bytes([b]))
        with tcp_service(fragmented) as port:
            result = self.client(data, port)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, data)

    def test_invalid_frames_and_eof(self):
        wires = [b"", b"GNX", b"BAD!"+bytes(4), packet(b"abc")[:-1],
                 b"GNX1"+struct.pack("!I", MAX+1), b"GNX1"+bytes(3)]
        for wire in wires:
            with socket.create_connection(("127.0.0.1", self.port), timeout=3) as s:
                s.sendall(wire); s.shutdown(socket.SHUT_WR)
                try:
                    self.assertEqual(s.recv(1), b"")
                except ConnectionResetError:
                    pass
        self.assertEqual(self.client(b"still alive").returncode, 0)

    def test_invalid_or_truncated_reply(self):
        for reply in [b"", b"BAD!"+bytes(4), packet(b"abc")[:-1]]:
            def bad(peer, _, wire=reply):
                receive(peer); peer.sendall(wire)
            with tcp_service(bad) as port:
                result = self.client(b"hello", port)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")

    def test_configuration_rejected(self):
        for contents in [b"", b"\x00", b"too long"]:
            self.key.write_bytes(contents)
            result = self.client(b"x")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"Clave XOR invalida", result.stderr)
        self.key.write_bytes(bytes([42])); self.key.chmod(0o644)
        self.assertNotEqual(self.client(b"x").returncode, 0)
        self.key.chmod(0o600)
        link = Path(self.tmp.name)/"link"; link.symlink_to(self.key)
        self.assertNotEqual(self.client(b"x", env=dict(self.env, GUTSNET_XOR_KEY=str(link))).returncode, 0)
        missing = dict(self.env); missing.pop("GUTSNET_XOR_KEY")
        self.assertNotEqual(self.client(b"x", env=missing).returncode, 0)
        self.assertNotEqual(self.client(b"x", port=65536).returncode, 0)

    def test_terminal_control_bytes_are_escaped(self):
        message = b'\x1b[31m\n"\\'
        result = self.client(message)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, message)
        self.assertNotIn(b"\x1b", result.stderr)
        self.assertIn(b"\\x1B", result.stderr)

    def test_wrong_key_is_not_detectable_by_roundtrip(self):
        # Explicitly prove the limitation instead of promising authentication.
        other = Path(self.tmp.name)/"other.key"
        other.write_bytes(bytes([43])); other.chmod(0o600)
        result = self.client(b"Hola", env=dict(self.env, GUTSNET_XOR_KEY=str(other)))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"Hola")
        self.stop(); self.log.seek(0)
        self.assertIn(b'Mensaje descifrado (4 bytes): "Inm`"', self.log.read())

if __name__ == "__main__":
    unittest.main(verbosity=2)
