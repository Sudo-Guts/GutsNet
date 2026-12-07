#!/usr/bin/env python3
"""Real peers, fragmented/tampered frames, durable nonce and config failures."""
import concurrent.futures
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from test_clients import tcp_service

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"

def exact(s, n):
    b = bytearray()
    while len(b) < n:
        chunk = s.recv(n-len(b))
        if not chunk:
            raise AssertionError("truncated frame")
        b.extend(chunk)
    return bytes(b)

def frame(s):
    h = exact(s, 24)
    return h + exact(s, struct.unpack("!I", h[8:12])[0]+16)

class EncryptedEcho(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.keys = Path(self.tmp.name)/"keys"
        self.state = Path(self.tmp.name)/"nonces"
        self.keys.write_bytes(os.urandom(32))
        self.state.touch()
        self.keys.chmod(0o600)
        self.state.chmod(0o600)
        self.env = dict(os.environ, GUTSNET_KEYS=str(self.keys),
                        GUTSNET_NONCE_STATE=str(self.state), GUTSNET_TRACE="0")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = subprocess.Popen([str(OUT/"echo_gcm_server"), str(self.port)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.stop_server)
        self.assertEqual(self.server.stdout.readline(), b"Echo GCM listo\n")

    def stop_server(self):
        if self.server.poll() is None:
            self.server.terminate()
        self.server.communicate(timeout=5)

    def client(self, data, port=None, env=None):
        return subprocess.run([str(OUT/"echo_gcm_client"), "127.0.0.1", str(port or self.port)],
            input=data, capture_output=True, timeout=40, env=env or self.env)

    def proxy(self, data, mutate=None, fragment=False, env=None):
        captured = []
        def relay(client, _):
            request = frame(client)
            captured.append(request)
            with socket.create_connection(("127.0.0.1", self.port), timeout=20) as upstream:
                if mutate and mutate[0] == "request":
                    b = bytearray(request); b[mutate[1]] ^= 1; request = bytes(b)
                if fragment:
                    for offset in range(0, len(request), 3):
                        upstream.sendall(request[offset:offset+3])
                else:
                    upstream.sendall(request)
                if mutate and mutate[0] == "request":
                    try:
                        self.assertEqual(upstream.recv(1), b"")
                    except ConnectionResetError:
                        pass
                    return
                response = frame(upstream)
                captured.append(response)
                if mutate:
                    b = bytearray(response); b[mutate[1]] ^= 1; response = bytes(b)
                for offset in range(0, len(response), 7 if fragment else len(response)):
                    client.sendall(response[offset:offset+(7 if fragment else len(response))])
        with tcp_service(relay) as port:
            result = self.client(data, port, env=env)
        return result, captured

    def test_binary_lengths_and_limit(self):
        for n in [0, 1, 15, 16, 17, 31, 257, 4097, 1024*1024]:
            data = bytes(i%256 for i in range(n))
            result = self.client(data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, data)
        result = self.client(b"x"*(1024*1024+1))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")

    def test_fragmented_frames_and_new_nonce(self):
        result, captured = self.proxy(b"fragmented"*70, fragment=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"fragmented"*70)
        self.assertNotEqual(captured[0][12:24], captured[1][12:24])
        self.assertNotIn(b"fragmented", captured[0])

    def test_tamper_both_directions_no_plaintext(self):
        for side in ["request", "response"]:
            for offset in [5, 12, 24, -1]:
                result, _ = self.proxy(b"authenticated", (side, offset))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")

    def test_trace_client_authentication_order_and_binary_stdout(self):
        env = dict(self.env, GUTSNET_TRACE="1")
        message = b"TRACE_MUST_NOT_LOG_PLAINTEXT\x00"
        result, captured = self.proxy(message, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, message)
        log = result.stderr
        self.assertIn(captured[0][12:24].hex().encode(), log)
        self.assertIn(captured[0][-16:].hex().encode(), log)
        self.assertIn(captured[0][24:-16].hex().encode(), log)
        self.assertNotIn(message[:-1], log)
        for key in [self.keys.read_bytes()[:16], self.keys.read_bytes()[16:]]:
            self.assertNotIn(key.hex().encode(), log)
        self.assertLess(log.index(b"autenticidad aun NO verificada"), log.index(b"Tag VALIDO"))
        self.assertLess(log.index(b"Tag VALIDO"), log.index(b"escribir texto en stdout"))
        result, _ = self.proxy(message, ("response", -1), env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"tag INVALIDO", result.stderr)
        self.assertNotIn(b"Tag VALIDO", result.stderr)
        self.assertNotIn(b"escribir texto en stdout", result.stderr)

    def test_trace_server_success_and_rejection(self):
        self.stop_server()
        self.server = subprocess.Popen([str(OUT/"echo_gcm_server"), str(self.port)],
            env=dict(self.env, GUTSNET_TRACE="1"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(self.server.stdout.readline(), b"Echo GCM listo\n")
        self.assertEqual(self.client(b"server trace").returncode, 0)
        result, _ = self.proxy(b"server trace", ("request", -1))
        self.assertNotEqual(result.returncode, 0)
        self.server.terminate()
        _, log = self.server.communicate(timeout=5)
        self.assertIn(b"[SERVIDOR] 3. Solicitud autenticada", log)
        self.assertIn(b"TX servidor->cliente", log)
        rejected = log.split(b"tag INVALIDO", 1)[1]
        self.assertIn(b"no se procesa ni devuelve texto plano", rejected)
        self.assertNotIn(b"TX servidor->cliente", rejected)
        self.assertNotIn(b"server trace", log)

    def test_bad_lengths_headers_eof(self):
        header = b"GNE1"+bytes([1, 0, 0, 0])+struct.pack("!I", 0)+bytes(12)
        cases = [b"", header[:5], header[:-1], header,
                 header[:8]+struct.pack("!I", 1024*1024+1)+header[12:],
                 b"BAD!"+header[4:], header[:4]+bytes([2])+header[5:],
                 header[:6]+bytes([1])+header[7:], header+bytes(15)]
        for wire in cases:
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall(wire); s.shutdown(socket.SHUT_WR)
                try:
                    self.assertEqual(s.recv(1), b"")
                except ConnectionResetError:
                    pass
        self.assertEqual(self.client(b"still alive").returncode, 0)

    def test_wrong_keys_and_file_permissions(self):
        other = Path(self.tmp.name)/"other"
        other.write_bytes(os.urandom(32)); other.chmod(0o600)
        env = dict(self.env, GUTSNET_KEYS=str(other))
        result = self.client(b"secret", env=env)
        self.assertNotEqual(result.returncode, 0); self.assertEqual(result.stdout, b"")
        for mode in [0o644, 0o600]:
            self.keys.chmod(mode)
            if mode == 0o600:
                self.keys.write_bytes(bytes(32))  # Reject identical directional keys.
            self.assertNotEqual(self.client(b"x").returncode, 0)

    def test_key_length_symlink_and_exhausted_ledger(self):
        link = Path(self.tmp.name)/"link"
        link.symlink_to(self.keys)
        self.assertNotEqual(self.client(b"x", env=dict(self.env, GUTSNET_KEYS=str(link))).returncode, 0)
        original = self.keys.read_bytes()
        self.keys.write_bytes(original[:-1])
        self.assertNotEqual(self.client(b"x").returncode, 0)
        self.keys.write_bytes(original)
        with self.state.open("wb") as f:
            f.truncate(28*65536)
        self.assertNotEqual(self.client(b"x").returncode, 0)

    def test_original_servers_regression(self):
        for service in ["echo_tcp", "echo_udp", "daytime_tcp", "daytime_udp"]:
            kind = socket.SOCK_DGRAM if service.endswith("udp") else socket.SOCK_STREAM
            with socket.socket(socket.AF_INET, kind) as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            server = subprocess.Popen([str(OUT/(service+"_server")), str(port)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                self.assertIn(b"escuchando", server.stdout.readline())
                with socket.socket(socket.AF_INET, kind) as peer:
                    peer.settimeout(3); peer.connect(("127.0.0.1", port))
                    if service.startswith("echo"):
                        peer.sendall(b"original\x00echo")
                        if kind == socket.SOCK_STREAM:
                            self.assertEqual(exact(peer, 13), b"original\x00echo")
                        else:
                            self.assertEqual(peer.recv(1024), b"original\x00echo")
                    else:
                        if kind == socket.SOCK_DGRAM:
                            peer.send(b"?")
                        self.assertTrue(peer.recv(1024).endswith(b"\r\n"))
            finally:
                server.terminate(); server.communicate(timeout=5)

    def test_ledger_restart_concurrency_and_corruption(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.client, [b"parallel"]*8))
        self.assertTrue(all(r.returncode == 0 for r in results))
        before = self.state.read_bytes()
        self.assertEqual(len(before), 16*28)
        self.assertEqual(len({before[i:i+28] for i in range(0, len(before), 28)}), 16)
        # Restart the server too; durable reservations must remain intact.
        self.stop_server()
        self.server = subprocess.Popen([str(OUT/"echo_gcm_server"), str(self.port)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(self.server.stdout.readline(), b"Echo GCM listo\n")
        # Fresh client process must append instead of resetting history.
        self.assertEqual(self.client(b"restart").returncode, 0)
        self.assertTrue(self.state.read_bytes().startswith(before))
        with self.state.open("ab") as f:
            f.write(b"broken")
        self.assertNotEqual(self.client(b"fail closed").returncode, 0)
        self.state.unlink()
        self.assertNotEqual(self.client(b"missing state").returncode, 0)

if __name__ == "__main__":
    unittest.main(verbosity=2)
