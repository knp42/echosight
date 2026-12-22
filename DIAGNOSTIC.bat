@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
rem 1) Anaconda / Python enregistres dans Windows (registre)
for %%K in (HKCU HKLM) do (
  if not defined PY for /f "tokens=2,*" %%a in ('reg query "%%K\Software\Python\ContinuumAnalytics" /s /v ExecutablePath 2^>nul ^| findstr /i "ExecutablePath"') do if not defined PY if exist "%%b" set "PY=%%b"
  if not defined PY for /f "tokens=2,*" %%a in ('reg query "%%K\Software\Python\PythonCore" /s /v ExecutablePath 2^>nul ^| findstr /i "ExecutablePath"') do if not defined PY if exist "%%b" set "PY=%%b"
)
rem 2) emplacements habituels
for %%D in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\Anaconda3" "%ProgramData%\anaconda3" "%ProgramData%\Anaconda3" "%LOCALAPPDATA%\anaconda3" "%USERPROFILE%\miniconda3" "C:\anaconda3" "C:\Anaconda3" "D:\anaconda3" "D:\Anaconda3" "%LOCALAPPDATA%\Programs\Python\Python313" "%LOCALAPPDATA%\Programs\Python\Python312" "%LOCALAPPDATA%\Programs\Python\Python311") do if not defined PY if exist "%%~D\python.exe" set "PY=%%~D\python.exe"
rem 3) lanceur py de python.org
if not defined PY where py >nul 2>nul && set "PY=py"
if not defined PY (
  echo Python est introuvable sur cet ordinateur.
  echo Ouvrez plutot "Anaconda Prompt" et suivez LISEZMOI.txt, partie "SANS LES FICHIERS .BAT".
  echo PYTHON INTROUVABLE > diagnostic.txt
  reg query "HKCU\Software\Python" /s >> diagnostic.txt 2>&1
  reg query "HKLM\Software\Python" /s >> diagnostic.txt 2>&1
  pause
  exit /b 1
)
echo Python utilise : %PY%
echo PY=%PY% > diagnostic.txt
"%PY%" --version >> diagnostic.txt 2>&1
"%PY%" -c "import sys; print(sys.executable)" >> diagnostic.txt 2>&1
"%PY%" -c "import numpy, scipy, PIL; print('numpy scipy pillow OK')" >> diagnostic.txt 2>&1
"%PY%" -c "import onnxruntime; print('onnxruntime OK', onnxruntime.__version__)" >> diagnostic.txt 2>&1
"%PY%" -c "import urllib.request,json; print('Orthanc :', json.load(urllib.request.urlopen('http://localhost:8042/system'))['Version'])" >> diagnostic.txt 2>&1
echo FIN >> diagnostic.txt
echo Diagnostic termine : vous pouvez fermer cette fenetre.
pause
