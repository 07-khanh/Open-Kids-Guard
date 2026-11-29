"""Legacy portal endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse



router = APIRouter()


@router.get("/")
def read_root(request: Request):
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        html_content = """
        <!DOCTYPE html>
        <html lang="vi">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>MMT - Hệ Thống Quản Lý Máy Tính Trẻ Em</title>
            <link rel="stylesheet" href="/parent/style.css">
            <link rel="stylesheet" href="/assets/dashboard.css">
        </head>
        <body class="bg-slate-900 text-slate-100 min-h-screen flex items-center justify-center p-4">
            <div class="max-w-md w-full bg-slate-800 border border-slate-700 rounded-3xl p-6 md:p-8 text-center shadow-2xl space-y-6">
                <div class="w-16 h-16 bg-blue-500/20 text-blue-400 rounded-2xl flex items-center justify-center text-3xl mx-auto border border-blue-500/30">
                    🛡️
                </div>
                <div>
                    <h1 class="text-2xl font-bold text-white">MMT Parental Control</h1>
                    <p class="text-xs text-slate-400 mt-1">Cổng điều khiển tương thích Điện thoại, Máy tính bảng & Máy tính</p>
                </div>
                <div class="space-y-3">
                    <a href="/parent/" class="flex items-center justify-between p-4 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 rounded-2xl font-bold text-sm shadow-md transition group">
                        <div class="flex items-center gap-3">
                            <span class="text-xl">🧙‍♂️</span>
                            <div class="text-left">
                                <div>Trạm Điều Khiển Phụ Huynh</div>
                                <div class="text-[11px] text-blue-200 font-normal">Duyệt web, đặt giờ, reset & giám sát</div>
                            </div>
                        </div>
                        <span class="group-hover:translate-x-1 transition">➔</span>
                    </a>
                    <a href="/child/" class="flex items-center justify-between p-4 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 rounded-2xl font-bold text-sm shadow-md transition group">
                        <div class="flex items-center gap-3">
                            <span class="text-xl">🚀</span>
                            <div class="text-left">
                                <div>Góc Học Tập & Giải Trí Của Con</div>
                                <div class="text-[11px] text-emerald-200 font-normal">Xem đếm ngược, web mở & xin thêm giờ</div>
                            </div>
                        </div>
                        <span class="group-hover:translate-x-1 transition">➔</span>
                    </a>
                    <a href="/docs" target="_blank" class="flex items-center justify-between p-3.5 bg-slate-700/60 hover:bg-slate-700 rounded-2xl text-xs font-semibold text-slate-300 transition">
                        <span class="flex items-center gap-2"><span>📚</span> Tài liệu API (Swagger UI)</span>
                        <span>↗</span>
                    </a>
                </div>
                <div class="text-[11px] text-slate-500 pt-2 border-t border-slate-700">
                    Đang hoạt động trên cổng 8000 • Hỗ trợ đa thiết bị qua LAN Wi-Fi
                </div>
            </div>
        </body>
        </html>
        """
        return HTMLResponse(content=html_content)
    return {
        "message": "Parental Control Backend đang hoạt động thành công!",
        "parent_portal": "/parent/",
        "child_portal": "/child/",
        "docs": "/docs"
    }
