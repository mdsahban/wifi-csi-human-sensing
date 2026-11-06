#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."
if command -v python3 >/dev/null 2>&1; then
    python3 firmware/flash_firmware.py "$@"
else
    python firmware/flash_firmware.py "$@"
fi

