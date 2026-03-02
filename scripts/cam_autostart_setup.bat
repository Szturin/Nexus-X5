@echo off
chcp 65001 >nul
echo ╔══════════════════════════════════════════╗
echo ║  CamBridge 开机自启安装工具              ║
echo ╚══════════════════════════════════════════╝
echo.

:: 获取仓库根目录 (scripts/ 的上一级)
set "SCRIPT_DIR=%~dp0"
set "REPO_DIR=%SCRIPT_DIR%.."
set "CAM_SERVER=%REPO_DIR%\cambridge\cam_server.py"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_FILE=%STARTUP_DIR%\CamBridge.vbs"

:: 检查 cam_server.py 是否存在
if not exist "%CAM_SERVER%" (
    echo [错误] 未找到 cam_server.py: %CAM_SERVER%
    pause
    exit /b 1
)

:: 检查 Python
where pythonw >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 pythonw.exe，请确认 Python 已安装并加入 PATH
    pause
    exit /b 1
)

:: 获取 pythonw 完整路径
for /f "delims=" %%i in ('where pythonw') do set "PYTHONW=%%i"

:: 创建 VBS 静默启动脚本到 Startup 目录
echo 正在安装到 Windows 启动项...
(
echo Set WshShell = CreateObject^("WScript.Shell"^)
echo WshShell.Run """%PYTHONW%"" ""%CAM_SERVER%""", 0, False
) > "%VBS_FILE%"

echo.
echo [OK] 安装完成！
echo.
echo   启动脚本: %VBS_FILE%
echo   摄像头服务: %CAM_SERVER%
echo.
echo   - 每次开机自动后台启动 cam_server.py
echo   - 板端直接运行: python3 remote_infer.py
echo   - 浏览器预览: http://localhost:9200
echo.

:: 立即启动一次
echo 正在启动 CamBridge...
start "" wscript "%VBS_FILE%"

:: 等待启动
timeout /t 2 /nobreak >nul

:: 验证是否启动成功
netstat -an | findstr ":9200" >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] CamBridge 已在后台运行 (端口 9200)
) else (
    echo [!] 启动中，请稍等几秒后检查 http://localhost:9200
)

echo.
echo 按任意键退出...
pause >nul
