"""Cliente da API móvel Tuya para a conta PetSnowy.

Port direto de Tuya/TuyaSigner.cs e Tuya/TuyaMobileClient.cs.
Não depende do Home Assistant (só aiohttp + cryptography), para poder ser
usado/testado isoladamente.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from typing import Any

import aiohttp
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import const

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=25)

SIGN_KEYS = frozenset(
    {
        "a", "appVersion", "chKey", "clientId", "deviceId", "et", "h5",
        "h5Token", "lang", "lat", "lon", "n4h5", "os", "postData", "requestId",
        "sid", "sp", "time", "ttid", "v",
    }
)


# --------------------------------------------------------------------------- #
# Erros
# --------------------------------------------------------------------------- #
class PetsnowyError(Exception):
    """Erro genérico da API."""


class PetsnowyAuthError(PetsnowyError):
    """Credenciais rejeitadas pela cloud."""


class PetsnowyConnectionError(PetsnowyError):
    """Falha de rede / endpoint indisponível."""


# --------------------------------------------------------------------------- #
# Modelo
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class DeviceRecord:
    """Equivalente a DeviceRecord.cs."""

    device_id: str
    local_key: str
    name: str | None = None
    local_ip: str | None = None  # IP LAN (nunca o IP público da cloud)
    uuid: str | None = None
    online: bool | None = None
    product_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["protocol"] = const.PROTOCOL_VERSION
        return data


# --------------------------------------------------------------------------- #
# Assinatura / derivação de chaves (TuyaSigner.cs)
# --------------------------------------------------------------------------- #
def _hmac_hex(key: bytes, msg: str) -> str:
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()


class TuyaSigner:
    """Assinatura HMAC e derivação de chaves AES por pedido."""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        cert_sha256_hex: str,
        app_key: str,
        package: str,
    ) -> None:
        self._app_id = app_id
        self._app_secret = app_secret
        self._cert = cert_sha256_hex
        self._app_key = app_key
        self._package = package

    @staticmethod
    def colon_hex(cert_sha256_hex: str) -> str:
        h = cert_sha256_hex.replace(":", "").strip()
        return ":".join(h[i : i + 2].upper() for i in range(0, len(h) - 1, 2))

    def cert_msg(self) -> str:
        return f"{self._package}_{self.colon_hex(self._cert)}"

    def global_material(self) -> str:
        return f"{self.cert_msg()}_{self._app_key}_{self._app_secret}"

    def sign(self, canonical: str) -> str:
        signing_key = hashlib.sha256(self.global_material().encode()).digest()
        return _hmac_hex(signing_key, canonical)

    def derive_key(self, request_id: str, ecode: str | None) -> bytes:
        g = self.global_material()
        message = f"{g}_{ecode}" if ecode else g
        return _hmac_hex(request_id.encode(), message)[:16].encode("ascii")

    def channel_key(self) -> str:
        return _hmac_hex(self._app_id.encode(), self.cert_msg())[8:16]


# --------------------------------------------------------------------------- #
# Utilitários (privados em TuyaMobileClient.cs)
# --------------------------------------------------------------------------- #
def walk(node: Any) -> Iterator[dict[str, Any]]:
    """Percorre recursivamente todos os objetos JSON."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def _s(value: Any) -> str | None:
    """Equivalente a JsonNode?.ToString() (bool → 'true'/'false')."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def _first(obj: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = _s(obj.get(key))
        if value is not None:
            return value
    return None


def is_private_lan_ip(ip: str | None) -> bool:
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return False
    if addr.version != 4:
        return False
    b = addr.packed
    return (
        b[0] == 10
        or (b[0] == 172 and 16 <= b[1] <= 31)
        or (b[0] == 192 and b[1] == 168)
        or (b[0] == 169 and b[1] == 254)
    )


def stable_device_id(username: str) -> str:
    material = f"{const.PACKAGE}|{const.APP_ID}|{username.strip()}".encode()
    return hashlib.sha256(material).hexdigest()[:44]


def swap_md5(value: str) -> str:
    d = hashlib.md5(value.encode()).hexdigest()  # noqa: S324 - exigido pelo protocolo
    return d[8:16] + d[0:8] + d[24:32] + d[16:24]


def canonical_string(params: dict[str, str]) -> str:
    parts: list[str] = []
    for key in sorted(params):  # ordenação ordinal, como StringComparer.Ordinal
        if key not in SIGN_KEYS:
            continue
        value = params[key]
        if not value:
            continue
        if key == "postData":
            value = swap_md5(value)
        parts.append(f"{key}={value}")
    return "||".join(parts)


def encrypt_payload(key: bytes, payload: dict[str, Any]) -> str:
    body = json.dumps(payload, separators=(",", ":")).encode()
    nonce = os.urandom(12)
    # AESGCM devolve cipher||tag → empacotado como nonce||cipher||tag
    return base64.b64encode(nonce + AESGCM(key).encrypt(nonce, body, None)).decode()


def decrypt_payload(key: bytes, value: str) -> Any:
    raw = base64.b64decode(value)
    plain = AESGCM(key).decrypt(raw[:12], raw[12:], None)
    try:
        plain = gzip.decompress(plain)
    except (OSError, EOFError):
        pass  # não vinha em gzip
    return json.loads(plain.decode())


def rsa_encrypt_password(password: str, token: dict[str, Any]) -> str:
    # A Tuya devolve publicKey/exponent como inteiros decimais (não hex).
    modulus = int(str(token["publicKey"]).strip())
    exponent = int(str(token["exponent"]).strip())
    digest = hashlib.md5(password.encode()).hexdigest().encode("ascii")  # noqa: S324
    public_key = rsa.RSAPublicNumbers(exponent, modulus).public_key()
    return public_key.encrypt(digest, padding.PKCS1v15()).hex()


def _raise_if_business_error(node: Any, context: str) -> None:
    for c in walk(node):
        success = c.get("success")
        code = _first(c, "errorCode", "code")
        msg = _first(c, "errorMsg", "msg")
        if success is False:
            raise PetsnowyAuthError(f"Tuya {context} falhou ({code}): {msg}")
        if code and code not in ("0", "OK") and "sid" not in c and "ecode" not in c:
            raise PetsnowyAuthError(f"Tuya {context} falhou ({code}): {msg}")


def _require_login(node: Any) -> tuple[str, str, str, str | None]:
    for c in walk(node):
        sid = _first(c, "sid", "session", "sessionId")
        ecode = _first(c, "ecode", "eCode", "encryptCode")
        uid = _first(c, "uid", "userId")
        if not sid or not ecode or not uid:
            continue
        endpoint: str | None = None
        domain = c.get("domain")
        if isinstance(domain, dict) and domain.get("mobileApiUrl") is not None:
            endpoint = str(domain["mobileApiUrl"]).rstrip("/") + "/api.json"
        elif c.get("mobileApiUrl") is not None:
            endpoint = str(c["mobileApiUrl"]).rstrip("/") + "/api.json"
        return sid, ecode, uid, endpoint
    raise PetsnowyAuthError("Login sem sid/ecode/uid.")


# --------------------------------------------------------------------------- #
# Cliente (TuyaMobileClient.cs)
# --------------------------------------------------------------------------- #
class PetsnowyClient:
    """Cliente assíncrono da API móvel Tuya com o perfil da app PetSnowy."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        country_code: str,
    ) -> None:
        self._http = session
        self._email = email.strip()
        self._password = password
        self._country = country_code.strip().lstrip("+")
        self._signer = TuyaSigner(
            const.APP_ID,
            const.APP_SECRET,
            const.CERT_SHA256_HEX,
            const.APP_KEY,
            const.PACKAGE,
        )
        self._install_device_id = stable_device_id(self._email)
        self._url = const.ENDPOINTS[0]
        self._sid: str | None = None
        self._ecode: str | None = None
        self._uid: str | None = None

    @property
    def uid(self) -> str | None:
        return self._uid

    @property
    def logged_in(self) -> bool:
        return bool(self._sid)

    def reset_session(self) -> None:
        self._sid = self._ecode = self._uid = None

    # ---- autenticação -------------------------------------------------------
    async def async_login(self) -> None:
        """Login por email; tenta cada região até uma aceitar."""
        self.reset_session()
        last: Exception | None = None
        auth_error: PetsnowyAuthError | None = None
        for endpoint in const.ENDPOINTS:
            self._url = endpoint
            try:
                token = await self._get_login_token()
                login = await self._call(
                    "thing.m.user.email.password.login",
                    "3.0",
                    {
                        "countryCode": self._country,
                        "email": self._email,
                        "passwd": rsa_encrypt_password(self._password, token),
                        "options": '{"group":1,"mfaCode":""}',
                        "token": str(token["token"]),
                        "ifencrypt": 1,
                    },
                )
                _raise_if_business_error(login, "login")
                sid, ecode, uid, ep = _require_login(login)
                self._sid, self._ecode, self._uid = sid, ecode, uid
                if ep:
                    self._url = ep
                _LOGGER.debug("Login PetSnowy OK em %s", self._url)
                return
            except PetsnowyAuthError as err:
                auth_error = err
                last = err
            except PetsnowyError as err:
                last = err
            _LOGGER.debug("Login falhou em %s: %s", endpoint, last)

        self.reset_session()
        if auth_error is not None:
            raise auth_error
        raise last or PetsnowyConnectionError("Login falhou em todos os endpoints.")

    async def _get_login_token(self) -> dict[str, Any]:
        envelope = await self._call(
            "thing.m.user.username.token.get",
            "2.0",
            {"countryCode": self._country, "username": self._email, "isUid": False},
        )
        for c in walk(envelope):
            if (
                c.get("publicKey") is not None
                and c.get("exponent") is not None
                and c.get("token") is not None
            ):
                return c
        raise PetsnowyError("Token de login inválido.")

    # ---- dispositivos -------------------------------------------------------
    async def async_get_devices(self) -> list[DeviceRecord]:
        """Lista os dispositivos (Device ID + Local Key) de todas as casas.

        Não faz descoberta LAN — ver discovery.async_discover_lan_ips().
        """
        if not self._sid:
            raise PetsnowyError("Sessão não autenticada.")

        homes = await self._call("m.life.home.space.list", "1.0", {})
        gids: list[str] = []
        for obj in walk(homes):
            gid = _first(obj, "gid", "groupId", "homeId")
            if gid and gid.strip() and gid not in gids:
                gids.append(gid)

        records: dict[tuple[str, str], DeviceRecord] = {}
        for gid in gids:
            response = await self._call(
                "m.life.my.group.device.list", "2.2", {"gid": gid}
            )
            for obj in walk(response):
                local_key = _first(obj, "localKey", "local_key")
                device_id = _first(obj, "devId", "deviceId", "id")
                if not local_key or not device_id:
                    continue

                online: bool | None = None
                for k in ("isOnline", "cloudOnline"):
                    if isinstance(obj.get(k), bool):
                        online = obj[k]
                        break

                # Ignora o "ip" da cloud (é o IP público WAN, inútil para o HA).
                lan = _first(obj, "lanIp", "localIp")
                if not is_private_lan_ip(lan):
                    lan = None

                records.setdefault(
                    (device_id, local_key),
                    DeviceRecord(
                        device_id=device_id,
                        local_key=local_key,
                        name=_s(obj.get("name")),
                        local_ip=lan,
                        uuid=_s(obj.get("uuid")),
                        online=online,
                        product_id=_first(obj, "productId", "product_id"),
                    ),
                )
        return list(records.values())

    @staticmethod
    def merge_lan_ips(
        devices: list[DeviceRecord], lan_map: dict[str, str]
    ) -> list[DeviceRecord]:
        """Aplica o mapa devId/uuid → IP obtido por UDP."""
        if not lan_map:
            return devices
        merged: list[DeviceRecord] = []
        for d in devices:
            ip = lan_map.get(d.device_id) or (lan_map.get(d.uuid) if d.uuid else None)
            merged.append(replace(d, local_ip=ip) if ip else d)
        return merged

    # ---- transporte ---------------------------------------------------------
    async def _call(self, action: str, version: str, payload: dict[str, Any]) -> Any:
        request_id = str(uuid.uuid4())
        key = self._signer.derive_key(request_id, self._ecode)

        params: dict[str, str] = {
            "a": action,
            "v": version,
            "clientId": const.APP_ID,
            "os": "Android",
            "appVersion": const.APP_VERSION,
            "channel": const.CHANNEL,
            "osSystem": const.OS_SYSTEM,
            "sdkVersion": const.SDK_VERSION,
            "deviceCoreVersion": const.DEVICE_CORE_VERSION,
            "platform": const.PLATFORM,
            "timeZoneId": "UTC",
            "cp": "gzip",
            "nd": "1",
            "lang": "en",
            "ttid": const.TTID,
            "et": const.ET,
            "chKey": self._signer.channel_key(),
            "deviceId": self._uid or self._install_device_id,
            "time": str(int(time.time())),
            "requestId": request_id,
            "postData": encrypt_payload(key, payload),
            "appRnVersion": const.APP_RN_VERSION,
        }
        if self._sid:
            params["sid"] = self._sid
        params["sign"] = self._signer.sign(canonical_string(params))

        try:
            async with self._http.post(
                self._url, data=params, timeout=REQUEST_TIMEOUT
            ) as resp:
                resp.raise_for_status()
                envelope = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise PetsnowyConnectionError(f"{action}: {err}") from err
        except ValueError as err:
            raise PetsnowyError(f"{action}: resposta JSON inválida") from err

        if not isinstance(envelope, dict):
            raise PetsnowyError(f"{action}: resposta JSON inválida")

        if envelope.get("result") is None:
            code = _first(envelope, "errorCode", "code") or "unknown"
            msg = _first(envelope, "errorMsg", "msg") or "no result"
            if _is_session_error(code):
                self.reset_session()
            raise PetsnowyError(f"API {action} falhou: {code} {msg}")

        try:
            return decrypt_payload(key, str(envelope["result"]))
        except Exception as err:  # noqa: BLE001 - qualquer falha de decifra
            raise PetsnowyError(f"{action}: falha a decifrar resposta") from err


def _is_session_error(code: str) -> bool:
    code = code.upper()
    return "SESSION" in code or "SID" in code or code in ("USER_SESSION_LOSS",)
