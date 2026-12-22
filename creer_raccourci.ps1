# Crée l'icône « EchoSight » sur le Bureau et dans le menu Démarrer.
# EchoSight s'ouvre alors dans sa propre fenêtre (sans barre d'adresse), avec le logo LOUPITA Tech.
$ErrorActionPreference = "Stop"
$dossier = Split-Path -Parent $MyInvocation.MyCommand.Path
$icone   = Join-Path $dossier "icones\coeurscan.ico"
$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
          "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
          "$env:LOCALAPPDATA\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
            "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
            "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$nav = if ($edge) { $edge } elseif ($chrome) { $chrome } else { $null }
if (-not $nav) { Write-Host "Microsoft Edge ou Google Chrome est introuvable." -ForegroundColor Red; exit 1 }
$profil = Join-Path $env:LOCALAPPDATA "CoeurScan\profil_fenetre"
$args_ = "--app=http://localhost:8050/ --user-data-dir=`"$profil`" --window-size=1400,900 --no-first-run"
$sh = New-Object -ComObject WScript.Shell
$cibles = @([Environment]::GetFolderPath("Desktop"),
            (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs"))
foreach ($d in $cibles) {
    $ancien = Join-Path $d "CoeurScan.lnk"; if (Test-Path $ancien) { Remove-Item $ancien }
    $l = $sh.CreateShortcut((Join-Path $d "EchoSight.lnk"))
    $l.TargetPath = $nav; $l.Arguments = $args_; $l.IconLocation = "$icone,0"
    $l.WorkingDirectory = $dossier; $l.Description = "EchoSight · LOUPITA Tech"
    $l.Save()
}
Write-Host ""
Write-Host "C'est fait : l'icône EchoSight est sur le Bureau et dans le menu Démarrer." -ForegroundColor Green
Write-Host "Double-cliquez dessus : EchoSight s'ouvre dans sa propre fenêtre."
Write-Host "Pour l'avoir dans la barre des tâches : clic droit sur l'icône de la fenêtre ouverte > Épingler à la barre des tâches."
