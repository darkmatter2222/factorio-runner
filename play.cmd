@echo off
cd /d "%~dp0"
python runner.py play %*
exit /b %errorlevel%
