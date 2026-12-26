#!/usr/bin/env bash
# Installation de CIMS - Gestion intelligente des presences
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "Python 3.11 ou plus récent est nécessaire (Debian/Ubuntu : sudo apt install python3 python3-venv)."
  exit 1
fi
[ -x venv/bin/python ] || "$PY" -m venv venv
venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
[ -f .env ] || { cp .env.example .env; chmod 600 .env; }
echo "Installation terminée. Lancez : ./START_LINUX.sh"
