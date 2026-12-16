@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo 正在为 TraceKit 安装本地 AI，请预留 2 GB 空间。首次安装需联网。
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -c "import llama_cpp"
if errorlevel 1 goto fail
.venv\Scripts\python.exe install_ai.py
if errorlevel 1 goto fail
echo 本地 AI 已就绪，请重新运行启动系统.bat
goto end
:fail
echo 安装失败，请检查 Python 版本和网络，或使用离线检索模式。
:end
pause
