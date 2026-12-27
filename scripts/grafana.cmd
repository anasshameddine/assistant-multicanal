@echo off
cd /d "%~dp0.."
docker compose --profile monitoring up -d prometheus grafana
if errorlevel 1 goto fin
timeout /t 20 /nobreak >nul
start http://127.0.0.1:3000
:fin
pause
