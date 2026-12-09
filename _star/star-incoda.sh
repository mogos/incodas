#!/usr/bin/env bash
# Star Harness InCoDa Adaptation Launcher (Slot 0 Star Base Prefix + Slot 1 Domain InCoDa)
# Usage: star-incoda.sh --incoda <slug> [--root <incodas-dir>] [--dry-run] [-- <extra star args...>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INCODAS_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
STAR_BIN="${STAR_BIN:-/home/fleet/.local/bin/star}"
OUT_DIR="${STAR_INCODA_CACHE_DIR:-/data/tmp/emberfab/star-prefixes}"
SLUG=""
DRY_RUN="0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --incoda) SLUG="$2"; shift 2 ;;
    --root) INCODAS_ROOT="$2"; shift 2 ;;
    --star-bin) STAR_BIN="$2"; shift 2 ;;
    --dry-run) DRY_RUN="1"; shift ;;
    --) shift; break ;;
    *) echo "ERROR: unknown flag $1 (use -- before star args)" >&2; exit 2 ;;
  esac
done

if [[ -z "$SLUG" ]]; then
  echo "Usage: star-incoda.sh --incoda <slug> [--root <incodas-dir>] [--dry-run] [-- <star args...>]" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/star+${SLUG}.md"
META_JSON="$(python3 "$INCODAS_ROOT/tools/incodafab.py" compose-star --root "$INCODAS_ROOT" --slug "$SLUG" --out "$OUT_FILE")"

if [[ "$DRY_RUN" == "1" ]]; then
  echo "$META_JSON"
  echo "CMD: $STAR_BIN --append-system-prompt-file $OUT_FILE $*"
  exit 0
fi

exec "$STAR_BIN" --append-system-prompt-file "$OUT_FILE" "$@"
