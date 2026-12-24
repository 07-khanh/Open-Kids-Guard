@echo off
setlocal EnableExtensions

rem ==========================================================================
rem OpenGuard Kids (OGK-Agent) - Double-Click Windows Setup Launcher
rem Pure ASCII for maximum compatibility across Windows 10/11 code pages.
rem Preserves UAC Administrator elevation; embeds zero credentials or keys.
rem ==========================================================================

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO_ROOT=%%~fI"
set "INSTALL_PS1=%SCRIPT_DIR%install-windows.ps1"
set "INSTALLED_EXE=C:\Program Files\OGK-Agent\OGK-Agent.exe"
if exist "%SCRIPT_DIR%OGK-Agent\OGK-Agent.exe" (
    set "BUNDLE_DIR=%SCRIPT_DIR%OGK-Agent"
    set "WORK_DIR=%SCRIPT_DIR%"
) else (
    set "BUNDLE_DIR=%REPO_ROOT%\dist\OGK-Agent"
    set "WORK_DIR=%REPO_ROOT%"
)
set "LOCAL_BUNDLE_EXE=%BUNDLE_DIR%\OGK-Agent.exe"

rem 1. Verify Administrator privileges (standard Windows UAC prompt if needed)
net session >nul 2>&1
if not "%errorlevel%"=="0" (
    echo Requesting Administrator approval via Windows UAC...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b %errorlevel%
)
cd /d "%WORK_DIR%"

:MENU
cls
echo ========================================================================
echo   OpenGuard Kids (OGK-Agent) - Cai Dat & Quan Ly May Con (Windows)
echo ========================================================================
echo.
echo   Thu muc du an: %REPO_ROOT%
echo   Cong cu cai dat: %INSTALL_PS1%
echo.
if exist "%LOCAL_BUNDLE_EXE%" (
    echo   [OK] Da tim thay goi phan mem: dist\OGK-Agent\OGK-Agent.exe
) else (
    echo   [CHU Y] Chua thay dist\OGK-Agent\OGK-Agent.exe
    echo           Neu cai tu ma nguon, hay build truoc bang: packaging\build-windows.ps1
)
echo.
echo   Chon thao tac:
echo     [1] Cai dat moi + Huong dan ghep doi (First-time Install ^& Setup Wizard)
echo     [2] Cap nhat ban moi an toan (Safe Update - giu nguyen cau hinh/du lieu)
echo     [3] Kiem tra trang thai dich vu OGKAgentService ^& Nhat ky chan doan
echo     [4] Go cai dat sach ^& Khoi phuc DNS he thong (Clean Uninstall)
echo     [5] Thoat
echo.
set /p "CHOICE=Nhap lua chon (1-5): "

if "%CHOICE%"=="1" goto DO_INSTALL
if "%CHOICE%"=="2" goto DO_UPDATE
if "%CHOICE%"=="3" goto DO_STATUS
if "%CHOICE%"=="4" goto DO_UNINSTALL
if "%CHOICE%"=="5" exit /b 0
echo Lua chon khong hop le.
pause
goto MENU

:DO_INSTALL
echo.
echo ------------------------------------------------------------------------
echo  BUOC 1: Cai dat tap tin OGK-Agent vao C:\Program Files\OGK-Agent
echo ------------------------------------------------------------------------
if not exist "%INSTALL_PS1%" (
    echo [LOI] Khong tim thay %INSTALL_PS1%
    pause
    goto MENU
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALL_PS1%" -Mode Install -Source "%BUNDLE_DIR%" -SkipWizard
if not "%errorlevel%"=="0" (
    echo.
    echo [LOI] Qua trinh cai dat khong thanh cong (exit code %errorlevel%).
    pause
    goto MENU
)
echo.
echo ------------------------------------------------------------------------
echo  BUOC 2: Huong dan ghep doi may con (Certificate Pinning ^& Pairing Code)
echo ------------------------------------------------------------------------
echo  Chuan bi san tu may chu phu huynh:
echo    - Dia chi may chu HTTPS (vi du: https://192.168.1.10:8008/api/v1)
echo    - Tep chung chi CA (ca.pem) va doi chieu van tay SHA-256
echo    - Ma ghep doi 8 ky tu tao tren Dashboard phu huynh (hieu luc 10 phut)
echo.
set /p "RUN_SETUP=Ban co muon chay trinh huong dan ghep doi ngay bay gio? (Y/N): "
if /i "%RUN_SETUP%"=="Y" (
    if exist "%INSTALLED_EXE%" (
        "%INSTALLED_EXE%" setup
    ) else (
        echo [LOI] Khong tim thay %INSTALLED_EXE%
    )
)
echo.
pause
goto MENU

:DO_UPDATE
echo.
echo ------------------------------------------------------------------------
echo  Cap nhat OGK-Agent an toan (giu nguyen C:\ProgramData\OGK-Agent)
echo ------------------------------------------------------------------------
powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALL_PS1%" -Mode Update -Source "%BUNDLE_DIR%"
if not "%errorlevel%"=="0" (
    echo [LOI] Cap nhat that bai (exit code %errorlevel%).
) else (
    echo [OK] Cap nhat thanh cong va dich vu OGKAgentService da khoi dong lai.
)
echo.
pause
goto MENU

:DO_STATUS
echo.
echo ------------------------------------------------------------------------
echo  Trang thai dich vu OGKAgentService ^& Tien trinh dang chay
echo ------------------------------------------------------------------------
powershell -NoProfile -Command "Get-Service OGKAgentService -ErrorAction SilentlyContinue | Format-Table Status, Name, DisplayName -AutoSize; Get-Process OGK-Agent -ErrorAction SilentlyContinue | Format-Table Id, ProcessName, SessionId, StartTime -AutoSize; $log='C:\ProgramData\OGK-Agent\startup-diagnostics.log'; if (Test-Path $log) { Write-Host '--- 15 dong cuoi startup-diagnostics.log ---'; Get-Content $log -Tail 15 } else { Write-Host 'Chua co startup-diagnostics.log' }"
echo.
pause
goto MENU

:DO_UNINSTALL
echo.
echo ------------------------------------------------------------------------
echo  Go cai dat sach OGK-Agent va khoi phuc cau hinh DNS he thong
echo ------------------------------------------------------------------------
set /p "CONFIRM_UN=Ban chac chan muon dung va go OGKAgentService? (Y/N): "
if /i not "%CONFIRM_UN%"=="Y" goto MENU
if exist "%INSTALLED_EXE%" (
    "%INSTALLED_EXE%" stop
    "%INSTALLED_EXE%" remove
) else (
    sc.exe stop OGKAgentService >nul 2>&1
    sc.exe delete OGKAgentService >nul 2>&1
)
echo.
echo [OK] Da dung va go dich vu OGKAgentService.
echo De xoa hoan toan tep chuong trinh va bo dem (sau khi khoi dong lai), xoa thu muc:
echo   - C:\Program Files\OGK-Agent
echo   - C:\ProgramData\OGK-Agent
echo.
pause
goto MENU
