# =====================================================================
# 本机 → 阿里云服务器 远程一键部署（Windows PowerShell）
#
# 前置：Windows 10/11 自带 OpenSSH 客户端（ssh / scp），已能用密钥登录服务器。
# 用法示例：
#   .\deploy\remote_deploy.ps1 -ServerIp 47.98.xx.xx -KeyFile C:\Users\你\.ssh\id_rsa
#   .\deploy\remote_deploy.ps1 -ServerIp 47.98.xx.xx -KeyFile ... -Domain crm.example.com
#
# 说明：本脚本会
#   1) 把 CRM_v1.4.0_部署包.zip 上传到服务器 /tmp
#   2) 在服务器解压到 /opt/crm 并执行 deploy/deploy_server.sh
#   3) 回显部署结果
# 密码登录无法在脚本中自动完成（OpenSSH 不支持回填密码），请先配置密钥登录。
# =====================================================================
param(
    [Parameter(Mandatory = $true)][string]$ServerIp,
    [string]$User = "root",
    [Parameter(Mandatory = $true)][string]$KeyFile,
    [string]$ZipPath = "",
    [string]$Domain = "_",
    [string]$DbPass = "",
    [string]$AdminPass = "",
    [int]$SshPort = 22
)

$ErrorActionPreference = "Stop"

if (-not $ZipPath) {
    $ZipPath = Join-Path (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) "..\CRM_v1.4.0_部署包.zip"
    $ZipPath = [System.IO.Path]::GetFullPath($ZipPath)
}
if (-not (Test-Path $ZipPath)) { throw "未找到部署包：$ZipPath" }
if (-not (Test-Path $KeyFile)) { throw "未找到密钥文件：$KeyFile" }

Write-Host "==> 检查 SSH 连通性 $User@$ServerIp" -ForegroundColor Cyan
& ssh -i $KeyFile -p $SshPort -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 "$User@$ServerIp" "echo OK"
if ($LASTEXITCODE -ne 0) { throw "SSH 连接失败，请确认服务器 IP、密钥、安全组已放行 22 端口" }

Write-Host "==> 上传部署包（约 2MB）" -ForegroundColor Cyan
& scp -i $KeyFile -P $SshPort -o StrictHostKeyChecking=accept-new $ZipPath "$User@${ServerIp}:/tmp/crm_pkg.zip"
if ($LASTEXITCODE -ne 0) { throw "上传失败" }

Write-Host "==> 服务器端解压并执行一键部署（可能需要数分钟）" -ForegroundColor Cyan
$remoteArgs = "DOMAIN='$Domain'"
if ($DbPass) { $remoteArgs += " DB_PASS='$DbPass'" }
if ($AdminPass) { $remoteArgs += " ADMIN_PASS='$AdminPass'" }

$remoteCmd = @"
set -e
mkdir -p /opt/crm
cd /tmp && rm -rf crm_unzip && mkdir crm_unzip
unzip -q -o crm_pkg.zip -d crm_unzip
cp -a crm_unzip/CRM_v1.4.0_部署包/. /opt/crm/
cd /opt/crm
$remoteArgs bash deploy/deploy_server.sh
"@

& ssh -i $KeyFile -p $SshPort -o StrictHostKeyChecking=accept-new "$User@$ServerIp" $remoteCmd
if ($LASTEXITCODE -ne 0) { throw "服务器端部署失败，请查看上方输出或 journalctl -u crm-backend" }

Write-Host "`n部署完成，请访问 http://$ServerIp/" -ForegroundColor Green
Write-Host "别忘了：阿里云安全组放行 80/443，并立即修改默认密码。" -ForegroundColor Yellow
