#!/usr/bin/env bash
set -e

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "=== УСТАНОВКА PKOIN22 SIDECAR ORACLE В $BASE_DIR ==="

# 1. Проверка Python3 и создание виртуального окружения
if ! command -v python3 >/dev/null 2>&1; then
    echo "Ошибка: python3 не найден. Установите: sudo apt update && sudo apt install -y python3 python3-venv"
    exit 1
fi

python3 -m venv "$BASE_DIR/venv"
"$BASE_DIR/venv/bin/pip" install --quiet --upgrade pip
"$BASE_DIR/venv/bin/pip" install --quiet web3 requests

# 2. Генерация HWID машины оператора
HWID=$("$BASE_DIR/venv/bin/python" "$BASE_DIR/hwid_gen.py")
echo "Ваш аппаратный HWID для регистрации в контракте моста:"
echo "  $HWID"

# 3. Создание config.env из шаблона, если ещё не создан
if [ ! -f "$BASE_DIR/config.env" ]; then
    cp "$BASE_DIR/config.env.example" "$BASE_DIR/config.env"
    echo "Создан файл настроек: $BASE_DIR/config.env (заполните ключи перед запуском сервиса)"
fi

# 4. Генерация systemd unit-файла
SERVICE_FILE="/etc/systemd/system/pkoin22-oracle.service"
CURRENT_USER="$(whoami)"

sudo bash -c "cat << UNIT > $SERVICE_FILE
[Unit]
Description=PKOIN22 Cross-Chain Bridge Sidecar Oracle
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$BASE_DIR
EnvironmentFile=$BASE_DIR/config.env
ExecStart=$BASE_DIR/venv/bin/python $BASE_DIR/run_oracle.py \\
  --bastyon-url \${BASTYON_RPC_URL} \\
  --cookie-path \${BASTYON_COOKIE_PATH} \\
  --bastyon-user \${BASTYON_RPC_USER} \\
  --bastyon-pass \${BASTYON_RPC_PASS} \\
  --lock-address \${BRIDGE_LOCK_ADDRESS} \\
  --redeem-script \${BRIDGE_REDEEM_SCRIPT} \\
  --bastyon-wif \${ORACLE_BASTYON_WIF} \\
  --op-url \${OP_RPC_URL} \\
  --bridge-address \${BRIDGE_CONTRACT_ADDRESS} \\
  --priv-key \${ORACLE_EVM_PRIV_KEY}
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
UNIT"

sudo systemctl daemon-reload
echo "=== УСТАНОВКА ЗАВЕРШЕНА ==="
echo "Для запуска демона после заполнения config.env выполните:"
echo "  sudo systemctl enable --now pkoin22-oracle"
echo "Просмотр логов в реальном времени:"
echo "  journalctl -u pkoin22-oracle -f"
