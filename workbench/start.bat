@echo off
cd /d %~dp0
set "PYW="

rem 1) 发布包内置 Python 运行时（无需安装 Python）
if exist "%~dp0runtime\python\pythonw.exe" set "PYW=%~dp0runtime\python\pythonw.exe"

rem 2) 开发机固定路径（存在则优先）
rem 2) 已移除旧开发机的固定路径，回退到 PATH 中的 pythonw / pyw

rem 3) PATH 中的 pythonw
if not defined PYW (
  where pythonw >nul 2>nul && set "PYW=pythonw"
)

rem 4) Python 官方启动器自带的 pyw
if not defined PYW (
  where pyw >nul 2>nul && set "PYW=pyw"
)

if not defined PYW (
  echo [错误] 未找到 Python，请先双击“安装.bat”完成安装。
  pause
  exit /b 1
)

start "日志自动化系统" /min "%PYW%" main.py
