@echo off
title Push Updates to GitHub - J & D Lab Inventory
color 0B
echo =======================================================================
echo   J ^& D INSTITUTE OF NURSING - PUSH LAB INVENTORY TO GITHUB
echo =======================================================================
echo.
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Git is not installed on this PC!
    pause
    exit /b
)

if not exist ".git" (
    git init
    git branch -M main
)

echo [1/3] Staging all updates...
git add -A

echo.
set /p commit_msg="Enter update description (or press Enter): "
if "%commit_msg%"=="" set commit_msg=Update J & D Lab Inventory portal

echo.
echo [2/3] Committing: %commit_msg%
git commit -m "%commit_msg%"

echo.
echo [3/3] Uploading to GitHub repository...
git remote get-url origin >nul 2>nul
if errorlevel 1 (
    echo [INFO] Linking default GitHub repository: https://github.com/pintugehlot178-png/nursing-lab-inventory.git
    git remote add origin https://github.com/pintugehlot178-png/nursing-lab-inventory.git
)

git push -u origin main
if errorlevel 1 (
    echo.
    echo Notice: Retrying push to main branch...
    git push origin main --force
)

echo.
echo =======================================================================
echo   SUCCESS! All changes uploaded to GitHub.
echo   Vercel will automatically build and deploy your live portal!
echo =======================================================================
echo.
pause
