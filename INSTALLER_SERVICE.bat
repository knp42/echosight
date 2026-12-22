@echo off
rem À lancer depuis « Anaconda Prompt » :  cd %USERPROFILE%\Downloads\CoeurScan_Orthanc  puis  INSTALLER_SERVICE.bat
cd /d "%~dp0"
for /f "delims=" %%p in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%p"
if not defined PY (
  echo Python introuvable. Ouvrez « Anaconda Prompt », allez dans ce dossier, puis relancez INSTALLER_SERVICE.bat
  pause & exit /b 1
)
echo %PY% | findstr /i "WindowsApps" >nul && (
  echo Ce n'est pas le bon Python. Ouvrez « Anaconda Prompt », allez dans ce dossier, puis relancez INSTALLER_SERVICE.bat
  pause & exit /b 1
)
echo Python trouve : %PY%
echo Windows va demander l'autorisation administrateur : repondez Oui.
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0installer_service.ps1\" -Python \"%PY%\"'"
