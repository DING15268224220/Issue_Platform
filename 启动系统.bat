@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys;assert sys.version_info >= (3,10)" 2>nul
if errorlevel 1 goto needpython
"%PY%" -c "import requests,flask,waitress" 2>nul
if errorlevel 1 (
  echo 正在创建项目虚拟环境并安装依赖...
  python -m venv .venv
  if errorlevel 1 goto fail
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto fail
  set "PY=.venv\Scripts\python.exe"
)
echo TraceKit - Issue 自动分类、缺陷分析与开发辅助系统
echo 1. 网页版（演示）
echo 2. 桌面窗口（演示）
echo 3. 团队版（需按 README 创建账号）
choice /c 123 /n /m "请选择 1 / 2 / 3："
if errorlevel 3 goto team
if errorlevel 2 goto desktop
"%PY%" run.py --open
goto end
:desktop
"%PY%" run.py --desktop
goto end
:team
"%PY%" run.py --team --open
goto end
:needpython
echo 请安装 Python 3.10 或更高版本，并加入 PATH。
goto end
:fail
echo 环境准备失败，请参考 README.md 手动安装。
:end
pause
