#!/usr/bin/env bash
CFG="$HOME/pkoin22-bridge/oracle/config.env"
URL="http://127.0.0"

if ! curl -s -o /dev/null "$URL"; then
  if command -v systemd-run >/dev/null 2>&1; then
    systemd-run --user --unit=pkoin22-validator-ui --collect python3 "$HOME/pkoin22-bridge/oracle/validator_dashboard.py" >/dev/null 2>&1
  else
    setsid python3 "$HOME/pkoin22-bridge/oracle/validator_dashboard.py" >/dev/null 2>&1 < /dev/null &
  fi
  for _ in $(seq 1 20); do
    curl -s -o /dev/null "$URL" && break
    sleep 0.15
  done
fi

CHOICE=$(grep -E "^VALIDATOR_BROWSER=" "$CFG" 2>/dev/null | tail -n 1 | cut -d'=' -f2- | tr -d '[:space:]')
[ -z "$CHOICE" ] && CHOICE="brave"

case "$CHOICE" in
  brave)
    if command -v brave-browser >/dev/null 2>&1; then brave-browser --app="$URL" >/dev/null 2>&1 &
    elif command -v brave >/dev/null 2>&1; then brave --app="$URL" >/dev/null 2>&1 &
    elif [ -x /snap/bin/brave ]; then /snap/bin/brave --app="$URL" >/dev/null 2>&1 &
    elif flatpak info com.brave.Browser >/dev/null 2>&1; then flatpak run com.brave.Browser --app="$URL" >/dev/null 2>&1 &
    else xdg-open "$URL" >/dev/null 2>&1 & fi
    ;;
  firefox)
    if command -v firefox >/dev/null 2>&1; then firefox "$URL" >/dev/null 2>&1 &
    elif [ -x /snap/bin/firefox ]; then /snap/bin/firefox "$URL" >/dev/null 2>&1 &
    else flatpak run org.mozilla.firefox "$URL" >/dev/null 2>&1 & fi
    ;;
  *)
    xdg-open "$URL" >/dev/null 2>&1 &
    ;;
esac
