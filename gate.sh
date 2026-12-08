#!/usr/bin/env bash
# Mechanical gate for mogos/incodas (00-CORE/incodas).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$ROOT/tools/incodafab.py" validate --root "$ROOT" --min-packs 10 --check-catalog
if grep -rn $'\xe2\x80\x94' "$ROOT" --exclude-dir=.git --exclude-dir=__pycache__ >/dev/null 2>&1; then
  echo "REFUSED: U+2014 em dash found in $ROOT" >&2
  grep -rn $'\xe2\x80\x94' "$ROOT" --exclude-dir=.git --exclude-dir=__pycache__ >&2
  exit 2
fi
echo "INCODAS_GATE_PASS"
