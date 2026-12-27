@echo off
chcp 65001 >nul
REM 以管理员权限注册/更新每日自动备份任务（默认每天 02:30，保留 30 天）
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_backup_task.ps1" %*
pause
