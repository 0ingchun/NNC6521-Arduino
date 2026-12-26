@echo off
cd /d "%~dp0"
python c6_console.py
if errorlevel 1 pause
