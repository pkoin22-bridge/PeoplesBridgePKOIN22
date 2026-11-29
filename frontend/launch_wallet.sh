#!/usr/bin/env bash
if ! pgrep -f "http.server 8095" >/dev/null 2>&1; then
    setsid python3 -m http.server 8095 --directory "$HOME/pkoin22-bridge/frontend" >/dev/null 2>&1 < /dev/null &
    sleep 0.5
fi

URL="http://localhost:8095"
CFG="$HOME/pkoin22-bridge/oracle/config.env"
BR=$(grep -E '^VALIDATOR_BROWSER=' "$CFG" 2>/dev/null | cut -d'=' -f2 | tr -d ' "\r')

if [[ "${BR,,}" == *"brave"* ]] || [ -x "/snap/bin/brave" ] || command -v brave-browser >/dev/null 2>&1 || command -v brave >/dev/null 2>&1; then
    if command -v brave-browser >/dev/null 2>&1; then
        brave-browser "$URL" >/dev/null 2>&1 &
    elif command -v brave >/dev/null 2>&1; then
        brave "$URL" >/dev/null 2>&1 &
    elif [ -x "/snap/bin/brave" ]; then
        /snap/bin/brave "$URL" >/dev/null 2>&1 &
    else
        xdg-open "$URL" >/dev/null 2>&1 &
    fi
else
    xdg-open "$URL" >/dev/null 2>&1 &
fi
