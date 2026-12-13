# Put the little "My Machine" icon on this Windows desktop.
# Run:  powershell -ExecutionPolicy Bypass -File .\make-shortcut.ps1
$root = $PSScriptRoot
$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'My Machine.lnk'
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = Join-Path $root 'START.bat'
$s.WorkingDirectory = $root
$s.IconLocation = (Join-Path $root 'assets\my-machine.ico') + ',0'
$s.Description = 'My Machine — your photos and writing, read by your own machine'
$s.Save()
Write-Host "Icon placed on the desktop: $lnk"
