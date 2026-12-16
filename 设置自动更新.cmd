@echo off
chcp 65001 >nul
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -X utf8 -B "%~dp0app\windows_sync.py" --setup
pause
