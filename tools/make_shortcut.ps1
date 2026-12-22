$proj = Split-Path -Parent $PSScriptRoot
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) 'FrameCropper.lnk'
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$lnk.TargetPath = Join-Path $proj 'FrameCropper.bat'
$lnk.WorkingDirectory = $proj
$lnk.IconLocation = Join-Path $proj 'assets\icon.ico'
$lnk.WindowStyle = 7
$lnk.Save()
Write-Output "Created $path"
