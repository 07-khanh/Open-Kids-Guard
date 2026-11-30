import platform
import os
import sys
import psutil
from urllib.parse import urlsplit

if __package__ in (None, ""):  # Historical source cleanup launcher.
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.domain_filter import hostname, matches, PERMANENT_SAFE


def _emit(message: str) -> None:
    """Write console status without crashing under narrow encodings like cp1252."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        print(message, file=stream)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        safe = message.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(safe, file=stream)

# Cấu hình IP chuyển hướng cho cả IPv4 và IPv6
REDIRECT_IP_V4 = "127.0.0.1"
REDIRECT_IP_V6 = "::1"
MMT_TAG = "# MMT_BLOCK"

# Danh sách tất cả các tên miền cấm mặc định và phát sinh trong phiên hoạt động
MANAGED_DOMAINS = {
    "youtube.com", "facebook.com", "discord.com", "tiktok.com", "roblox.com"
}

# Xác định đường dẫn file hosts tùy theo hệ điều hành hoặc biến môi trường tùy chỉnh
HOSTS_PATH = os.environ.get("MMT_HOSTS_PATH") or (
    r"C:\Windows\System32\drivers\etc\hosts" if platform.system() == "Windows" else "/etc/hosts"
)

# Preserve the legacy installation school destination. Real school/rescue
# destinations must come from parent-controlled provisioning, never allow rules.
NT6_DOMAINS = PERMANENT_SAFE | frozenset({"schoolportal.edu.vn"})


def extract_domain(target: str) -> str:
    """Normalize URL hostnames; reject invalid names and hosts-file injection."""
    if not isinstance(target, str) or not target or any(c.isspace() for c in target):
        return ""
    try:
        parsed = urlsplit(target if "://" in target else "//" + target)
        if parsed.username is not None or parsed.password is not None:
            return ""
        return hostname(parsed.hostname or "").removeprefix("www.")
    except (ValueError, UnicodeError):
        return ""


def emergency_exempt(target: str, *, school_portals=(), emergency_domains=()) -> bool:
    domain = extract_domain(target)
    safe = NT6_DOMAINS | frozenset(hostname(d) for d in (*school_portals, *emergency_domains))
    return bool(domain) and any(matches(domain, destination) for destination in safe)


def enforce_block_policy(target_name: str, reason: str, author: str, *,
                         school_portals=(), emergency_domains=()):
    """Immutable NT6 exemptions precede all ordinary rules."""
    if emergency_exempt(target_name, school_portals=school_portals, emergency_domains=emergency_domains):
        return True
    _emit(f"[NT4] {target_name}: {reason} — {author}")
    return False

PROTECTED_PROCESSES = {
    "system", "registry", "idle", "smss", "csrss", "wininit", "winlogon", "logonui",
    "services", "lsass", "svchost", "bash", "sh", "uvicorn", "systemd",
    "xorg", "gnome-shell", "agent_main",
}
APP_ALIASES = {
    "roblox": {"robloxplayerbeta", "robloxplayerlauncher"},
    "word": {"winword"},
    "powerpoint": {"powerpnt"},
}


def process_key(name):
    return name.strip().lower().removesuffix(".exe")


def matches_app_rule(process, rule):
    name, target = process_key(process), process_key(rule)
    return bool(name and target) and (name == target or name in APP_ALIASES.get(target, ()))


def app_restriction(process, allowed, blocked, default_blocks, quotas):
    if any(matches_app_rule(process, rule) for rule in blocked):
        return "BLOCKED_APP", "Ứng dụng nằm trong danh sách chặn."
    direct = next((rule for rule in allowed if process_key(process) == process_key(rule)), None)
    if direct:
        quota = quotas.get(direct)
    else:
        quota = next((quota for rule, quota in quotas.items() if matches_app_rule(process, rule)), None)
    if quota and quota[0] >= quota[1]:
        return "APP_LIMIT_REACHED", "Ứng dụng đã hết thời gian sử dụng hôm nay."
    if not any(matches_app_rule(process, rule) for rule in allowed) and any(
        matches_app_rule(process, rule) for rule in default_blocks
    ):
        return "BLOCKED_APP", "Ứng dụng nằm trong danh sách chặn."
    return None


def kill_blocked_process(process_target: str):
    """Close instances of the selected executable by exact name."""
    target = process_key(process_target)
    if not target or target in PROTECTED_PROCESSES or target.startswith("python"):
        return False

    killed = False
    for proc in psutil.process_iter(["pid", "name"]):
        if proc.info["pid"] == os.getpid() or process_key(proc.info["name"] or "") != target:
            continue
        try:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except psutil.TimeoutExpired:
                proc.kill()
            killed = True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return killed


def block_websites(website_list: list, *, school_portals=(), emergency_domains=()):
    """
    Thêm các trang web bị cấm vào file hosts để chặn truy cập (bao gồm IPv4 và IPv6).
    Tự động đánh dấu tag # MMT_BLOCK để dọn dẹp sạch khi tắt app.
    """
    global MANAGED_DOMAINS
    clean_domains = set()
    for website in website_list:
        domain = extract_domain(website)
        if domain and not emergency_exempt(domain, school_portals=school_portals, emergency_domains=emergency_domains):
            clean_domains.add(domain)
            MANAGED_DOMAINS.add(domain)

    if not clean_domains:
        return

    try:
        if not os.path.exists(HOSTS_PATH):
            return
        with open(HOSTS_PATH, "r", encoding="utf-8", errors="surrogateescape", newline="") as file:
            content = file.read()
            
        entries_to_add = []
        for domain in clean_domains:
            if domain not in {host for line in content.splitlines()
                              for host in line.partition("#")[0].lower().split()[1:]}:
                entries_to_add.append(f"{REDIRECT_IP_V4} {domain} {MMT_TAG}")
                entries_to_add.append(f"{REDIRECT_IP_V4} www.{domain} {MMT_TAG}")
                entries_to_add.append(f"{REDIRECT_IP_V6} {domain} {MMT_TAG}")
                entries_to_add.append(f"{REDIRECT_IP_V6} www.{domain} {MMT_TAG}")

        if entries_to_add:
            with open(HOSTS_PATH, "a", encoding="utf-8") as file:
                file.write("\n" + "\n".join(entries_to_add) + "\n")
            _emit(f"🛑 [HOSTS] Đã chặn website mức mạng qua hosts: {', '.join(clean_domains)}")
    except PermissionError:
        _emit(f"⚠️ [HOSTS] Không đủ quyền chỉnh sửa file {HOSTS_PATH}. Cần quyền Root/Sudo để ghi hosts trực tiếp.")
    except Exception as e:
        _emit(f"⚠️ [HOSTS] Không thể cập nhật file hosts: {e}")

def owned_hosts_line(line: str) -> bool:
    """Only an exact trailing ownership tag on a loopback mapping is ours."""
    mapping, separator, comment = line.partition("#")
    parts = mapping.split()
    return (bool(separator) and "# " + comment.strip() == MMT_TAG
            and len(parts) >= 2 and parts[0] in {REDIRECT_IP_V4, REDIRECT_IP_V6})


def unblock_websites(website_list: list):
    """
    Xóa các trang web khỏi file hosts để cho phép truy cập lại (khi cha mẹ duyệt).
    """
    clean_domains = set()
    for w in website_list:
        d = extract_domain(w)
        if d:
            clean_domains.add(d)
            clean_domains.add(f"www.{d}")

    if not clean_domains:
        return

    try:
        if not os.path.exists(HOSTS_PATH):
            return
        with open(HOSTS_PATH, "r", encoding="utf-8", errors="surrogateescape", newline="") as file:
            lines = file.readlines()
            
        modified = False
        new_lines = []
        for line in lines:
            hosts, _, comment = line.partition("#")
            parts = hosts.lower().split()
            if owned_hosts_line(line) and any(d in parts[1:] for d in clean_domains):
                modified = True
                continue
            new_lines.append(line)

        if modified:
            with open(HOSTS_PATH, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
                file.writelines(new_lines)
            _emit(f"✅ [HOSTS] Đã gỡ chặn file hosts cho: {', '.join(clean_domains)}")
    except PermissionError:
        _emit(f"⚠️ [HOSTS] Cần quyền Administrator/Root để chỉnh sửa file {HOSTS_PATH} gỡ chặn: {', '.join(clean_domains)}")
    except Exception as e:
        _emit(f"⚠️ [HOSTS] Không thể gỡ chặn file hosts: {e}")

def unblock_all_websites() -> bool:
    """
    Remove only explicitly owned loopback mappings; preserve all other bytes.
    """
    global MANAGED_DOMAINS
    try:
        if not os.path.exists(HOSTS_PATH):
            return False
        with open(HOSTS_PATH, "r", encoding="utf-8", errors="surrogateescape", newline="") as file:
            lines = file.readlines()

        modified = False
        new_lines = []
        for line in lines:
            if owned_hosts_line(line):
                modified = True
            else:
                new_lines.append(line)

        if modified:
            with open(HOSTS_PATH, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
                file.writelines(new_lines)
            _emit("✅ [HOSTS] Đã xóa sạch toàn bộ danh sách chặn trong file hosts khi tắt app!")
            return True
        else:
            _emit("ℹ️ [HOSTS] File hosts sạch, không có quy tắc chặn nào tồn đọng.")
            return True
    except PermissionError:
        _emit(f"⚠️ [HOSTS] Cần quyền Administrator/Root để xóa quy tắc chặn trong {HOSTS_PATH}!")
        return False
    except Exception as e:
        _emit(f"⚠️ [HOSTS] Lỗi khi dọn dẹp file hosts: {e}")
        return False

def lock_system():
    """
    Khóa màn hình máy tính khi nhận lệnh khẩn cấp hoặc giờ giới nghiêm.
    """
    try:
        if platform.system() == "Windows":
            import ctypes
            ctypes.windll.user32.LockWorkStation()
            _emit("🔒 [BLOCKER] Đã khóa màn hình Windows.")
        elif platform.system() == "Linux":
            os.system("loginctl lock-session 2>/dev/null || xdg-screensaver lock 2>/dev/null")
            _emit("🔒 [BLOCKER] Đã gọi lệnh khóa màn hình Linux.")
    except Exception as e:
        _emit(f"⚠️ [BLOCKER] Không thể khóa hệ thống: {e}")

if __name__ == "__main__":
    if "--unblock-all" in sys.argv or "-u" in sys.argv:
        _emit("🧹 Đang gỡ bỏ toàn bộ quy tắc chặn trong file hosts...")
        unblock_all_websites()
    else:
        _emit("Sử dụng: python blocker.py --unblock-all (để gỡ bỏ toàn bộ danh sách chặn)")
