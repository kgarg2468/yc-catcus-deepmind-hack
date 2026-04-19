#!/usr/bin/env bash
# Install pi-engine on Pi: sync code, install deps, enable systemd unit.
# Run from pi-engine/deploy on Mac:  ./install.sh pi
set -euo pipefail

HOST="${1:?usage: install.sh <ssh-host>}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"

rsync -az --delete \
  --exclude '__pycache__' --exclude '*.pyc' --exclude 'cactus-patches' --exclude 'notes' \
  --exclude '.env' \
  "$SRC"/ "$HOST":/opt/wooly/pi_engine/

ssh "$HOST" '
set -e
mkdir -p /opt/wooly
# rename to package-importable dir
[ -d /opt/wooly/pi_engine ] || mv /opt/wooly/pi-engine /opt/wooly/pi_engine
/opt/wooly/cactus/venv/bin/pip install -q "fastapi>=0.115" "uvicorn[standard]>=0.32" "pydantic-settings>=2.6"
install -m 644 /opt/wooly/pi_engine/deploy/wooly-pi.service /etc/systemd/system/wooly-pi.service
systemctl daemon-reload
systemctl enable wooly-pi.service
systemctl restart wooly-pi.service
sleep 2
systemctl --no-pager status wooly-pi.service | head -12
'
