#!/bin/sh
# Install generate_ar611_ztp_ini.py on Debian 10–13 (Python 3.7+).
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SRC="$ROOT/generate_ar611_ztp_ini.py"
DEST="${DESTDIR:-/usr/local/bin}/generate-ar611-ztp-ini"

if ! command -v python3 >/dev/null 2>&1; then
  echo "error: python3 not found. Install: sudo apt update && sudo apt install -y python3" >&2
  exit 1
fi

PYVER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 7) else 1)' || {
  echo "error: need Python 3.7+, found $PYVER" >&2
  exit 1
}

install -d "$(dirname -- "$DEST")"
install -m 755 "$SRC" "$DEST"
echo "Installed: $DEST"
echo "Run: generate-ar611-ztp-ini --help"

# Optional Excel support
if ! python3 -c 'import openpyxl' >/dev/null 2>&1; then
  echo "Note: for --xlsx install: sudo apt install -y python3-openpyxl"
fi

# Optional FAT32 image support (--image)
missing=""
command -v mkfs.vfat >/dev/null 2>&1 || missing="$missing dosfstools"
command -v mcopy >/dev/null 2>&1 || missing="$missing mtools"
if [ -n "$missing" ]; then
  echo "Note: for --image FAT32 .img install: sudo apt install -y$missing"
fi
