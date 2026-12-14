@echo off
cd /d %~dp0
echo ==========================================
echo    日志自动化系统 - 一键安装依赖
echo ==========================================
echo.

rem ---------- Python ----------
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [错误] 未检测到 Python。请先安装 Python 3.10 或更高版本：
  echo        https://www.python.org/downloads/
  echo        安装时务必勾选 "Add Python to PATH"。
  pause
  exit /b 1
)
%PY% -c "import sys;raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [错误] Python 版本过低，请安装 3.10 或更高版本。
  pause
  exit /b 1
)
echo [1/3] Python 已就绪
%PY% --version

rem ---------- Node.js ----------
where node >nul 2>nul
if errorlevel 1 (
  echo [警告] 未检测到 Node.js。企业微信命令行工具需要 Node.js 18+：
  echo        https://nodejs.org/
  echo        安装完成后请重新运行本脚本。
  pause
  exit /b 1
)
echo [2/3] Node.js 已就绪
node --version

rem ---------- Python 依赖 ----------
echo [3/3] 安装 Python 依赖（首次较慢，请耐心等待）...
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo 默认源安装失败，改用国内镜像重试...
  %PY% -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  if errorlevel 1 (
    echo [错误] Python 依赖安装失败，请检查网络后重试。
    pause
    exit /b 1
  )
)

rem ---------- 企微命令行 ----------
echo 安装企业微信命令行工具（装一次长期有效）...
call npm install --prefix "%~dp0tools\wecom" @wecom/cli
if errorlevel 1 (
  echo [警告] 企微命令行安装失败，多为网络问题。也可稍后在程序
  echo        设置 - 基础设置 里点“一键安装”重试。
)

echo.
echo 安装完成：双击 start.bat 启动程序。
pause
