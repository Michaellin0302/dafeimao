@echo off
chcp 65001 >nul
setlocal

rem DaFeiMao (大肥猫) V2 - offline environment check.
rem Writes a full report and opens it in Notepad. This never launches the app.

cd /d "%~dp0"
set "PYTHONOPTIMIZE="
set "PY="

echo DaFeiMao V2 - environment check
echo.

for %%V in (3.14 3.13 3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys; sys.exit(0 if sys.maxsize > 2**32 else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=py -%%V"
  )
)

if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,14) and sys.maxsize > 2**32 else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)

if not defined PY (
  for %%V in (314 313 312 311) do (
    if not defined PY (
      if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
      )
    )
  )
)

if not defined PY goto no_python

set "REPORT=%APPDATA%\DaFeiMao\environment-check.txt"
if not exist "%APPDATA%\DaFeiMao" mkdir "%APPDATA%\DaFeiMao"
%PY% -X utf8 -X faulthandler -u "%~dp0bootstrap.py" --check > "%REPORT%" 2>&1
set "CODE=%errorlevel%"
echo Exit code: %CODE%
echo Report: %REPORT%
start "" notepad.exe "%REPORT%"
echo This is a diagnostic window. Closing it does not launch the app.
pause
exit /b %CODE%

:no_python
echo No supported 64-bit Python (3.11 - 3.14) was found.
echo.
echo Install Python from python.org and tick "Add python.exe to PATH".
pause
exit /b 1
