#!/usr/bin/env bash
# Runs Boma's tests against a real, throwaway Home Assistant with made-up devices.
# Needs uv (https://docs.astral.sh/uv/). Downloads Home Assistant the first time.
# Set BOMA_KEEP=1 to leave Home Assistant running afterwards.
set -euo pipefail
cd "$(dirname "$0")/.."
work="${BOMA_HA_DIR:-$PWD/.home-assistant-test}"
version="2026.2.3"

if [ ! -x "$work/venv/bin/hass" ]; then
  uv venv -q --python 3.13 "$work/venv"
  uv pip install -q --python "$work/venv/bin/python" "homeassistant==$version"
fi
rm -rf "$work/config" && cp -r tests/home_assistant "$work/config"
"$work/venv/bin/hass" -c "$work/config" > "$work/log.txt" 2>&1 &
pid=$!
if [ -z "${BOMA_KEEP:-}" ]; then trap 'kill $pid 2>/dev/null || true' EXIT; else echo "Home Assistant pid: $pid"; fi

token=$("$work/venv/bin/python" scripts/home_assistant_token.py http://127.0.0.1:8199)
echo "$token" > "$work/token"
BOMA_TEST_HA_URL=http://127.0.0.1:8199 BOMA_TEST_HA_TOKEN="$token" .venv/bin/python -m pytest "${@:--q}"
