# ClipboardPlus: restore Windows default Win+V and clipboard history.

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$BackupFile = Join-Path $Root 'registry-backup.json'
$ClipKey = 'HKCU:\Software\Microsoft\Clipboard'
$AdvKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'

function Set-OrRemove($key, $name, $value, $type) {
    if ($null -eq $value -or "$value" -eq '') {
        Remove-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue
    } else {
        if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
        Set-ItemProperty -Path $key -Name $name -Value $value -Type $type
    }
}

if (Test-Path $BackupFile) {
    $b = Get-Content $BackupFile -Raw | ConvertFrom-Json
    Set-OrRemove $ClipKey 'EnableClipboardHistory' $b.EnableClipboardHistory 'DWord'
    Set-OrRemove $AdvKey 'DisabledHotkeys' $b.DisabledHotkeys 'String'
    Remove-Item $BackupFile
} else {
    Set-ItemProperty -Path $ClipKey -Name 'EnableClipboardHistory' -Value 1 -Type DWord
    $p = Get-ItemProperty -Path $AdvKey -Name 'DisabledHotkeys' -ErrorAction SilentlyContinue
    if ($p) { Set-OrRemove $AdvKey 'DisabledHotkeys' ($p.DisabledHotkeys -replace 'V', '') 'String' }
}
Write-Host 'Registry restored.'

# Stop ClipboardPlus v2 and remove its autostart, so it no longer holds Win+V
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*run.pyw*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'ClipboardPlus' -ErrorAction SilentlyContinue
Write-Host 'ClipboardPlus stopped and removed from autostart (data kept).'

# Legacy v1: remove the Win+V global shortcut command from CopyQ if it is running
foreach ($c in @("$env:LOCALAPPDATA\Programs\CopyQ\copyq.exe", "$env:ProgramFiles\CopyQ\copyq.exe", "${env:ProgramFiles(x86)}\CopyQ\copyq.exe")) {
    if ($c -and (Test-Path $c)) {
        & $c eval "setCommands(commands().filter(function(c){ return String(c.globalShortcuts).toLowerCase().indexOf('meta+v') < 0; }))" *> $null
        Write-Host 'Removed Win+V shortcut from CopyQ.'
        break
    }
}

$answer = Read-Host 'Restart Explorer now to apply? [Y/n]'
if ($answer -eq '' -or $answer -match '^[Yy]') {
    Stop-Process -Name explorer -Force
    Start-Sleep -Seconds 2
    if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer.exe }
}
Write-Host 'Windows default Win+V restored.' -ForegroundColor Green
