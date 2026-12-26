@echo off
setlocal EnableExtensions DisableDelayedExpansion
title best_prompt 128 - Uninstall
chcp 65001 >nul
set "PY="
set "NoDefaultCurrentDirectoryInExePath=1"
if not exist "%~dp0best_prompt\scripts\setup.py" goto extract
for %%V in (312 313 314 311 315) do if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
if not defined PY for %%P in (python.exe) do set "PY=%%~$PATH:P"
if not defined PY goto nopython
"%PY%" -I -B -S -X utf8 -c "import sys;sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
if errorlevel 1 goto nopython
"%PY%" -I -B -S -X utf8 "%~dp0best_prompt\scripts\setup.py" uninstall
set "result=%errorlevel%"
goto finish
:extract
echo Please extract the entire ZIP first. Keep the best_prompt folder next to this file.
set "result=1"
goto finish
:nopython
echo Python 3.11+ is required. Make sure python.exe is on PATH.
set "result=1"
:finish
echo.
pause
exit /b %result%
