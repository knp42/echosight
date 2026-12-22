# Installe le connecteur CoeurScan comme service : il démarre tout seul avec l'ordinateur,
# sans fenêtre, et Windows le relance s'il s'arrête. À lancer en administrateur (INSTALLER_SERVICE.bat le fait).
param([Parameter(Mandatory=$true)][string]$Python)
$ErrorActionPreference = "Stop"
$dossier = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $Python }
$nom = "CoeurScan connecteur"
Write-Host "Python      : $pythonw"
Write-Host "Dossier     : $dossier"

# un connecteur déjà ouvert à la main occupe le port 8050 : on le signale
$occupe = Get-NetTCPConnection -LocalPort 8050 -State Listen -ErrorAction SilentlyContinue
if ($occupe) { Write-Host "ATTENTION : le port 8050 est déjà utilisé. Fermez la fenêtre noire du connecteur lancé à la main, puis relancez cette installation." -ForegroundColor Yellow; Read-Host "Entrée pour quitter"; exit 1 }

if (Get-ScheduledTask -TaskName $nom -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $nom -Confirm:$false }
$action    = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$dossier\connecteur_coeurscan.py`" --service" -WorkingDirectory $dossier
$demarrage = New-ScheduledTaskTrigger -AtStartup
$compte    = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$reglages  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
               -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $nom -Action $action -Trigger $demarrage -Principal $compte -Settings $reglages `
  -Description "Analyse automatique des échographies d'Orthanc par CoeurScan (outil de recherche) et page http://localhost:8050" | Out-Null
Start-ScheduledTask -TaskName $nom

# raccourci « CoeurScan » sur le bureau de tous les utilisateurs
$raccourci = Join-Path $env:PUBLIC "Desktop\CoeurScan.url"
"[InternetShortcut]`r`nURL=http://localhost:8050/`r`n" | Set-Content -Path $raccourci -Encoding ASCII

Start-Sleep -Seconds 8
try { $r = Invoke-WebRequest -UseBasicParsing http://localhost:8050/modeles/liste.json -TimeoutSec 20; $ok = $r.StatusCode -eq 200 } catch { $ok = $false }
if ($ok) { Write-Host "`nC'est installé : CoeurScan tourne en service et démarrera tout seul avec l'ordinateur." -ForegroundColor Green
           Write-Host "Ouvrez-le avec l'icône « CoeurScan » du bureau (http://localhost:8050)." }
else     { Write-Host "`nLe service est installé mais ne répond pas encore. Regardez journal_connecteur.txt dans le dossier." -ForegroundColor Yellow }
Read-Host "Entrée pour fermer"
