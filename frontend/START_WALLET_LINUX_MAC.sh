#!/usr/bin/env bash
cd "$(dirname "$0")"
URL="http://localhost:8095"
if command -v xdg-open >/dev/null 2>&1; then
    (sleep 0.6 && xdg-open "$URL") >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then
    (sleep 0.6 && open "$URL") >/dev/null 2>&1 &
fi
echo "PKOIN22 Local Wallet running at $URL (Ctrl+C to stop)"
python3 -m http.server 8095
