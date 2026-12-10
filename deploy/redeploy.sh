#!/usr/bin/env bash
# Push local code to the VM and restart. Run FROM YOUR LAPTOP:
#   VM=azureuser@1.2.3.4 KEY=~/.ssh/nw.pem bash deploy/redeploy.sh
set -euo pipefail
: "${VM:?set VM=user@ip}"; KEY="${KEY:-$HOME/.ssh/id_rsa}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
rsync -az --delete -e "ssh -i $KEY" \
  --exclude .venv --exclude .git --exclude .env --exclude __pycache__ --exclude .pytest_cache \
  "$ROOT"/ "$VM":/tmp/nightwatch-src/
ssh -i "$KEY" "$VM" 'sudo rsync -a --delete --exclude .venv --exclude .env /tmp/nightwatch-src/ /opt/nightwatch/ \
  && sudo /usr/local/bin/uv pip install -q -p /opt/nightwatch/.venv/bin/python -r /opt/nightwatch/requirements.txt \
  && sudo chown -R nightwatch:nightwatch /opt/nightwatch \
  && sudo systemctl restart nightwatch && sleep 1 && curl -fsS http://127.0.0.1:8000/health && echo " <- restarted OK"'
