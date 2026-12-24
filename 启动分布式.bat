@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "MODE=start"
if /i "%~1"=="--build" set "MODE=build"
wsl.exe -d Ubuntu -u root -- bash ./tools/stack.sh %MODE% || goto fail
powershell.exe -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath wsl.exe -ArgumentList '-d Ubuntu -u root -- bash ./tools/stack.sh hold' -WorkingDirectory (Get-Location).Path" || goto fail
if /i "%~1"=="--no-browser" exit /b 0
for /f "tokens=2 delims==" %%P in ('findstr /B "ISSUE_PORT=" .env') do start "" "http://127.0.0.1:%%P"
exit /b 0
:fail
echo 启动失败，请查看上方提示。请勿删除原 .env 或数据卷。
if /i "%~1"=="--no-browser" exit /b 1
pause
exit /b 1
