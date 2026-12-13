@echo off
cd /d "%~dp0"
python deploy\init.py
if errorlevel 1 goto failed
docker compose -f deploy\compose.yml up --build -d --wait
if errorlevel 1 goto failed
echo Play: http://127.0.0.1:18080
echo Admin: http://127.0.0.1:18081
start "" "http://127.0.0.1:18080"
exit /b 0
:failed
pause
exit /b 1
