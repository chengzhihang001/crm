@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
set "MYSQL_BIN=%~dp0_runtime\mysql-26.10.0.1-winx64\bin\mysqld.exe"

REM 1) MySQL（3307）
netstat -ano | findstr ":3307 " | findstr LISTENING >nul
if errorlevel 1 (
  echo [1/3] 启动 MySQL 3307 端口 ...
  start "CRM-MySQL-3307" /min "%MYSQL_BIN%" --defaults-file="%~dp0_runtime\my.ini"
  timeout /t 5 /nobreak >nul
) else (
  echo [1/3] MySQL 3307 已在运行
)

REM 2) CRM 后端（8008）
netstat -ano | findstr ":8008 " | findstr LISTENING >nul
if errorlevel 1 (
  echo [2/3] 启动后端 8008 端口 ...
  start "CRM-后端-8008" /min cmd /c "cd /d "%~dp0backend" && set PYTHONPATH=. && "%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8008"
  timeout /t 4 /nobreak >nul
) else (
  echo [2/3] 后端 8008 已在运行
)

REM 3) CRM 前端（3030）
netstat -ano | findstr ":3030 " | findstr LISTENING >nul
if errorlevel 1 (
  echo [3/3] 启动前端 3030 端口 ...
  start "CRM-前端-3030" /min cmd /c "cd /d "%~dp0frontend" && npm run dev"
  timeout /t 5 /nobreak >nul
) else (
  echo [3/3] 前端 3030 已在运行
)

start "" "http://127.0.0.1:3030"
echo 已启动：http://127.0.0.1:3030  （admin / admin123）
endlocal
