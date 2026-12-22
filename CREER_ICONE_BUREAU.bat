@echo off
chcp 65001 >nul
echo Creation de l'icone CoeurScan (logo LOUPITA Tech) sur le Bureau...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0creer_raccourci.ps1"
echo.
pause
