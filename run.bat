@echo off
title J ^& D Institute of Nursing Lab Inventory
cd /d "%~dp0"

echo ===================================================
echo   J ^& D Institute of Nursing Lab Inventory
echo ===================================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    pause
    exit /b 1
)

python -c "import flask" >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing dependencies...
    python -m pip install -r "%~dp0requirements.txt"
)

set LOCAL_IP=127.0.0.1
for /f "tokens=2 delims=:" %%i in ('ipconfig ^| findstr /i "ipv4" ^| findstr /v "169.254"') do (
    set LOCAL_IP=%%i
    goto :found_ip
)
:found_ip
set LOCAL_IP=%LOCAL_IP: =%

echo [INFO] Local URL:   http://127.0.0.1:5000
echo [INFO] Network URL: http://%LOCAL_IP%:5000  (Share with college PCs/tablets on same Wi-Fi)
echo [INFO] Opening portal in Google Chrome...
echo (Keep this window open while using the portal. Press Ctrl+C or close to stop.)
echo.

start "" cmd /c "timeout /t 2 /nobreak >nul & (start "" chrome "http://127.0.0.1:5000" 2>nul || start "" "http://127.0.0.1:5000")"

python "%~dp0app.py"
pause
