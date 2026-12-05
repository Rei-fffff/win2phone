@echo off
setlocal
title Win2Phone
cd /d "%~dp0pc"

set "PYW=.venv\Scripts\pythonw.exe"
set "SLEEP=%SystemRoot%\System32\timeout.exe"

if not exist "%PYW%" goto :noenv

rem Already running? Launch gui.py once more: it talks to the running window
rem over a local socket, raises it, then exits without touching port 19010.
rem Keep this file ASCII-only -- cmd reads .bat in the OEM codepage and a
rem UTF-8 comment can be split into bogus commands.
netstat -ano | findstr ":19010" | findstr "LISTENING" >nul
if not errorlevel 1 (
    start "" "%PYW%" gui.py
    exit /b 0
)

start "" "%PYW%" gui.py

set /a n=0
:wait
%SLEEP% /t 1 /nobreak >nul 2>nul
netstat -ano | findstr ":19010" | findstr "LISTENING" >nul
if not errorlevel 1 goto :done
set /a n+=1
if %n% lss 20 goto :wait

echo [error] console did not start. log follows:
echo ------------------------------------------------------------
if exist app.log type app.log
echo ------------------------------------------------------------
pause
exit /b 1

:noenv
echo [error] virtualenv missing: %CD%\%PYW%
echo.
echo Run once:
echo     python -m venv .venv
echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
echo.
pause
exit /b 1

:done
exit /b 0
