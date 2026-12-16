"""Constantes da integração PetSnowy Device Fetch.

Os valores do perfil da app (APP_ID, APP_SECRET, ...) foram transpostos de
Tuya/PetsnowyProfile.cs do projeto original: identificam a app PetSnowy
(Tuya OEM) perante a API móvel e não são credenciais do utilizador.
"""

from __future__ import annotations

DOMAIN = "petsnowy_fetch"

# --- Configuração -----------------------------------------------------------
CONF_COUNTRY_CODE = "country_code"
CONF_LAN_DISCOVERY = "lan_discovery"
CONF_SCAN_INTERVAL_HOURS = "scan_interval_hours"

DEFAULT_COUNTRY_CODE = "351"
DEFAULT_LAN_DISCOVERY = True
DEFAULT_SCAN_INTERVAL_HOURS = 6
MIN_SCAN_INTERVAL_HOURS = 1
MAX_SCAN_INTERVAL_HOURS = 168

PROTOCOL_VERSION = "3.3"  # Snow+

# --- Serviços / eventos -------------------------------------------------------
SERVICE_GET_DEVICES = "get_devices"
EVENT_LOCAL_KEY_CHANGED = f"{DOMAIN}_local_key_changed"

# --- Perfil da app PetSnowy (PetsnowyProfile.cs) ----------------------------
APP_ID = "arrxwjukqve3skqkajpn"
APP_SECRET = "srv5jgatysv94tvntq4suvfnau43vxtw"
CERT_SHA256_HEX = "d7d7c42faa12040a1f37916323496d59c0f8ecabca8fb234dd5a3f8a2e26c81b"
APP_KEY = "kndhq5vpuu383hv8eqd88c8s59mxdac5"
PACKAGE = "com.petsnowy"
APP_VERSION = "7.5.0"
TTID = "android"
SDK_VERSION = "7.5.0"
DEVICE_CORE_VERSION = "7.5.0"
OS_SYSTEM = "14"
PLATFORM = "Android"
CHANNEL = "sdk"
APP_RN_VERSION = "5.99"
ET = "3"

ENDPOINTS: tuple[str, ...] = (
    "https://a1.tuyaeu.com/api.json",
    "https://a1.tuyaus.com/api.json",
    "https://a1-sg.iotbing.com/api.json",
    "https://a1.tuyacn.com/api.json",
    "https://a1.tuyain.com/api.json",
)

# --- Descoberta LAN (LanDiscovery.cs) ----------------------------------------
UDP_PORTS: tuple[int, ...] = (6666, 6667)
UDP_KEY_SEED = b"yGAdlopoPVldABfn"
DISCOVERY_TIMEOUT = 4.0
