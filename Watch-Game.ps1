# Opens the wide dashboard when Star Citizen starts and closes it when the game exits.
# Run it once at sign-in (see "Start with the game" in README.md); it checks every few seconds and is otherwise idle.
# It keeps no state in memory: a marker file says "the dashboard now open was opened by me", so it still
# closes the dashboard after being restarted, and never closes one you opened by hand.
param([int]$Every = 5, [int]$Port = 8750)

$here = $PSScriptRoot
$profileDir = Join-Path $here '.browser'
$marker = Join-Path $here '.watcher-opened'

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
function Stop-These($list) { foreach ($p in @($list)) { if ($p) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue } } }

while ($true) {
    try {
        $game = [bool](Get-Process StarCitizen -ErrorAction SilentlyContinue)
        if ($game -and -not (Test-Path $marker)) {
            if (-not (Get-DashWindow)) {
                Stop-These (Get-DashServer)
                # hidden: the launcher's console window would otherwise sit in the taskbar, and closing it stops the server
                Start-Process cmd.exe -ArgumentList '/c', "`"$(Join-Path $here 'Start-Dashboard-Wide.cmd')`"" -WorkingDirectory $here -WindowStyle Hidden
                Set-Content -Path $marker -Value (Get-Date -Format s)
            }
        } elseif (-not $game -and (Test-Path $marker)) {
            Stop-These (Get-DashWindow)
            Stop-These (Get-DashServer)
            Remove-Item $marker -Force
        }
    } catch {     # a failed check is noted and tried again on the next pass
        Add-Content -Path (Join-Path $here '.watcher.log') -Value "$(Get-Date -Format s) $($_.Exception.Message)" -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds $Every
}
