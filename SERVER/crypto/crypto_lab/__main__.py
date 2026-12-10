"""Run the owner WebSocket and explicitly configured LAN listener."""

import asyncio
import os
import re
import signal
import sys
from urllib.parse import urlsplit

from .ciphers import CipherRegistry
from .lan import LanLab
from .native import NativeLibrary
from .websocket import owner_server


def https_origin(value: str) -> bool:
  parts = urlsplit(value)
  return (parts.scheme == "https" and bool(parts.hostname) and parts.username is None
          and not (parts.path or parts.query or parts.fragment))


async def main() -> None:
  token = os.environ["GUTSNET_OWNER_TOKEN"]
  origins = tuple(os.environ["GUTSNET_WEB_ORIGINS"].split())
  key = os.environ["GUTSNET_XOR_KEY_HEX"]
  if (not origins or not all(https_origin(origin) for origin in origins)
      or not re.fullmatch(r"[0-9a-fA-F]{2}", key)):
    raise ValueError("invalid origin or XOR key")
  ws_port = int(os.environ.get("GUTSNET_WS_PORT", "8766"))
  rx_port = int(os.environ["GUTSNET_RX_PORT"])
  if not (1 <= rx_port <= 65535 and 1 <= ws_port <= 65535):
    raise ValueError("invalid port")
  registry = CipherRegistry(NativeLibrary(os.environ.get("GUTSNET_CRYPTO_LIB")))
  lab = LanLab(registry, bytes.fromhex(key), bind=os.environ["GUTSNET_RX_IP"],
               port=rx_port, peers=tuple(os.environ["GUTSNET_PEERS"].split()))
  stop = asyncio.Event()
  for sig in (signal.SIGTERM, signal.SIGINT):
    asyncio.get_running_loop().add_signal_handler(sig, stop.set)
  async with lab, owner_server(lab, token, origins, port=ws_port):
    print(f"GutsNet Crypto RX {lab.bind}:{lab.port}, WS 127.0.0.1:{ws_port}", flush=True)
    await stop.wait()


if __name__ == "__main__":
  try:
    asyncio.run(main())
  except (KeyError, ValueError, OSError):
    sys.exit("GutsNet Crypto: revise configuracion, biblioteca nativa y puertos.")
