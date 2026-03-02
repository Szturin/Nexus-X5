@echo off
chcp 65001 >nul
echo 正在卸载 CamBridge 开机自启...

:: 删除启动项
set "VBS_FILE=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\CamBridge.vbs"
if exist "%VBS_FILE%" (
    del "%VBS_FILE%"
    echo [OK] 启动项已删除
) else (
    echo [!] 启动项不存在
)

:: 结束进程
taskkill /f /im pythonw.exe /fi "WINDOWTITLE eq " >nul 2>&1
echo [OK] 已停止 CamBridge 后台进程
echo.
pause
