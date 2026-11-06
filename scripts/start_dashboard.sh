#!/usr/bin/env bash
# ============================================================
#   WiFi CSI Human Sensing Dashboard (Linux / macOS)
# ============================================================
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

echo "============================================"
echo " WiFi CSI Human Sensing Dashboard"
echo "============================================"
echo ""
echo "Starting Streamlit dashboard..."
echo "Open your browser at: http://localhost:8501"
echo ""

if command -v python3 >/dev/null 2>&1; then
    python3 -m streamlit run dashboard/app.py --server.port 8501 --server.headless false
else
    python -m streamlit run dashboard/app.py --server.port 8501 --server.headless false
fi

