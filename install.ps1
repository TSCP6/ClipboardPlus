# ClipboardPlus v2 install: Python venv + dependencies, free Win+V, migrate from CopyQ, autostart.
# Run via install.bat (or: powershell -ExecutionPolicy Bypass -File install.ps1)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Venv = Join-Path $Root '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$PyW = Join-Path $Venv 'Scripts\pythonw.exe'
$BackupFile = Join-Path $Root 'registry-backup.json'
$ClipKey = 'HKCU:\Software\Microsoft\Clipboard'
$AdvKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

function Get-RegValue($key, $name) {
    $p = Get-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue
    if ($p) { return $p.$name }
    return $null
}

function Find-Python {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
    )
    foreach ($c in $candidates) { if (Test-Path $c) { return $c } }
    $cmd = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Find-CopyQ {
    foreach ($c in @("$env:LOCALAPPDATA\Programs\CopyQ\copyq.exe", "$env:ProgramFiles\CopyQ\copyq.exe", "${env:ProgramFiles(x86)}\CopyQ\copyq.exe")) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

# 1. Python environment
Write-Host '[1/5] Preparing Python environment...' -ForegroundColor Cyan
if (-not (Test-Path $Py)) {
    $base = Find-Python
    if (-not $base) { throw 'Python 3.11+ not found. Install it from https://www.python.org and re-run.' }
    & $base -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create the virtual environment.' }
}
& $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }
# --no-deps: Fluent-Widgets requires the full PySide6 (~600 MB); PySide6-Essentials is all we need
& $Py -m pip install --disable-pip-version-check -q --no-deps 'PySide6-Fluent-Widgets>=1.5'
if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }

# 2. Stop a running ClipboardPlus (so the new code is used)
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*run.pyw*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Stop-Process -Name ClipboardPlus -Force -ErrorAction SilentlyContinue

# 3. Migrate from CopyQ (only if it is running: starting it would clear its temporary tabs)
Write-Host '[2/5] Checking CopyQ...' -ForegroundColor Cyan
$copyq = Find-CopyQ
if ($copyq) {
    & $copyq eval '1' *> $null
    if ($LASTEXITCODE -eq 0) {
        $answer = Read-Host '      Import text history from CopyQ? [Y/n]'
        if ($answer -eq '' -or $answer -match '^[Yy]') {
            Push-Location $Root
            & $Py -m clipboardplus.import_copyq $copyq
            Pop-Location
        }
        & $copyq config autostart false *> $null
        & $copyq exit *> $null
        Write-Host '      CopyQ stopped and its autostart disabled.'
    } else {
        & $copyq config autostart false *> $null
    }
    Remove-ItemProperty -Path $RunKey -Name 'CopyQ' -ErrorAction SilentlyContinue
}

# 4. Registry: disable Windows clipboard history and free Win+V
Write-Host '[3/5] Freeing Win+V from Windows...' -ForegroundColor Cyan
if (-not (Test-Path $BackupFile)) {
    @{
        EnableClipboardHistory = Get-RegValue $ClipKey 'EnableClipboardHistory'
        DisabledHotkeys        = Get-RegValue $AdvKey 'DisabledHotkeys'
    } | ConvertTo-Json | Set-Content -Path $BackupFile -Encoding UTF8
    Write-Host "      Original registry values saved to $BackupFile"
}
if (-not (Test-Path $ClipKey)) { New-Item -Path $ClipKey -Force | Out-Null }
Set-ItemProperty -Path $ClipKey -Name 'EnableClipboardHistory' -Value 0 -Type DWord
$hotkeys = [string](Get-RegValue $AdvKey 'DisabledHotkeys')
$needExplorerRestart = $false
if ($hotkeys -notmatch 'V') {
    Set-ItemProperty -Path $AdvKey -Name 'DisabledHotkeys' -Value ($hotkeys + 'V') -Type String
    $needExplorerRestart = $true
}

# 5. Autostart
Write-Host '[4/5] Enabling autostart...' -ForegroundColor Cyan
Push-Location $Root
& $Py -c 'from clipboardplus import session; session.set_autostart(True)'
Pop-Location

# 6. Restart Explorer if needed, then launch
Write-Host '[5/5] Starting ClipboardPlus...' -ForegroundColor Cyan
if ($needExplorerRestart) {
    $answer = Read-Host '      Explorer must restart to release Win+V. Restart now? [Y/n]'
    if ($answer -eq '' -or $answer -match '^[Yy]') {
        Stop-Process -Name explorer -Force
        Start-Sleep -Seconds 2
        if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer.exe }
        Start-Sleep -Seconds 2
    }
}
Start-Process -FilePath $PyW -ArgumentList "`"$(Join-Path $Root 'run.pyw')`" --autostart" -WorkingDirectory $Root
Write-Host ''
Write-Host 'Done. Press Win+V to open ClipboardPlus (tray icon: right-click for options).' -ForegroundColor Green
