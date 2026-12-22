@echo off
echo Redemarrage du service CoeurScan : repondez Oui a Windows.
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0redemarrer_service.ps1\"'"
