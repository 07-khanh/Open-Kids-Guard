@echo off
setlocal EnableExtensions

rem ==========================================================================
rem OpenGuard Kids (OGK-Agent) - Fallback Double-Click Windows Setup Launcher
rem Pure ASCII for maximum compatibility across Windows 10/11 code pages.
rem All special cmd.exe characters (& and parentheses inside IF blocks) are
rem properly escaped. Preserves UAC elevation; embeds zero credentials/keys.
rem ==========================================================================

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO_ROOT=%%~fI"
set "INSTALL_PS1=%SCRIPT_DIR%install-windows.ps1"
set "INSTALL_ROOT=C:\Program Files\OGK-Agent"
set "INSTALLED_EXE=%INSTALL_ROOT%\OGK-Agent.exe"
call :RESOLVE_ACTIVE_EXE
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
echo   OpenGuard Kids ^(OGK-Agent^) - Cai Dat ^& Quan Ly May Con ^(Windows^)
echo ========================================================================
echo.
echo   Thu muc du an: %REPO_ROOT%
echo   Cong cu cai dat: %INSTALL_PS1%
echo.
if exist "%LOCAL_BUNDLE_EXE%" (
    echo   [OK] Da tim thay goi phan mem: %LOCAL_BUNDLE_EXE%
) else (
    echo   [CHU Y] Chua thay OGK-Agent.exe trong goi cai dat.
    echo           Neu cai tu ma nguon, hay build truoc bang: packaging\build-windows.ps1
)
echo.
echo   Chon thao tac:
echo     [1] Cai dat moi + Huong dan ghep doi ^(First-time Install ^& Setup Wizard^)
echo     [2] Cap nhat ban moi an toan ^(Safe Update - giu nguyen cau hinh/du lieu^)
echo     [3] Kiem tra suc khoe dich vu OGKAgentService ^& Nhat ky chan doan
echo     [4] Mo cong cu Bao tri, Sua chua ^& Tien ich trinh duyet ^(Maintenance GUI^)
echo     [5] Go cai dat sach ^& Khoi phuc DNS he thong ^(Clean Uninstall^)
echo     [6] Thoat
echo.
set "CHOICE="
set /p "CHOICE=Nhap lua chon (1-6): "

if "%CHOICE%"=="1" goto DO_INSTALL
if "%CHOICE%"=="2" goto DO_UPDATE
if "%CHOICE%"=="3" goto DO_STATUS
if "%CHOICE%"=="4" goto DO_MAINTENANCE
if "%CHOICE%"=="5" goto DO_UNINSTALL
if "%CHOICE%"=="6" exit /b 0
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
set "INST_RC=%errorlevel%"
if not "%INST_RC%"=="0" (
    echo.
    echo [LOI] Qua trinh cai dat khong thanh cong - ma loi %INST_RC%.
    pause
    goto MENU
)
echo.
echo ------------------------------------------------------------------------
echo  BUOC 2: Huong dan ghep doi may con ^(Certificate Pinning ^& Pairing Code^)
echo ------------------------------------------------------------------------
echo  Chuan bi san tu may chu phu huynh:
echo    - Dia chi may chu HTTPS ^(vi du: https://192.168.1.10:8008/api/v1^)
echo    - Tep public-trust.zip va doi chieu Ma doi chieu nhanh + SHA-256 day du
echo    - Ma ghep doi 8 ky tu tao tren Bang dieu khien phu huynh ^(hieu luc 10 phut^)
echo.
set "RUN_SETUP=Y"
set /p "RUN_SETUP=Ban co muon mo trinh huong dan ghep doi 4 buoc ngay bay gio? (Y/N) [Y]: "
if /i "%RUN_SETUP%"=="Y" (
    call :RESOLVE_ACTIVE_EXE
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
echo  Cap nhat OGK-Agent an toan ^(giu nguyen C:\ProgramData\OGK-Agent^)
echo ------------------------------------------------------------------------
powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALL_PS1%" -Mode Update -Source "%BUNDLE_DIR%" -UseVersionedRelease
set "UPD_RC=%errorlevel%"
if not "%UPD_RC%"=="0" (
    echo [LOI] Cap nhat that bai - ma loi %UPD_RC%.
) else (
    echo [OK] Cap nhat thanh cong va dich vu OGKAgentService da khoi dong lai.
)
echo.
pause
goto MENU

:DO_STATUS
echo.
echo ------------------------------------------------------------------------
echo  Kiem tra suc khoe dich vu OGKAgentService ^& Tien trinh dang chay
echo ------------------------------------------------------------------------
call :RESOLVE_ACTIVE_EXE
if exist "%INSTALLED_EXE%" (
    "%INSTALLED_EXE%" health-check
) else (
    powershell -NoProfile -Command "Get-Service OGKAgentService -ErrorAction SilentlyContinue | Format-Table Status, Name, DisplayName -AutoSize"
)
echo.
pause
goto MENU

:DO_MAINTENANCE
call :RESOLVE_ACTIVE_EXE
if exist "%INSTALLED_EXE%" (
    "%INSTALLED_EXE%" maintenance
) else (
    echo [LOI] Chua cai dat %INSTALLED_EXE%
    pause
)
goto MENU

:DO_UNINSTALL
echo.
echo ------------------------------------------------------------------------
echo  Go cai dat sach OGK-Agent va khoi phuc cau hinh DNS he thong
echo ------------------------------------------------------------------------
set "CONFIRM_UN="
set /p "CONFIRM_UN=Ban chac chan muon dung, go OGKAgentService va khoi phuc DNS? (Y/N): "
if /i not "%CONFIRM_UN%"=="Y" goto MENU
call :RESOLVE_ACTIVE_EXE
set "UN_RC=0"
if exist "%INSTALL_PS1%" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%INSTALL_PS1%" -Mode Uninstall
    set "UN_RC=%errorlevel%"
) else if exist "%INSTALLED_EXE%" (
    "%INSTALLED_EXE%" maintenance --headless-uninstall
    set "UN_RC=%errorlevel%"
) else (
    sc.exe stop OGKAgentService >nul 2>&1
    sc.exe delete OGKAgentService >nul 2>&1
    set "UN_RC=%errorlevel%"
)
echo.
if "%UN_RC%"=="2" (
    echo [CANH BAO] Khoi phuc DNS/DoH chua hoan tat ^(ma loi 2^). Du lieu khoi phuc da duoc giu lai an toan.
) else if not "%UN_RC%"=="0" (
    echo [LOI] Go cai dat chua hoan tat ^(ma loi %UN_RC%^). Vui long kiem tra dich vu va cau hinh DNS Windows.
) else (
    echo [OK] Da hoan tat dung/go dich vu va khoi phuc DNS he thong.
)
echo.
pause
goto MENU

:RESOLVE_ACTIVE_EXE
set "INSTALLED_EXE=%INSTALL_ROOT%\OGK-Agent.exe"
if exist "%INSTALL_ROOT%\active-release.txt" (
    for /f "usebackq delims=" %%R in ("%INSTALL_ROOT%\active-release.txt") do (
        if exist "%%~R" set "INSTALLED_EXE=%%~R"
        goto :EOF
    )
)
goto :EOF
