@echo off
chcp 65001 >nul
setlocal

rem DaFeiMao (大肥猫) V1 - stable edition launcher.
rem V1 only needs the standard library, but it still needs a 64-bit 3.8+ Python.

cd /d "%~dp0"
if exist "%~dp0portable.txt" set "DAIFEIMAO_HOME=%~dp0data"

set "PYW="
where pythonw >nul 2>nul && set "PYW=pythonw"
if defined PYW (
  start "" %PYW% "%~dp0app.py"
  exit /b 0
)

where pyw >nul 2>nul && (
  start "" pyw "%~dp0app.py"
  exit /b 0
)

where python >nul 2>nul && (
  echo 正在用 python 启动（会保留这个窗口）...
  python "%~dp0app.py"
  pause
  exit /b 0
)

echo.
echo   没有找到 Python。
echo.
echo   请先安装 Python 3.8 或更新版本：https://www.python.org/downloads/
echo   安装时记得勾选 "Add python.exe to PATH"，以及 tcl/tk 组件。
echo.
pause
exit /b 1
