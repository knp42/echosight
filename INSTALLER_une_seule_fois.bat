@echo off
chcp 65001 >nul
set "PY="
if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%ProgramData%\anaconda3\python.exe" set "PY=%ProgramData%\anaconda3\python.exe"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python est introuvable. Installez Anaconda ou Python 3, puis relancez.
  pause
  exit /b 1
)
echo Installation des bibliotheques necessaires (une seule fois, quelques minutes)...
"%PY%" -m pip install --upgrade onnxruntime numpy scipy pillow
echo.
echo Termine. Vous pouvez maintenant lancer LANCER_CoeurScan.bat
pause
