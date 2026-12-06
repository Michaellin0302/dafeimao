@echo off
chcp 65001 >nul
setlocal

rem Launcher for DaFeiMao (大肥猫) V2.
rem The bundled wheels only support 64-bit CPython 3.11 - 3.14.
rem We test each candidate interpreter before using it, so a newer Python
rem on PATH (e.g. 3.15) can never silently break the app.

cd /d "%~dp0"
if exist "%~dp0portable.txt" set "DAIFEIMAO_HOME=%~dp0data"
set "PYTHONOPTIMIZE="

set "PYW="
set "PY="

rem --- 1) py launcher: try each supported version explicitly ---------------
for %%V in (3.14 3.13 3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys; sys.exit(0 if sys.maxsize > 2**32 else 1)" >nul 2>nul
    if not errorlevel 1 (
      set "PY=py -%%V"
      set "PYW=pyw -%%V"
    )
  )
)

rem --- 2) plain python on PATH, if its version is supported ----------------
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,14) and sys.maxsize > 2**32 else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PY=python"
    set "PYW=pythonw"
  )
)

rem --- 3) well-known per-user install locations --------------------------
if not defined PY (
  for %%V in (314 313 312 311) do (
    if not defined PY (
      if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        set "PYW=%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe"
      )
    )
  )
)

if not defined PY goto no_python

rem Prefer a windowless interpreter; fall back to a console window that
rem stays open so the user can read the error.
if defined PYW (
  start "" %PYW% "%~dp0bootstrap.py"
  exit /b 0
)

%PY% "%~dp0bootstrap.py"
set "CODE=%errorlevel%"
if not "%CODE%"=="0" pause
exit /b %CODE%

:no_python
echo.
echo 没有找到可用的 64 位 Python（需要 3.11 - 3.14）。
echo.
echo 这个包自带了程序要用的库，但需要电脑上已经装好 Python。
echo 装 Python 时请勾选 "Add python.exe to PATH"。
echo.
echo 想看详细原因：双击「检查环境.bat」。
echo.
pause
exit /b 1
