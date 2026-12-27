@echo off
cd /d "%~dp0.."
docker compose logs --no-color --since 45m channels ai suggestions | findstr /v health > logs.log 2>&1
echo Termine. Ecris ok dans le chat.
pause
