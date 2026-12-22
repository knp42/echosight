@echo off
echo Arret et suppression du service CoeurScan : Windows va demander l'autorisation administrateur.
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0desinstaller_service.ps1\"'"
