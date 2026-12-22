@echo off
rem Star Citizen ship dashboard, wide layout, full screen on a second monitor.
rem To keep your own values out of this file, put the same "set" lines in settings.local.cmd next to it.

rem WIDE_X / WIDE_Y: where that monitor's top-left corner is on the Windows desktop, counted from the
rem top-left corner of the main monitor. See "Fitting your screen" in README.md. 0,0 is the main monitor.
set WIDE_X=0
set WIDE_Y=0
rem WIDE_W / WIDE_H: that monitor's resolution.
set WIDE_W=2560
set WIDE_H=1080
rem STYLE: holo, crt-amber, crt-green, crt-3278 or panel. Leave it empty to keep the look last chosen with the S key.
set STYLE=
rem LAN: 1 lets a phone or tablet on your network open the button panel (its address is printed below); 0 keeps everything on this PC.
set LAN=0

cd /d "%~dp0"
if exist settings.local.cmd call settings.local.cmd
set HOST_ARG=
if "%LAN%"=="1" set HOST_ARG=--host 0.0.0.0
set STYLE_ARG=
if not "%STYLE%"=="" set STYLE_ARG=?style=%STYLE%
rem The browser opens two seconds after the server starts. It uses its own profile folder so that
rem the window goes to the position given here even when Edge is already open. Alt+F4 closes it.
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start msedge --user-data-dir="%~dp0.browser" --no-first-run --disable-extensions --autoplay-policy=no-user-gesture-required --app=http://127.0.0.1:8750/wide%STYLE_ARG% --window-position=%WIDE_X%,%WIDE_Y% --window-size=%WIDE_W%,%WIDE_H% --start-fullscreen"
".venv\Scripts\python.exe" server.py --no-browser %HOST_ARG% %*
