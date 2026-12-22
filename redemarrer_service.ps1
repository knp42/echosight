$nom = "CoeurScan connecteur"
Stop-ScheduledTask -TaskName $nom -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*connecteur_coeurscan*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 2
Start-ScheduledTask -TaskName $nom
Write-Host "Service CoeurScan redémarré."
Start-Sleep -Seconds 4
