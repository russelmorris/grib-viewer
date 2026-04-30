# Creates Desktop + Start Menu shortcuts named "GRIB-Viewer" that launch
# the weather4d app via the project venv.  Idempotent — re-running just
# overwrites the existing shortcuts.

$shell    = New-Object -ComObject WScript.Shell
$desktop  = [Environment]::GetFolderPath('Desktop')
$startmenu = [Environment]::GetFolderPath('Programs')
$pythonw  = 'C:\code\grib\.venv\Scripts\pythonw.exe'
$python   = 'C:\code\grib\.venv\Scripts\python.exe'
$workdir  = 'C:\code\grib'

# Use pythonw.exe so no console window flashes; fall back to python.exe.
$target = if (Test-Path $pythonw) { $pythonw } else { $python }

foreach ($dir in @($desktop, $startmenu)) {
    $lnk = Join-Path $dir 'GRIB-Viewer.lnk'
    $sc = $shell.CreateShortcut($lnk)
    $sc.TargetPath        = $target
    $sc.Arguments         = '-m weather4d'
    $sc.WorkingDirectory  = $workdir
    $sc.IconLocation      = "$target,0"
    $sc.Description       = 'weather4d - GRIB + GPX viewer'
    $sc.Save()
    Write-Output "Wrote: $lnk"
}
