@echo off
setlocal
title Plan A - 06 Buoc 3 (Chi giu Ultra)
fltmc >nul 2>&1
if not errorlevel 1 goto :elevated
echo   Dang yeu cau quyen quan tri (Administrator) - vui long bam "Yes" tren hop thoai UAC...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs" >nul 2>&1
exit /b

:elevated
call "%~dp0_common.bat"
if errorlevel 1 goto :fail

"%PYEXE%" "%~dp0plan_a_launcher.py" --stage strip-base
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%

:fail
echo.
echo   [X] Khoi tao moi truong that bai. Hay chay file 01 truoc.
echo.
pause
exit /b 1