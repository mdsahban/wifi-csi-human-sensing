#!/usr/bin/env bash
# ============================================================
#   ESP32 WiFi Credential Flasher (Linux / macOS)
#
#   STEP 1: Open wifi_config.json and set your SSID + password
#   STEP 2: Run: bash set_wifi.sh  (or ./set_wifi.sh)
#   STEP 3: Press RESET on the ESP32
# ============================================================
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -f "wifi_config.json" ]; then
    if [ -f "wifi_config.json.example" ]; then
        echo "Creating wifi_config.json from template..."
        cp wifi_config.json.example wifi_config.json
        echo "Please edit wifi_config.json with your WiFi credentials and rerun this script."
        exit 1
    fi
fi

if command -v python3 >/dev/null 2>&1; then
    python3 set_wifi.py
else
    python set_wifi.py
fi

