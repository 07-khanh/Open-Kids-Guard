@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title MMT Parental Control - Khoi Dong May Cha Me

:: 0. Cố định thư mục làm việc về đúng thư mục chứa file .bat
cd /d "%~dp0"
cls

echo ========================================================
echo       MMT PARENTAL CONTROL - TRẠM ĐIỀU KHIỂN CHA MẸ
echo ========================================================
echo.

:: 1. Kiểm tra Python (Tránh bẫy Microsoft Store Alias trên Windows 10/11)
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [LỖI] Không tìm thấy Python hợp lệ trên máy tính của bạn!
    echo Vui lòng tải và cài đặt Python 3.13 ^(64-bit^) từ https://www.python.org/
    echo Lưu ý: Nhớ tích chọn "Add python.exe to PATH" khi cài đặt.
    echo.
    pause
    exit /b 1
)

:: 2. Tạo môi trường ảo nếu chưa có (hoặc bị hỏng)
if not exist ".venv\Scripts\python.exe" (
    echo [*] Đang tạo môi trường ảo Python ^(.venv^)...
    python -m venv .venv
    if !errorlevel! neq 0 (
        echo [LỖI] Không thể tạo môi trường ảo! Vui lòng kiểm tra lại bộ cài đặt Python.
        pause
        exit /b 1
    )
)

:: 3. Kích hoạt môi trường ảo
call ".venv\Scripts\activate.bat"

:: 4. Kiểm tra và cài đặt thư viện nếu thiếu
python -c "import fastapi, uvicorn, sqlalchemy, pydantic, websockets, tzdata, passlib, cryptography" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Đang cài đặt thư viện Backend từ requirements\backend.txt...
    python -m pip install -r requirements\backend.txt
    if !errorlevel! neq 0 (
        echo [LỖI] Cài đặt thư viện thất bại! Vui lòng kiểm tra kết nối mạng.
        pause
        exit /b 1
    )
    echo [OK] Đã cài đặt xong thư viện.
    echo.
)

:: 4b. Chế độ khởi động hướng dẫn (tự động thiết lập khóa/DB/TLS ngoài repo nếu chưa đặt biến môi trường)
if not defined MMT_TLS_CERT (
    echo [*] Chưa đặt MMT_TLS_CERT/MMT_TLS_KEY thủ công — khởi chạy trình thiết lập và chạy HTTPS hướng dẫn...
    set "PYTHONPATH=%~dp0"
    ".venv\Scripts\python.exe" -m backend.scripts.setup_server --port 8008 --launch
    exit /b !errorlevel!
)
if not defined MMT_TLS_KEY (
    echo [LỖI] Đã đặt MMT_TLS_CERT nhưng thiếu MMT_TLS_KEY ^(bắt buộc cặp chứng chỉ/khóa HTTPS/TLS 1.2+^).
    pause
    exit /b 1
)

:: 5. Giải phóng cổng 8008 nếu có tiến trình cũ bị treo từ lần chạy trước
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8008" ^| findstr "LISTENING"') do (
    if not "%%a"=="0" (
        echo [*] Đang giải phóng cổng 8008 từ phiên chạy trước ^(PID: %%a^)...
        taskkill /F /PID %%a >nul 2>&1
    )
)

:: 6. Tự động lấy địa chỉ IP LAN của máy Cha Mẹ
set "LAN_IP=127.0.0.1"
for /f "usebackq delims=" %%i in (`python -c "import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('8.8.8.8', 80)); print(s.getsockname()[0]); s.close()" 2^>nul`) do (
    set "LAN_IP=%%i"
)

:: 7. Khởi động Máy chủ Backend
echo [*] Đang khởi động Máy chủ Backend ^(Cổng 8008^)...
set "PYTHONPATH=%~dp0"
start "MMT Backend Server" ".venv\Scripts\python.exe" -m backend.serve

:: 8. Chờ Server thực sự sẵn sàng nhận kết nối (tối đa 10 giây)
echo [*] Đang chờ máy chủ phản hồi...
set "SERVER_UP=0"
for /l %%x in (1, 1, 10) do (
    timeout /t 1 /nobreak >nul
    netstat -an | findstr ":8008" | findstr "LISTENING" >nul 2>&1
    if !errorlevel! equ 0 (
        set "SERVER_UP=1"
        goto server_ready
    )
)

if "!SERVER_UP!"=="0" (
    echo [LỖI] Máy chủ Backend không thể khởi động trên cổng 8008!
    echo Vui lòng kiểm tra lại tiến trình hoặc chạy lệnh sau để kiểm tra lỗi:
    echo   .venv\Scripts\python.exe -m backend.serve --port 8008
    echo.
    pause
    exit /b 1
)

:server_ready
echo [*] Đang mở Trạm Phụ Huynh trên trình duyệt...
start "" "https://localhost:8008/parent/"

echo.
echo ========================================================
echo  [OK] HỆ THỐNG HTTPS ĐÃ SẴN SÀNG!
echo.
echo  - Địa chỉ trên máy này : https://localhost:8008/parent/
echo  - Địa chỉ trong mạng LAN: https://!LAN_IP!:8008/parent/
echo  - Địa chỉ cho máy con  : https://!LAN_IP!:8008/child/
echo.
echo  ^(Nhấn phím bất kỳ tại cửa sổ này để DỪNG toàn bộ hệ thống^)
echo ========================================================
echo.
pause >nul

:: 9. Tự động tắt Backend Server khi người dùng nhấn phím thoát
echo [*] Đang dừng Máy chủ Backend ^(Cổng 8008^)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8008" ^| findstr "LISTENING"') do (
    if not "%%a"=="0" (
        taskkill /F /PID %%a >nul 2>&1
    )
)
echo [OK] Hệ thống đã dừng hoàn toàn.
timeout /t 1 /nobreak >nul
endlocal