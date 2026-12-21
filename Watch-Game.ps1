# Opens the wide dashboard when Star Citizen starts and closes it when the game exits.
# Run it once at sign-in (see "Start with the game" in README.md); it checks every few seconds and is otherwise idle.
param([int]$Every = 5, [int]$Port = 8750)

$here = $PSScriptRoot
$profileDir = Join-Path $here '.browser'

function Get-DashWindow {   # the Edge window the launcher opened: it is the only Edge using this profile folder
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
        Where-Object { $_.CommandLine -like "*$profileDir*" }
}
function Get-DashServer {   # the dashboard's own server: Python running server.py and listening on the port
    $owners = (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).OwningProcess
    foreach ($id in $owners | Select-Object -Unique) {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
        if ($p.Name -like 'python*' -and $p.CommandLine -like '*server.py*') { $p }
    }
}
function Stop-Dash {
    Get-DashWindow | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-DashServer | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

$mine = $false   # true while a dashboard this script opened is up
while ($true) {
    $game = [bool](Get-Process StarCitizen -ErrorAction SilentlyContinue)
    if ($game -and -not $mine) {
        if (-not (Get-DashWindow)) {
            Get-DashServer | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
            Start-Process cmd.exe -ArgumentList '/c', "`"$(Join-Path $here 'Start-Dashboard-Wide.cmd')`"" -WorkingDirectory $here -WindowStyle Minimized
        }
        $mine = $true
    } elseif (-not $game -and $mine) {
        Stop-Dash
        $mine = $false
    }
    Start-Sleep -Seconds $Every
}
