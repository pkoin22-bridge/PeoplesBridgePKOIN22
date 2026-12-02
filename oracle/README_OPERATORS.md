# Инструкция для операторов нод «Народного Моста PKOIN22»

## Системные требования
- Linux (Ubuntu / Debian / Kubuntu 22.04+)
- Синхронизированная локальная нода Bastyon (`pocketcoind`)
- Python 3.10+ (`sudo apt update && sudo apt install -y python3 python3-venv`)

## Быстрая установка за 4 шага

1. Распакуйте архив на сервере с нодой Bastyon:
   tar -xzf pkoin22-oracle-node.tar.gz && cd pkoin22-oracle-node

2. Запустите автоматический установщик:
   chmod +x install_node.sh && ./install_node.sh
   Скрипт создаст виртуальное окружение, зарегистрирует системный сервис `pkoin22-oracle.service` и выведет ваш уникальный аппаратный отпечаток **HWID** (`0x...`).

3. Передайте ваш **HWID** и публичный ключ ноды для регистрации в смарт-контракте `PeoplesBridgePKOIN22` (`registerNode(bytes32 _hwid)`).

4. Заполните файл конфигурации `config.env` (создаётся автоматически из `config.env.example`):
   nano config.env
   Укажите `BRIDGE_LOCK_ADDRESS`, `BRIDGE_REDEEM_SCRIPT`, `ORACLE_BASTYON_WIF`, `BRIDGE_CONTRACT_ADDRESS` и `ORACLE_EVM_PRIVATE_KEY`.

## Запуск и проверка логов
- Запуск демона: `sudo systemctl start pkoin22-oracle`
- Проверка статуса: `sudo systemctl status pkoin22-oracle`
- Просмотр логов в реальном времени: `journalctl -u pkoin22-oracle -f`

## Важно для виртуальных машин (VPS / KVM / Proxmox / VMware)
* **Уникальный HWID и EVM-адрес:** для каждой ноды требуется отдельный EVM-кошелёк с залогом `0.01 ETH` и уникальный аппаратный отпечаток `HWID`.
* **Если вы клонируете VM:** перед запуском `hwid_gen.py` на склонированной виртуальной машине обязательно перегенерируйте системный идентификатор (`sudo rm -f /etc/machine-id && sudo systemd-machine-id-setup`), иначе у клонов совпадёт `HWID` и смарт-контракт отклонит регистрацию второй ноды (`Bridge: HWID already active`).
