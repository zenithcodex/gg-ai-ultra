@echo off
setlocal
title Plan A - 01 Kiem tra va sua moi truong
fltmc >nul 2>&1
if not errorlevel 1 goto :elevated
echo   Dang yeu cau quyen quan tri (Administrator) - vui long bam "Yes" tren hop thoai UAC...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs" >nul 2>&1
exit /b

:elevated
call "%~dp0_common.bat"
if not errorlevel 1 goto :have_python

echo   [*] Khong tim thay python.exe. Dang thu cai Python 3.12 qua winget ...
where winget >nul 2>&1
if errorlevel 1 goto :no_python
winget install --id Python.Python.3.12 -e --silent --accept-source-agreements --accept-package-agreements
echo.
echo   [i] Sau khi cai xong, hay dong cua so nay va mo lai file 01.
pause
exit /b 1

:no_python
echo   [X] May khong co winget nen khong the tu dong cai Python.
echo       Hay cai Python 3.12 hoac 3.13 tu python.org, tich "Add python.exe to PATH",
echo       sau do chay lai file 01.
echo.
pause
exit /b 1

:have_python
"%PYEXE%" "%~dp0plan_a_launcher.py" --stage envcheck
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%