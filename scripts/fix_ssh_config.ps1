# 修复 Windows SSH config
# 运行: 右键 PowerShell 执行，或在终端输入:
#   powershell -ExecutionPolicy Bypass -File "S:\0_Obsidian\my_study_library\my_blog\Linux开发\RDK_X5_Doc\fix_ssh_config.ps1"

$sshDir = "$env:USERPROFILE\.ssh"
$configPath = "$sshDir\config"

# 备份
if (Test-Path $configPath) {
    Copy-Item $configPath "$configPath.bak" -Force
    Write-Host "已备份旧配置到 config.bak" -ForegroundColor Yellow
}

# 通过 WSL 自动获取板子当前 WiFi IP
Write-Host "正在通过 WSL 查找板子 IP..." -ForegroundColor Cyan
$boardIP = (wsl -e bash -c "ssh -o ConnectTimeout=3 rdkx5 'hostname -I' 2>/dev/null") -split '\s+' | Select-Object -First 1

if (-not $boardIP) {
    Write-Host "WSL 无法连接板子，使用上次已知 IP" -ForegroundColor Yellow
    $boardIP = "192.168.1.13"
}

Write-Host "板子 IP: $boardIP" -ForegroundColor Green

# 写入新配置
@"
Host rdkx5
    HostName $boardIP
    User sunrise
    IdentityFile ~/.ssh/id_rdk_x5
    StrictHostKeyChecking no
    UserKnownHostsFile /dev/null
    LogLevel ERROR
    ServerAliveInterval 30
    ServerAliveCountMax 3
    ConnectTimeout 5
"@ | Set-Content -Path $configPath -Encoding UTF8NoBOM

Write-Host ""
Write-Host "SSH config 已更新:" -ForegroundColor Green
Write-Host "  - 清理了所有旧 IP 条目"
Write-Host "  - rdkx5 -> $boardIP"
Write-Host "  - 添加 ConnectTimeout=5 + ServerAliveInterval=30"
Write-Host ""
Write-Host "测试: ssh rdkx5" -ForegroundColor Cyan
Write-Host ""
Write-Host "提示: 如果以后 IP 又变了，重新跑一次本脚本即可自动更新" -ForegroundColor DarkGray
