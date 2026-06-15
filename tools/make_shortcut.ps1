$env = "C:\envs\framecrop"
$proj = Split-Path -Parent $PSScriptRoot
$desktop = [Environment]::GetFolderPath('Desktop')

$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path $desktop "FrameCropper.lnk"))
$lnk.TargetPath = Join-Path $env "pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $proj "run.py") + '"'
$lnk.WorkingDirectory = $proj
$lnk.IconLocation = Join-Path $proj "assets\icon.ico"
$lnk.Description = "FrameCropper - video/GIF frame crop & export"
$lnk.Save()
Write-Output ("Created: " + (Join-Path $desktop "FrameCropper.lnk"))
