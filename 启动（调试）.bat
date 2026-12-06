@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"
if exist "%~dp0portable.txt" set "DAIFEIMAO_HOME=%~dp0data"

echo 正在启动大肥猫（调试模式，关闭窗口后这里会显示退出码）...
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo 没有找到 python 命令。
    echo 请先安装 Python 3.8+ 并勾选 "Add python.exe to PATH"。
    pause
    exit /b 1
)

python "%~dp0app.py"
set "CODE=%errorlevel%"
echo.
echo 退出码：%CODE%
if not "%CODE%"=="0" (
    echo 如果上面有报错，把这段信息发给我；也可以查看数据目录里的 error.log。
)
pause
