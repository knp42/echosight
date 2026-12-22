$nom = "CoeurScan connecteur"
Stop-ScheduledTask -TaskName $nom -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $nom -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*connecteur_coeurscan*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-Item (Join-Path $env:PUBLIC "Desktop\CoeurScan.url") -ErrorAction SilentlyContinue
Write-Host "Service CoeurScan supprimé."
Read-Host "Entrée pour fermer"
