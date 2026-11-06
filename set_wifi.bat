@echo off
title ESP32 WiFi Setup
color 0A
echo.
echo ============================================================
echo   ESP32 WiFi Credential Flasher
echo.
echo   STEP 1: Open wifi_config.json and set your SSID + password
echo   STEP 2: Double-click this file
echo   STEP 3: Press RESET on the ESP32
echo.
echo   That's it. No firmware rebuild needed — ever.
echo ============================================================
echo.

cd /D "%~dp0"
python set_wifi.py

echo.
