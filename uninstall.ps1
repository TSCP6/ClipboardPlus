# ClipboardPlus v2 uninstall: stop the app and remove autostart.
# Data in %APPDATA%\ClipboardPlus is kept; to get the Windows Win+V back, run restore-win-v.bat.

$ErrorActionPreference = 'Stop'
$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*run.pyw*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-ItemProperty -Path $RunKey -Name 'ClipboardPlus' -ErrorAction SilentlyContinue

Write-Host 'ClipboardPlus stopped and removed from autostart.' -ForegroundColor Green
Write-Host "Your data is still in $env:APPDATA\ClipboardPlus (delete it manually if you no longer need it)."
Write-Host 'Run restore-win-v.bat to give Win+V back to Windows.'
