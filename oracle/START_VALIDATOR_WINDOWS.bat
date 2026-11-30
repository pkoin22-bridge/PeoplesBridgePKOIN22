@echo off
chcp 65001 >nul
title PKOIN22 Oracle & Validator Console (Windows)
cd /d "%~dp0"

echo ========================================================
echo   PKOIN22 Bridge Oracle ^& Validator Console (Windows)
echo ========================================================

py -3 --version >nul 2>&1
if %errorlevel% neq 0 (
    python --version >nul 2>&1
    if %errorlevel% neq 0 (
        echo [ERROR] Python 3 not found. Install Python 3.10+ from python.org
        pause
        exit /b 1
    )
    set PY_CMD=python
) else (
    set PY_CMD=py -3
)

if not exist "venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment oracle\venv...
    %PY_CMD% -m venv venv
    echo [2/3] Installing dependencies...
    venv\Scripts\python.exe -m pip install --upgrade pip >nul
    venv\Scripts\pip.exe install web3 eth-account requests >nul
)

if not exist "config.env" (
    if exist "config.env.example" (
        copy "config.env.example" "config.env" >nul
        echo [INFO] Created default config.env from example.
    )
)

echo [3/3] Starting PKOIN22 Validator Console at http://127.0.0.1:8096 ...
start "" /B venv\Scripts\python.exe validator_dashboard.py
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8096"
echo Done! You can close this window; the console runs in background.
