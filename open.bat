@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%PATH%;%USERPROFILE%\.local\bin"
uv run app.py
if errorlevel 1 pause
