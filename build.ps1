# Build ClipboardPlus.exe with PyInstaller (one-folder build: fast start, no temp extraction).
# Run via build.bat. Output: dist\ClipboardPlus\ClipboardPlus.exe (+ desktop / Start menu shortcuts).

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Build = Join-Path $Root 'build'
$Dist = Join-Path $Root 'dist'
$Exe = Join-Path $Dist 'ClipboardPlus\ClipboardPlus.exe'
$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

if (-not (Test-Path $Py)) { throw 'Run install.bat first (the .venv is missing).' }

Write-Host '[1/5] Installing PyInstaller...' -ForegroundColor Cyan
& $Py -m pip install --disable-pip-version-check -q 'pyinstaller>=6.10'
if ($LASTEXITCODE -ne 0) { throw 'pip install pyinstaller failed.' }

Write-Host '[2/5] Stopping running ClipboardPlus...' -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*run.pyw*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Stop-Process -Name ClipboardPlus -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 800

Write-Host '[3/5] Building (takes a minute)...' -ForegroundColor Cyan
$icon = Join-Path $Build 'icon.ico'
& $Py (Join-Path $Root 'packaging\make_icon.py') $icon | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed.' }

$excludes = @('tkinter', 'unittest', 'pytest', '_pytest', 'pydoc', 'test',
              'qfluentwidgets.multimedia', 'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
              'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf', 'PySide6.QtWebEngineCore',
              'PySide6.QtSql', 'PySide6.QtTest', 'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets',
              'PySide6.QtDBus', 'PySide6.QtConcurrent', 'PySide6.QtDesigner', 'PySide6.QtHelp',
              'PySide6.QtUiTools', 'PySide6.QtPrintSupport')
$pyiArgs = @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
          '--windowed', '--onedir', '--name', 'ClipboardPlus', '--icon', $icon,
          '--paths', $Root, '--distpath', $Dist, '--workpath', (Join-Path $Build 'work'),
          '--specpath', $Build)
foreach ($m in $excludes) { $pyiArgs += @('--exclude-module', $m) }
$pyiArgs += (Join-Path $Root 'run.pyw')
& $Py @pyiArgs
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Exe)) { throw 'PyInstaller build failed.' }
# software OpenGL fallback (20 MB): a widgets-only app never needs it
Remove-Item (Join-Path $Dist 'ClipboardPlus\_internal\PySide6\opengl32sw.dll') -ErrorAction SilentlyContinue

Write-Host '[4/5] Shortcuts and autostart...' -ForegroundColor Cyan
$shell = New-Object -ComObject WScript.Shell
$links = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'ClipboardPlus.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'ClipboardPlus.lnk')
)
foreach ($path in $links) {
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $Exe
    $lnk.WorkingDirectory = Split-Path $Exe
    $lnk.IconLocation = "$Exe,0"
    $lnk.Description = 'ClipboardPlus'
    $lnk.Save()
}
Set-ItemProperty -Path $RunKey -Name 'ClipboardPlus' -Value "`"$Exe`" --autostart"

Write-Host '[5/5] Starting ClipboardPlus.exe...' -ForegroundColor Cyan
Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe)

$size = (Get-ChildItem (Split-Path $Exe) -Recurse | Measure-Object Length -Sum).Sum / 1MB
Write-Host ''
Write-Host ("Done. {0}  ({1:N0} MB)" -f $Exe, $size) -ForegroundColor Green
Write-Host 'Shortcuts created on the desktop and in the Start menu; autostart now uses the exe.'
