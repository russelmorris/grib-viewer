# Creates Desktop + Start Menu shortcuts named "GRIB-Viewer" that launch
# weather4d straight from source via the venv's pythonw.exe (no .bat, no
# PyInstaller build — always runs the latest code in src\).
# Idempotent — re-running just overwrites existing shortcuts.

$repo    = 'C:\code\grib'
$pythonw = Join-Path $repo '.venv\Scripts\pythonw.exe'

if (-not (Test-Path $pythonw)) {
    Write-Error "pythonw.exe not found at $pythonw -- rebuild the venv: uv venv --python C:/Python313/python.exe; uv pip install -e ."
    exit 1
}

$shell     = New-Object -ComObject WScript.Shell
$desktop   = [Environment]::GetFolderPath('Desktop')
$startmenu = [Environment]::GetFolderPath('Programs')

foreach ($dir in @($desktop, $startmenu)) {
    if (-not (Test-Path $dir)) { continue }
    $lnk = Join-Path $dir 'GRIB-Viewer.lnk'
    if (Test-Path $lnk) { Remove-Item $lnk -Force }
    $sc = $shell.CreateShortcut($lnk)
    # pythonw.exe = no console window; -m weather4d runs the package directly.
    $sc.TargetPath       = $pythonw
    $sc.Arguments        = '-m weather4d'
    $sc.WorkingDirectory = $repo
    $sc.IconLocation     = "$pythonw,0"
    $sc.Description      = 'weather4d - GRIB + GPX viewer (source mode, latest code)'
    $sc.Save()
    Write-Output "Wrote: $lnk"
}
