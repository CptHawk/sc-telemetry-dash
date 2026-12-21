@echo off
rem Star Citizen ship dashboard. Add --host 0.0.0.0 to open it from a tablet/phone on your LAN.
cd /d "%~dp0"
".venv\Scripts\python.exe" server.py %*
