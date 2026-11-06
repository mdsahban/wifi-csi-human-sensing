@echo off
title Push to GitHub
color 0B
echo ============================================================
echo   Pushing WiFi CSI Project to GitHub
echo   Repository: https://github.com/mdsahban/wifi-csi-human-sensing.git
echo ============================================================
echo.

cd /D "%~dp0"

set "GIT_EXE=D:\Espressif\tools\tools\idf-git\2.44.0\cmd\git.exe"
if not exist "%GIT_EXE%" (
    where git >nul 2>nul
    if %ERRORLEVEL% equ 0 (
        set "GIT_EXE=git"
    ) else (
        echo [ERROR] Git was not found.
        pause
        exit /b 1
    )
)

"%GIT_EXE%" branch -M main
"%GIT_EXE%" remote remove origin 2>nul
"%GIT_EXE%" remote add origin https://github.com/mdsahban/wifi-csi-human-sensing.git

echo.
echo Pushing branch 'main' to origin...
echo (If a GitHub login window or browser tab opens, click Authorize)
echo.
"%GIT_EXE%" push -u origin main

if %ERRORLEVEL% equ 0 (
    echo.
    echo ============================================================
    echo   [SUCCESS] Successfully pushed to GitHub!
    echo   https://github.com/mdsahban/wifi-csi-human-sensing
    echo ============================================================
) else (
    echo.
    echo [ERROR] Push failed.
)

echo.
pause
