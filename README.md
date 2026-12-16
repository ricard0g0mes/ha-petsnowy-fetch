# PetSnowy Device Fetch — integração Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-apoiar-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/ricard0g0mes)

Criado por **Ricardo Gomes** · [ricardogomes.eu](https://ricardogomes.eu)

Versão Python da ferramenta Windows *PetsnowyDeviceFetch*, a correr **dentro do Home Assistant**.
Faz login na cloud PetSnowy (app Tuya OEM) e obtém, para cada dispositivo:

- **Device ID**
- **Local Key**
- **IP local** (descoberta UDP 6666/6667; nunca o IP público da cloud)
- **Protocolo**: 3.3 (Snow+)

Serve para configurar o dispositivo no **LocalTuya** / **Tuya Local** e para te avisar se a Local Key mudar.

## Instalação

**Manual:** copia `custom_components/petsnowy_fetch` para `/config/custom_components/` e reinicia o HA.

**HACS:** HACS → ⋮ → *Custom repositories* → `https://github.com/ricard0g0mes/ha-petsnowy-fetch` (tipo *Integration*) → instalar → reiniciar o HA.

[![Abrir no HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ricard0g0mes&repository=ha-petsnowy-fetch&category=integration)

Depois: **Definições → Dispositivos e serviços → Adicionar integração → PetSnowy Device Fetch**
e preenche email, password e indicativo do país (ex.: `351`).

## O que cria

Por cada dispositivo PetSnowy:

| Entidade | Tipo | Notas |
|---|---|---|
| Device ID | sensor (diagnóstico) | |
| IP local | sensor (diagnóstico) | o último IP visto mantém-se até reiniciar o HA |
| Protocolo | sensor (diagnóstico) | desativado por defeito, sempre `3.3` |
| Online na cloud | binary_sensor | |
| Atualizar da cloud | botão | login + listagem + descoberta LAN |

### Ver a Local Key

A Local Key **não fica guardada como entidade** de propósito, para não ir parar ao histórico nem à base de dados do HA.
Para a veres: **Ferramentas de programador → Ações → `PetSnowy Device Fetch: Obter dispositivos`**
(ação `petsnowy_fetch.get_devices`, opção `refresh: true` para ir à cloud primeiro). A resposta traz:

```yaml
devices:
  - account: email@exemplo.pt
    device_id: bf...
    local_key: ...
    name: Snow+
    local_ip: 192.168.1.50
    online: true
    protocol: "3.3"
```

### Aviso de Local Key alterada

Se a Local Key mudar (por exemplo, quando voltas a emparelhar o dispositivo na app), a integração:

- cria uma notificação persistente;
- dispara o evento `petsnowy_fetch_local_key_changed` com `device_id` e `name` (sem a chave), que podes usar em automações.

## Opções

- **Intervalo de atualização**: 1–168 h (por defeito 6 h).
- **Descobrir IP local**: escuta UDP 6666/6667 durante 4 s em cada atualização. Requer o HA na rede do host:
  funciona no HA OS / Supervised e em Docker com `network_mode: host`. Convive com o LocalTuya (usa SO_REUSEADDR/SO_REUSEPORT);
  se a porta estiver ocupada, a descoberta é simplesmente ignorada.

## Segurança

- A password fica no armazenamento de config entries do HA (`/config/.storage`), como nas outras integrações cloud.
- Os diagnósticos ocultam o email, a password, a Local Key e o UUID.
- As constantes da app (`APP_ID`, `APP_SECRET`, …) em `const.py` vêm do projeto original e identificam a app PetSnowy perante a API Tuya. Não são credenciais tuas.

## Correspondência com o projeto C#

| C# | Python |
|---|---|
| `Tuya/PetsnowyProfile.cs` | `const.py` |
| `Tuya/TuyaSigner.cs` | `api.py` → `TuyaSigner` |
| `Tuya/TuyaMobileClient.cs` | `api.py` → `PetsnowyClient` |
| `Tuya/LanDiscovery.cs` | `discovery.py` |
| `Tuya/DeviceRecord.cs` | `api.py` → `DeviceRecord` |
| `MainForm.cs` (UI) | `config_flow.py` + entidades + ação |

## Testes

```bash
pip install pytest-homeassistant-custom-component
pytest
```

Os testes incluem um servidor Tuya simulado que valida a assinatura, a cifra AES-GCM, a password RSA e o gzip.

## Créditos e apoio

Desenvolvido por **Ricardo Gomes** — [ricardogomes.eu](https://ricardogomes.eu).
Baseado na ferramenta Windows *PetsnowyDeviceFetch*, do mesmo autor.

Se isto te poupou tempo, considera apoiar o projeto:

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ricard0g0mes-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/ricard0g0mes)

## Licença

[MIT](LICENSE) © 2026 Ricardo Gomes. Projeto independente, sem ligação à PetSnowy nem à Tuya.
