@echo off
setlocal
cd /d "%~dp0"
wsl.exe -d Ubuntu -u root -- bash ./tools/stack.sh start || goto fail
powershell.exe -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath wsl.exe -ArgumentList '-d Ubuntu -u root -- bash ./tools/stack.sh hold' -WorkingDirectory (Get-Location).Path" || goto fail
if /i "%~1"=="--no-browser" exit /b 0
for /f "tokens=2 delims==" %%P in ('findstr /B "ISSUE_PORT=" .env') do start "" "http://127.0.0.1:%%P"
exit /b 0
:fail
echo Check WSL Ubuntu and Docker.
pause
exit /b 1
