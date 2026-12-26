@echo off
pushd "%~dp0"
python nnc6521_console.py
if errorlevel 1 pause
popd
