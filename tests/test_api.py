"""Testes ao protocolo: servidor Tuya simulado que valida assinatura e cifra."""

import base64
import gzip
import json
import socket
import struct

import pytest
from aiohttp import web
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from custom_components.petsnowy_fetch import api, const, discovery

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=1024)
SIGNER = api.TuyaSigner(const.APP_ID, const.APP_SECRET, const.CERT_SHA256_HEX, const.APP_KEY, const.PACKAGE)


def test_signer_basics():
    assert api.TuyaSigner.colon_hex("ab:cd12") == "AB:CD:12"
    assert len(SIGNER.channel_key()) == 8
    k = SIGNER.derive_key("req", None)
    assert len(k) == 16 and k != SIGNER.derive_key("req", "ecode")
    assert api.stable_device_id("x@y.pt ") == api.stable_device_id("x@y.pt")
    assert len(api.stable_device_id("a")) == 44


def test_canonical_string():
    p = {"z": "1", "a": "act", "v": "1.0", "sid": "", "postData": "abc", "time": "5"}
    s = api.canonical_string(p)
    assert s == f"a=act||postData={api.swap_md5('abc')}||time=5||v=1.0"


def test_encrypt_roundtrip_and_gzip():
    key = b"0123456789abcdef"
    enc = api.encrypt_payload(key, {"a": 1})
    assert api.decrypt_payload(key, enc) == {"a": 1}
    nonce = b"\x01" * 12
    gz = base64.b64encode(nonce + AESGCM(key).encrypt(nonce, gzip.compress(b'{"b":2}'), None)).decode()
    assert api.decrypt_payload(key, gz) == {"b": 2}


def test_private_ip():
    assert api.is_private_lan_ip("192.168.1.5")
    assert api.is_private_lan_ip("172.20.0.1")
    assert not api.is_private_lan_ip("172.32.0.1")
    assert not api.is_private_lan_ip("8.8.8.8")
    assert not api.is_private_lan_ip(None)


class FakeTuya:
    """Valida 'sign', decifra postData com a chave derivada e responde cifrado."""

    def __init__(self, password="segredo", gzip_resp=True):
        self.password = password
        self.gzip_resp = gzip_resp
        self.ecode = "ECODE123"
        self.calls = []

    async def handle(self, request):
        form = dict(await request.post())
        params = {k: v for k, v in form.items() if k != "sign"}
        assert form["sign"] == SIGNER.sign(api.canonical_string(params)), "assinatura inválida"
        ecode = self.ecode if "sid" in form else None
        key = SIGNER.derive_key(form["requestId"], ecode)
        payload = api.decrypt_payload(key, form["postData"])
        action = form["a"]
        self.calls.append(action)
        if action == "thing.m.user.username.token.get":
            n = RSA_KEY.public_key().public_numbers()
            result = {"success": True, "result": {"publicKey": str(n.n), "exponent": str(n.e), "token": "TK"}}
        elif action == "thing.m.user.email.password.login":
            md5 = RSA_KEY.decrypt(bytes.fromhex(payload["passwd"]), padding.PKCS1v15()).decode()
            import hashlib
            if md5 != hashlib.md5(self.password.encode()).hexdigest() or payload["token"] != "TK":
                result = {"success": False, "errorCode": "USER_PASSWD_WRONG", "errorMsg": "wrong"}
            else:
                result = {"success": True, "result": {"sid": "SID1", "ecode": self.ecode, "uid": "UID1"}}
        elif action == "m.life.home.space.list":
            assert form["sid"] == "SID1" and form["deviceId"] == "UID1"
            result = {"success": True, "result": [{"gid": 111, "name": "Casa"}]}
        elif action == "m.life.my.group.device.list":
            assert payload == {"gid": "111"}
            result = {"success": True, "result": [
                {"devId": "bf1234567890abcdef", "localKey": "k3y!", "name": "Snow+", "isOnline": True,
                 "ip": "85.1.2.3", "uuid": "uuid0001", "productId": "pid"},
                {"devId": "bf1234567890abcdef", "localKey": "k3y!", "name": "dup"},
                {"devId": "nokey"},
            ]}
        else:
            return web.json_response({"errorCode": "UNKNOWN_API", "errorMsg": "x"})
        body = json.dumps(result).encode()
        if self.gzip_resp:
            body = gzip.compress(body)
        nonce = b"\x02" * 12
        return web.json_response({"result": base64.b64encode(nonce + AESGCM(key).encrypt(nonce, body, None)).decode(), "success": True})


@pytest.fixture
async def fake(socket_enabled, aiohttp_client, monkeypatch):
    srv = FakeTuya()
    app = web.Application()
    app.router.add_post("/api.json", srv.handle)
    client = await aiohttp_client(app)
    url = str(client.make_url("/api.json"))
    monkeypatch.setattr(const, "ENDPOINTS", (url,))
    return srv, client.session


async def test_login_and_devices(fake):
    srv, session = fake
    c = api.PetsnowyClient(session, "x@y.pt", "segredo", "+351")
    await c.async_login()
    assert c.uid == "UID1"
    devs = await c.async_get_devices()
    assert len(devs) == 1
    d = devs[0]
    assert (d.device_id, d.local_key, d.name, d.online, d.local_ip) == ("bf1234567890abcdef", "k3y!", "Snow+", True, None)
    merged = api.PetsnowyClient.merge_lan_ips(devs, {"uuid0001": "192.168.1.50"})
    assert merged[0].local_ip == "192.168.1.50"
    assert merged[0].as_dict()["protocol"] == "3.3"


async def test_wrong_password(fake):
    srv, session = fake
    c = api.PetsnowyClient(session, "x@y.pt", "errada", "351")
    with pytest.raises(api.PetsnowyAuthError):
        await c.async_login()
    assert not c.logged_in


def _udp_frame(obj):
    data = json.dumps(obj).encode()
    p = sym_padding.PKCS7(128).padder()
    data = p.update(data) + p.finalize()
    enc = Cipher(algorithms.AES(discovery.UDP_KEY), modes.ECB()).encryptor()
    payload = enc.update(data) + enc.finalize()
    body = b"\x00\x00\x00\x00" + payload + b"\x00\x00\x00\x00" + b"\x00\x00\xaa\x55"
    return b"\x00\x00\x55\xaa" + struct.pack(">III", 0, 0x13, len(body)) + body


def test_discovery_parsing():
    frame = _udp_frame({"ip": "192.168.1.50", "gwId": "bf1234567890abcdef", "version": "3.3"})
    assert "bf1234567890abcdef" in discovery.extract_device_ids(frame)
    clear = b'{"gwId":"bfclear12345","ip":"x"}'
    assert "bfclear12345" in discovery.extract_device_ids(clear)
    assert discovery.extract_device_ids(b"lixo") == set()


async def test_discovery_listen(socket_enabled, monkeypatch):
    monkeypatch.setattr(discovery, "UDP_PORTS", (46667,))
    import asyncio
    task = asyncio.create_task(discovery.async_discover_lan_ips(0.5))
    await asyncio.sleep(0.1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(_udp_frame({"gwId": "bf1234567890abcdef"}), ("127.0.0.1", 46667))
    s.close()
    found = await task
    assert found == {}  # loopback é ignorado, como no original
