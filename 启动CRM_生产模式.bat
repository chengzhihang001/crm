@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

REM ============================================================
REM 法律服务 CRM v1.4.1 生产模式一键启动（单进程同时提供页面与 API）
REM 访问地址：http://127.0.0.1:8008 ；无需安装 Node / npm
REM ============================================================

if not exist "%~dp0backend\.env" (
  echo [错误] 未找到配置文件 backend\.env
  echo 请复制 backend\.env.production.example 为 backend\.env 并填写正确的数据库密码后再运行本脚本。
  pause
  exit /b 1
)

REM 定位 Python（优先环境变量 CRM_PYTHON，其次 PATH 中 python，其次本机默认安装路径）
set "PY=%CRM_PYTHON%"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 (set "PY=python") else (
    if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe" (
      set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
    )
  )
)
if not defined PY (
  echo [错误] 未找到 Python，请安装 Python 3.10+ 或设置 CRM_PYTHON 指向 python.exe。
  pause
  exit /b 1
)

REM 1) MySQL（若 3307 未监听且存在项目内置 MySQL 则自动拉起）
set "MYSQL_EXE="
for /d %%D in ("%~dp0_runtime\mysql-*") do if exist "%%D\bin\mysqld.exe" set "MYSQL_EXE=%%D\bin\mysqld.exe"

netstat -ano | findstr ":3307 " | findstr LISTENING >nul
if errorlevel 1 (
  if defined MYSQL_EXE (
    echo [1/2] 启动项目内置 MySQL 3307 ...
    start "CRM-MySQL-3307" /min "%MYSQL_EXE%" --defaults-file="%~dp0_runtime\my.ini"
    timeout /t 6 /nobreak >nul
  ) else (
    echo [1/2] 未检测到 3307 监听，使用外部数据库，请确认数据库服务已启动。
  )
) else (
  echo [1/2] MySQL 3307 已在运行
)

REM 2) 启动生产服务（进程环境变量优先于 .env，强制开启前端托管与生产关闭 DEBUG）
netstat -ano | findstr ":8008 " | findstr LISTENING >nul
if errorlevel 1 (
  echo [2/2] 启动生产服务 8008 ...
  powershell -NoProfile -Command "$env:SERVE_FRONTEND='true'; $env:DEBUG='false'; $env:PYTHONPATH='.'; Start-Process -FilePath '%PY%' -ArgumentList '-m','uvicorn','app.main:app','--host','0.0.0.0','--port','8008' -WorkingDirectory '%~dp0backend' -WindowStyle Minimized"
  timeout /t 5 /nobreak >nul
) else (
  echo [2/2] 8008 端口已在监听，直接打开页面。
)

start "" "http://127.0.0.1:8008"
echo 生产环境已就绪：http://127.0.0.1:8008
endlocal
