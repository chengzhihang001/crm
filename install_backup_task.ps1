# Install or update the CRM daily database backup scheduled task.
# Usage (run as Administrator):
#   powershell -ExecutionPolicy Bypass -File install_backup_task.ps1 [-TaskTime "02:30"] [-KeepDays 30]
param(
    [string]$TaskName = "LegalCRM_DailyBackup",
    [string]$TaskTime = "02:30",
    [int]$KeepDays = 30
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ScriptPath = Join-Path $RootDir "backend\scripts\daily_backup.py"
if (-not (Test-Path $ScriptPath)) {
    throw "Backup script not found: $ScriptPath"
}

$PythonExe = $env:CRM_PYTHON
if (-not $PythonExe) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        $PythonExe = $cmd.Source
    } elseif (Test-Path "C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe") {
        $PythonExe = "C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
    } else {
        throw "python.exe not found. Please install Python 3.10+ or set CRM_PYTHON."
    }
}

$actionArgs = ('"{0}" --keep-days {1}' -f $ScriptPath, $KeepDays)
$action = New-ScheduledTaskAction -Execute $PythonExe -Argument $actionArgs -WorkingDirectory (Join-Path $RootDir "backend")
$trigger = New-ScheduledTaskTrigger -Daily -At $TaskTime
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "Legal CRM daily MySQL full backup (keep $KeepDays days) at $TaskTime" -Force | Out-Null

Write-Host "Scheduled task registered: $TaskName (daily at $TaskTime, keep $KeepDays days)"
Write-Host "Run command: $PythonExe $actionArgs"
