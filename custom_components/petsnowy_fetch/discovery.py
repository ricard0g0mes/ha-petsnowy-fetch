"""Descoberta LAN dos dispositivos Tuya (port de Tuya/LanDiscovery.cs).

Escuta os broadcasts UDP 6666 (texto) e 6667 (AES-ECB) durante alguns
segundos e devolve um mapa devId/gwId/uuid → IP local.

Notas para o Home Assistant:
* Se o LocalTuya / Tuya Local já estiverem a escutar estas portas, o bind é
  feito com SO_REUSEADDR/SO_REUSEPORT; se mesmo assim falhar, a porta é
  ignorada (a descoberta é sempre opcional).
* Em Docker sem `network_mode: host` os broadcasts não chegam ao contentor.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import socket
from typing import Any

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import DISCOVERY_TIMEOUT, UDP_KEY_SEED, UDP_PORTS

_LOGGER = logging.getLogger(__name__)

UDP_KEY = hashlib.md5(UDP_KEY_SEED).digest()  # noqa: S324 - exigido pelo protocolo
_ID_RE = re.compile(r'"(?:gwId|devId|id)"\s*:\s*"([a-zA-Z0-9]+)"')


# --------------------------------------------------------------------------- #
# Parsing (funções puras, testáveis)
# --------------------------------------------------------------------------- #
def _try_add_json(text: str, results: list[str]) -> None:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return
    sl = text[start : end + 1]
    if "gwId" in sl or "devId" in sl or '"id"' in sl:
        results.append(sl)


def _try_decrypt_to_json(data: bytes, results: list[str]) -> None:
    if len(data) % 16:
        trim = len(data) - (len(data) % 16)
        if trim < 16:
            return
        data = data[:trim]
    try:
        dec = Cipher(algorithms.AES(UDP_KEY), modes.ECB()).decryptor()  # noqa: S305
        padded = dec.update(data) + dec.finalize()
        unpadder = sym_padding.PKCS7(128).unpadder()
        plain = unpadder.update(padded) + unpadder.finalize()
    except ValueError:
        return
    _try_add_json(plain.decode("utf-8", "ignore").strip("\0 "), results)


def _candidate_payloads(buf: bytes) -> list[str]:
    results: list[str] = []
    _try_add_json(buf.decode("utf-8", "ignore"), results)  # JSON em claro
    _try_decrypt_to_json(buf, results)  # buffer inteiro AES-ECB (legado)

    # Frame 55AA: prefix(4)+seq(4)+cmd(4)+len(4)+ret(4)+payload+crc(4)+suffix(4)
    if len(buf) > 28 and buf[:4] == b"\x00\x00\x55\xaa":
        payload_len = int.from_bytes(buf[12:16], "big")
        if 0 < payload_len < len(buf):
            start = 20
            length = min(payload_len, len(buf) - start - 8)
            if length > 0:
                payload = buf[start : start + length]
                _try_add_json(payload.decode("utf-8", "ignore"), results)
                _try_decrypt_to_json(payload, results)
        _try_decrypt_to_json(buf[20:-8], results)
    return results


def extract_device_ids(buf: bytes) -> set[str]:
    """Extrai os identificadores de dispositivo de um pacote UDP."""
    ids: set[str] = set()
    for text in _candidate_payloads(buf):
        try:
            obj: Any = json.loads(text)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        for key in ("gwId", "devId", "id", "uuid"):
            value = obj.get(key)
            if isinstance(value, str) and len(value.strip()) >= 8:
                ids.add(value)
    for match in _ID_RE.finditer(buf.decode("utf-8", "ignore")):
        ids.add(match.group(1))
    return ids


# --------------------------------------------------------------------------- #
# Escuta UDP
# --------------------------------------------------------------------------- #
class _Protocol(asyncio.DatagramProtocol):
    def __init__(self, found: dict[str, str]) -> None:
        self._found = found

    def datagram_received(self, data: bytes, addr: tuple[str | Any, int]) -> None:
        ip = addr[0]
        if not isinstance(ip, str) or ip.startswith("127.") or ":" in ip:
            return
        for device_id in extract_device_ids(data):
            self._found[device_id] = ip


def _make_socket(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.setblocking(False)
    try:
        sock.bind(("", port))
    except OSError:
        sock.close()
        raise
    return sock


async def async_discover_lan_ips(timeout: float = DISCOVERY_TIMEOUT) -> dict[str, str]:
    """Escuta broadcasts Tuya durante `timeout` segundos."""
    loop = asyncio.get_running_loop()
    found: dict[str, str] = {}
    transports: list[asyncio.BaseTransport] = []
    try:
        for port in UDP_PORTS:
            try:
                sock = _make_socket(port)
            except OSError as err:
                _LOGGER.debug("Não foi possível escutar UDP %s: %s", port, err)
                continue
            transport, _ = await loop.create_datagram_endpoint(
                lambda: _Protocol(found), sock=sock
            )
            transports.append(transport)
        if transports:
            await asyncio.sleep(timeout)
    finally:
        for transport in transports:
            transport.close()
    _LOGGER.debug("Descoberta LAN: %s dispositivo(s)", len(found))
    return found
