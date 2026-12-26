#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[ -x venv/bin/python ] || { echo "Lancez d'abord ./INSTALL_LINUX.sh"; exit 1; }
exec venv/bin/python app.py
