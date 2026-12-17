# Stops the SaeimaRead container when the launch.cmd window closes.
# launch.cmd runs this once; it starts a hidden copy of itself (outside the launcher's console, so closing
# the window does not end it) that waits for the launcher process to exit and then stops the web container.
param([int]$Watch = 0, [string]$Dir = "")

if ($Watch -eq 0) {
    $launcher = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID").ParentProcessId
    $root = Split-Path -Parent $PSScriptRoot
    $argv = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`" -Watch $launcher -Dir `"$root`""
    Start-Process powershell -WindowStyle Hidden -ArgumentList $argv
    exit 0
}

Wait-Process -Id $Watch -ErrorAction SilentlyContinue
Set-Location -LiteralPath $Dir
docker compose stop web *> $null
