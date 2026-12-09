@echo off
setlocal
title Greenline EA Lab
cd /d "%~dp0"
echo.
echo  ==============================================
echo    GREENLINE EA LAB
echo  ==============================================
echo.

REM ---- find Python: prefer 3.14 to 3.11 (the MetaTrader5 package has wheels up to 3.14)
set "PYCMD="
for %%V in (3.14 3.13 3.12 3.11) do (
  if not defined PYCMD (
    py -%%V -c "import sys" >nul 2>&1 && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD (
  py -3 -c "import sys" >nul 2>&1 && set "PYCMD=py -3"
)
if not defined PYCMD (
  python -c "import sys" >nul 2>&1 && set "PYCMD=python"
)
if not defined PYCMD goto nopython
echo  Using Python: %PYCMD%
%PYCMD% --version

REM ---- create the environment if it is missing or broken
if exist ".venv\Scripts\python.exe" goto haveenv
echo.
echo  Creating the Python environment in .venv ...
if exist ".venv" rmdir /s /q ".venv"
%PYCMD% -m venv .venv
if errorlevel 1 goto venvfail
if not exist ".venv\Scripts\python.exe" goto venvfail
del /q ".venv\installed.ok" >nul 2>&1

:haveenv
set "VPY=.venv\Scripts\python.exe"
if exist ".venv\installed.ok" goto run

echo.
echo  Installing the packages (first start only, takes a minute) ...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto pipfail
echo.
echo  Installing MetaTrader5 (optional, used by the Live check) ...
"%VPY%" -m pip install MetaTrader5
if errorlevel 1 (
  echo.
  echo  NOTE: the MetaTrader5 package could not be installed for this Python version.
  echo  The app works without it; the Live check can still read an account history report.
  echo  To use the direct MT5 connection, install Python 3.14: py install 3.14
  echo  then delete the .venv folder and run start.bat again.
  echo.
)
echo ok> ".venv\installed.ok"

:run
echo.
echo  Starting the app at http://127.0.0.1:8765  (keep this window open; Ctrl+C stops it)
echo.
"%VPY%" run.py
echo.
echo  The app stopped (exit code %errorlevel%). If you see an error above, send it over.
pause
exit /b

:nopython
echo  ERROR: Python was not found.
echo  Install Python 3.14 from python.org or with the Python install manager:  py install 3.14
echo  then run start.bat again.
pause
exit /b 1

:venvfail
echo.
echo  ERROR: could not create the Python environment (.venv). See the messages above.
pause
exit /b 1

:pipfail
echo.
echo  ERROR: installing the packages failed. See the messages above.
echo  Check the internet connection of this machine, then run start.bat again.
pause
exit /b 1
