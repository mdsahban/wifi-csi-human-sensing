@echo off
echo ============================================
echo  WiFi CSI Human Sensing Dashboard
echo  Phase 1 - ESP32 WROOM-32
echo ============================================
echo.
echo Starting Streamlit dashboard...
echo Open your browser at: http://localhost:8501
echo.
cd /D "%~dp0.."
python -m streamlit run dashboard/app.py --server.port 8501 --server.headless false
pause
