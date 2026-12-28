"""Privacy-minimal application discovery and SHA-256 identity inventory (UX-07 / UX-08).

Discovers applications available on the child device from:
1. Observed user-session running executables (from AppEnforcer.scan()).
2. Standard Windows Uninstall registry entries & Start Menu shortcuts (no broad
   filesystem crawling, no user documents, no command-line arguments, no window titles).

Never exports filesystem paths, user profile names, or executables themselves —
only validated ProcessName basenames, sanitized friendly display names, and
verified SHA-256 digests computed via ExecutableHashes.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import threading
import time

from agent.app_enforcer import ExecutableHashes, IdentityFault, canonical_process_subject
from shared.contracts.base import process_name as _validate_process_name

MAX_INVENTORY_ITEMS = 200
MAX_NEW_HASHES_PER_SCAN = 30
MAX_OBSERVED_NAMES = 16
DEFAULT_SCAN_INTERVAL_SECONDS = 900.0  # 15 minutes


def _merge_observed_names(primary: str, existing: Iterable[str], additions: Iterable[str] = ()) -> list[str]:
    """Merge observed executable names case-insensitively and cap to backend contract (<=16)."""
    by_lower: dict[str, str] = {}
    for candidate in (*existing, *additions):
        if not candidate:
            continue
        low = candidate.lower()
        if low not in by_lower:
            by_lower[low] = candidate
    primary_low = primary.lower()
    by_lower.setdefault(primary_low, primary)
    primary_val = by_lower[primary_low]
    others = sorted(
        (v for k, v in by_lower.items() if k != primary_low),
        key=lambda s: (s.lower(), s),
    )
    limited = [primary_val, *others[: max(0, MAX_OBSERVED_NAMES - 1)]]
    return sorted(limited, key=lambda s: (s.lower(), s))

# Protected Windows OS / OGK system executables excluded from parent-facing discovery
# so non-technical parents cannot accidentally create rules against essential OS binaries.
PROTECTED_SYSTEM_EXECUTABLES = frozenset({
    'ogk-agent.exe',
    'ogk-server.exe',
    'mmt-agent.exe',
    'explorer.exe',
    'svchost.exe',
    'csrss.exe',
    'wininit.exe',
    'winlogon.exe',
    'lsass.exe',
    'services.exe',
    'smss.exe',
    'dwm.exe',
    'conhost.exe',
    'sihost.exe',
    'taskhostw.exe',
    'runtimebroker.exe',
    'searchhost.exe',
    'shellexperiencehost.exe',
    'startmenuexperiencehost.exe',
    'ctfmon.exe',
    'fontdrvhost.exe',
    'spoolsv.exe',
    'audiodg.exe',
    'dllhost.exe',
    'msiexec.exe',
    'rundll32.exe',
    'regsvr32.exe',
    'cmd.exe',
    'powershell.exe',
    'pwsh.exe',
    'taskmgr.exe',
    'unins000.exe',
    'unins001.exe',
    'uninstall.exe',
    'uninst.exe',
    'setup.exe',
    'installer.exe',
    'update.exe',
    'updater.exe',
    'crashpad_handler.exe',
    'werfault.exe',
    'smartscreen.exe',
    'msmpeng.exe',
    'securityhealthsystray.exe',
    'securityhealthservice.exe',
    'widgetservice.exe',
    'widgets.exe',
    'backgroundtaskhost.exe',
    'applicationframehost.exe',
    'systemsettings.exe',
    'lockapp.exe',
    'logonui.exe',
    # Windows Defender, servicing, IME, and browser updater/runtime helpers
    'mpdefendercorservice.exe',
    'mpdefendercoreService.exe'.lower(),
    'nissrv.exe',
    'defendersessionhelper.exe',
    'trustedinstaller.exe',
    'tiworker.exe',
    'textinputhost.exe',
    'msedgewebview2.exe',
    'microsoftedgeupdate.exe',
    'microsoftstartfeedprovider.exe',
    'widgetboard.exe',
    'crossdeviceresume.exe',
    # Legacy Windows inbox stubs, touch keyboard/IME, address book & Store extension helpers
    'iediagcmd.exe',
    'iexplore.exe',
    'ie4uinit.exe',
    'ieinstal.exe',
    'tabtip.exe',
    'tabtip32.exe',
    'wab.exe',
    'wabmig.exe',
    'storedesktopextension.exe',
    'mip.exe',
    'migwiz.exe',
    'mshta.exe',
    # VM guest utilities & virtualization background daemons
    'qemu-ga.exe',
    'vdagent.exe',
    'vdservice.exe',
    'spice-webdavd.exe',
    'blnsvr.exe',
    'vmtoolsd.exe',
    'vmwaretray.exe',
    'vmwareuser.exe',
    'vboxservice.exe',
    'vboxtray.exe',
    'prl_tools.exe',
    'prl_cc.exe',
})

KNOWN_FRIENDLY_NAMES = {
    'chrome.exe': 'Google Chrome',
    'msedge.exe': 'Microsoft Edge',
    'firefox.exe': 'Mozilla Firefox',
    'brave.exe': 'Brave Browser',
    'coccoc.exe': 'Cốc Cốc',
    'winword.exe': 'Microsoft Word',
    'excel.exe': 'Microsoft Excel',
    'powerpnt.exe': 'Microsoft PowerPoint',
    'onenote.exe': 'Microsoft OneNote',
    'notepad.exe': 'Notepad',
    'mspaint.exe': 'Paint',
    'calc.exe': 'Máy tính',
    'calculatorapp.exe': 'Máy tính',
    'scratch.exe': 'Scratch',
    'robloxplayerbeta.exe': 'Roblox',
    'robloxstudio.exe': 'Roblox Studio',
    'minecraft.exe': 'Minecraft',
    'minecraftlauncher.exe': 'Minecraft',
    'discord.exe': 'Discord',
    'zalo.exe': 'Zalo',
    'zoom.exe': 'Zoom',
    'teams.exe': 'Microsoft Teams',
    'ms-teams.exe': 'Microsoft Teams',
    'code.exe': 'Visual Studio Code',
    'steam.exe': 'Steam',
    'vlc.exe': 'VLC Media Player',
    'spotify.exe': 'Spotify',
    'telegram.exe': 'Telegram',
    'putty.exe': 'PuTTY',
}

_PATH_LIKE_RE = re.compile(r'[\\/]')


def is_protected_system_executable(process_name: str, exe_path: str | None = None) -> bool:
    name = (process_name or '').strip().lower()
    if not name or name in PROTECTED_SYSTEM_EXECUTABLES:
        return True
    if name.startswith('unins') and name.endswith('.exe'):
        return True
    if name.endswith('desktopextension.exe') or name.endswith('backgroundtaskhost.exe'):
        return True
    if exe_path:
        norm = str(exe_path).replace('/', '\\').lower()
        # Exclude core Windows OS, servicing, SystemApps, Defender, legacy IE/Mail/Ink stubs,
        # VM guest tool folders, and installer Package Cache binaries except user-facing utilities.
        protected_dirs = (
            '\\windows\\system32\\',
            '\\windows\\syswow64\\',
            '\\windows\\winsxs\\',
            '\\windows\\servicing\\',
            '\\windows\\systemapps\\',
            '\\programdata\\microsoft\\windows defender\\',
            '\\programdata\\package cache\\',
            '\\internet explorer\\',
            '\\common files\\microsoft shared\\ink\\',
            '\\windows mail\\',
            '\\qemu-ga\\',
            '\\spice guest tools\\',
            '\\virtio-win\\',
            '\\vmware\\vmware tools\\',
            '\\virtualbox guest additions\\',
        )
        if any(seg in norm for seg in protected_dirs):
            if name not in {'notepad.exe', 'mspaint.exe', 'calc.exe', 'write.exe', 'wordpad.exe'}:
                return True
    return False


def sanitize_display_name(raw_name: str | None, process_name: str) -> str:
    """Return a clean, path-free human-readable display name (<=100 chars)."""
    lower = (process_name or '').strip().lower()
    if raw_name and isinstance(raw_name, str):
        cleaned = ' '.join(raw_name.replace('\ufffd', '').strip().split())
        # Never leak raw filesystem paths, backslashes, slashes, or generic OS banners.
        if cleaned and not _PATH_LIKE_RE.search(cleaned):
            cleaned = re.sub(r'[\x00-\x1f\x7f]+', '', cleaned).strip()
            generic_os = re.sub(r'[®™]+', '', cleaned).strip().lower() == 'microsoft windows operating system'
            if cleaned and not generic_os and cleaned.lower() != lower:
                return cleaned[:100]
    if lower in KNOWN_FRIENDLY_NAMES:
        return KNOWN_FRIENDLY_NAMES[lower]
    stem = (process_name or 'app').strip()
    if stem.lower().endswith('.exe'):
        stem = stem[:-4]
    words = re.sub(r'[_-]+', ' ', stem).strip()
    if not words:
        return process_name[:100]
    return (words[0].upper() + words[1:])[:100]


def _extract_exe_from_command(raw_cmd: str | None) -> Path | None:
    if not raw_cmd or not isinstance(raw_cmd, str):
        return None
    text = raw_cmd.strip()
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        if end > 1:
            candidate = text[1:end]
        else:
            candidate = text.strip('"')
    else:
        # Handle DisplayIcon format "C:\Path\app.exe,0" or command with args.
        candidate = text.split(',', 1)[0].strip()
        match = re.search(r'^(.*?\.exe)\b', candidate, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1)
    candidate = os.path.expandvars(candidate.strip().strip('"'))
    if not candidate.lower().endswith('.exe'):
        return None
    try:
        path = Path(candidate)
        return path if path.is_file() else None
    except OSError:
        return None


def _windows_pe_display_name(exe_path: Path) -> str | None:
    """Best-effort PE FileDescription / ProductName via win32api on Windows (never raises)."""
    if os.name != 'nt':
        return None
    try:
        import win32api  # type: ignore[import-not-found]
        langs = win32api.GetFileVersionInfo(str(exe_path), r'\VarFileInfo\Translation')
        if not langs:
            return None
        lang, codepage = langs[0]
        prefix = f'\\StringFileInfo\\{lang:04X}{codepage:04X}\\'
        for field in ('ProductName', 'FileDescription'):
            val = win32api.GetFileVersionInfo(str(exe_path), prefix + field)
            if isinstance(val, str) and val.strip():
                return val.strip()
    except Exception:
        return None
    return None


def discover_windows_installed_candidates() -> list[tuple[str, str, Path]]:
    """Return bounded (process_name, display_name, exe_path) candidates on Windows.

    Reads standard Uninstall registry keys only (zero recursive drive scanning).
    Returns [] on non-Windows platforms.
    """
    if os.name != 'nt':
        return []
    import winreg  # type: ignore[import-not-found]

    results: list[tuple[str, str, Path]] = []
    seen_paths: set[str] = set()
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
    )
    for hive, subkey in roots:
        try:
            key = winreg.OpenKey(hive, subkey)
        except OSError:
            continue
        try:
            idx = 0
            while idx < 512 and len(results) < MAX_INVENTORY_ITEMS:
                try:
                    name = winreg.EnumKey(key, idx)
                except OSError:
                    break
                idx += 1
                try:
                    app_key = winreg.OpenKey(key, name)
                except OSError:
                    continue
                try:
                    try:
                        display_name, _ = winreg.QueryValueEx(app_key, 'DisplayName')
                    except OSError:
                        continue
                    if not isinstance(display_name, str) or not display_name.strip():
                        continue
                    try:
                        sys_comp, _ = winreg.QueryValueEx(app_key, 'SystemComponent')
                        if sys_comp == 1:
                            continue
                    except OSError:
                        pass
                    exe_path = None
                    for value_name in ('DisplayIcon', 'InstallLocation'):
                        try:
                            raw_val, _ = winreg.QueryValueEx(app_key, value_name)
                        except OSError:
                            continue
                        if value_name == 'DisplayIcon':
                            exe_path = _extract_exe_from_command(raw_val)
                        elif isinstance(raw_val, str) and raw_val.strip():
                            loc = Path(os.path.expandvars(raw_val.strip().strip('"')))
                            if loc.is_dir():
                                # Bounded shallow check inside declared InstallLocation only.
                                try:
                                    exes = [
                                        p for p in loc.iterdir()
                                        if p.is_file() and p.suffix.lower() == '.exe'
                                        and not is_protected_system_executable(p.name, str(p))
                                    ]
                                    if len(exes) == 1:
                                        exe_path = exes[0]
                                except OSError:
                                    pass
                        if exe_path is not None:
                            break
                    if exe_path is None:
                        continue
                    proc_name = exe_path.name
                    if is_protected_system_executable(proc_name, str(exe_path)):
                        continue
                    norm_path = os.path.normcase(str(exe_path.resolve()))
                    if norm_path in seen_paths:
                        continue
                    seen_paths.add(norm_path)
                    results.append((proc_name, display_name.strip(), exe_path))
                finally:
                    winreg.CloseKey(app_key)
        finally:
            winreg.CloseKey(key)

    # Also inspect standard Windows App Paths registrations (e.g., chrome.exe, winword.exe, putty.exe).
    try:
        app_paths_key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths',
        )
    except OSError:
        app_paths_key = None
    if app_paths_key is not None:
        try:
            idx = 0
            while idx < 256 and len(results) < MAX_INVENTORY_ITEMS:
                try:
                    sub_name = winreg.EnumKey(app_paths_key, idx)
                except OSError:
                    break
                idx += 1
                try:
                    entry_key = winreg.OpenKey(app_paths_key, sub_name)
                except OSError:
                    continue
                try:
                    raw_default, _ = winreg.QueryValueEx(entry_key, '')
                except OSError:
                    raw_default = None
                finally:
                    winreg.CloseKey(entry_key)
                exe_path = _extract_exe_from_command(raw_default)
                if exe_path is None:
                    continue
                proc_name = exe_path.name
                if is_protected_system_executable(proc_name, str(exe_path)):
                    continue
                norm_path = os.path.normcase(str(exe_path.resolve()))
                if norm_path in seen_paths:
                    continue
                seen_paths.add(norm_path)
                pe_name = _windows_pe_display_name(exe_path)
                results.append((proc_name, sanitize_display_name(pe_name, proc_name), exe_path))
        finally:
            winreg.CloseKey(app_paths_key)
    return results


class AppInventoryCollector:
    """Maintains a bounded, SHA-256-keyed catalog of applications on this device.

    Coordinates with AppEnforcer's ExecutableHashes cache so hashing is bounded
    and never stores or emits local filesystem paths.
    """

    def __init__(
        self,
        *,
        hashes: ExecutableHashes | None = None,
        installed_provider=discover_windows_installed_candidates,
        pe_name_provider=_windows_pe_display_name,
        now_utc=lambda: datetime.now(timezone.utc),
        monotonic=time.monotonic,
        scan_interval_seconds: float = DEFAULT_SCAN_INTERVAL_SECONDS,
    ):
        self.hashes = hashes or ExecutableHashes()
        self.installed_provider = installed_provider
        self.pe_name_provider = pe_name_provider
        self.now_utc = now_utc
        self.monotonic = monotonic
        self.scan_interval_seconds = max(1.0, float(scan_interval_seconds))
        self._lock = threading.RLock()
        self._installed: dict[str, dict] = {}  # sha256 -> entry
        self._running: dict[str, dict] = {}    # sha256 -> entry
        self._last_installed_scan: float | None = None
        self._dirty = True
        self._version = 0
        self._last_uploaded_digest: str | None = None
        self._peeked_versions: dict[str, int] = {}

    def observe_running(self, observations: list[tuple[str, str, str | None]]) -> bool:
        """Record (process_name, sha256, optional_exe_path) observed by AppEnforcer.scan().

        Returns True when the normalized inventory changed.
        Never holds self._lock while probing executable PE metadata on disk.
        """
        validated: list[tuple[str, str, str | None]] = []
        for raw_name, sha256, exe_path in observations:
            if not raw_name or not isinstance(sha256, str) or len(sha256) != 64:
                continue
            digest = sha256.lower()
            if is_protected_system_executable(raw_name, exe_path):
                continue
            try:
                proc_name = _validate_process_name(raw_name)
            except ValueError:
                candidate_name = canonical_process_subject(raw_name)
                try:
                    proc_name = _validate_process_name(candidate_name)
                except ValueError:
                    continue
            if is_protected_system_executable(proc_name, exe_path):
                continue
            validated.append((proc_name, digest, exe_path))

        if not validated:
            return False

        # Identify new digests under lock, then probe PE display names outside lock.
        with self._lock:
            existing_digests = set(self._running.keys())
        pe_names: dict[str, str | None] = {}
        for proc_name, digest, exe_path in validated:
            if digest in existing_digests or digest in pe_names:
                continue
            pe_name = None
            if exe_path:
                try:
                    pe_name = self.pe_name_provider(Path(exe_path))
                except Exception:
                    pe_name = None
            pe_names[digest] = pe_name

        now_iso = self.now_utc().isoformat()
        changed = False
        with self._lock:
            for proc_name, digest, _ in validated:
                existing = self._running.get(digest)
                if existing is None:
                    display = sanitize_display_name(pe_names.get(digest), proc_name)
                    self._running[digest] = {
                        'process_name': proc_name,
                        'sha256': digest,
                        'display_name': display,
                        'observed_names': [proc_name],
                        'last_seen': now_iso,
                    }
                    changed = True
                else:
                    existing['last_seen'] = now_iso
                    merged_names = _merge_observed_names(
                        existing['process_name'],
                        existing['observed_names'],
                        (proc_name,),
                    )
                    if merged_names != existing['observed_names']:
                        existing['observed_names'] = merged_names
                        changed = True
            if len(self._running) > MAX_INVENTORY_ITEMS:
                # Keep most recently observed items bounded.
                ordered = sorted(self._running.items(), key=lambda kv: kv[1]['last_seen'], reverse=True)
                self._running = dict(ordered[:MAX_INVENTORY_ITEMS])
            if changed:
                self._version += 1
                self._dirty = True
        return changed

    def scan_installed(self, *, force: bool = False) -> bool:
        """Refresh installed-app metadata with bounded hashing per scan.

        Never holds self._lock while walking registry/disk or computing SHA-256.
        """
        now_mono = self.monotonic()
        with self._lock:
            if (
                not force
                and self._last_installed_scan is not None
                and (now_mono - self._last_installed_scan) < self.scan_interval_seconds
            ):
                return False
            self._last_installed_scan = now_mono
            hashes = self.hashes
        now_iso = self.now_utc().isoformat()
        next_installed: dict[str, dict] = {}
        new_hashes = 0
        for raw_name, raw_display, exe_path in self.installed_provider():
            if len(next_installed) >= MAX_INVENTORY_ITEMS:
                break
            if is_protected_system_executable(raw_name, str(exe_path)):
                continue
            try:
                proc_name = _validate_process_name(raw_name)
            except ValueError:
                candidate_name = canonical_process_subject(raw_name)
                try:
                    proc_name = _validate_process_name(candidate_name)
                except ValueError:
                    continue
            if is_protected_system_executable(proc_name, str(exe_path)):
                continue
            # Respect bounded per-scan new hashing budget (cached entries are free).
            already_cached = hashes.is_cached(exe_path) if hasattr(hashes, 'is_cached') else (
                os.path.normcase(str(exe_path.absolute())) in hashes._cache
            )
            if not already_cached:
                if new_hashes >= MAX_NEW_HASHES_PER_SCAN:
                    continue
                new_hashes += 1
            try:
                digest = hashes.digest(exe_path).lower()
            except (IdentityFault, OSError):
                continue
            display = sanitize_display_name(raw_display, proc_name)
            existing = next_installed.get(digest)
            if existing is None:
                next_installed[digest] = {
                    'process_name': proc_name,
                    'sha256': digest,
                    'display_name': display,
                    'observed_names': [proc_name],
                    'last_seen': now_iso,
                }
            else:
                existing['observed_names'] = _merge_observed_names(
                    existing['process_name'],
                    existing['observed_names'],
                    (proc_name,),
                )
        with self._lock:
            if next_installed != self._installed:
                self._installed = next_installed
                self._version += 1
                self._dirty = True
                return True
        return False

    def _snapshot_locked(self) -> list[dict]:
        merged: dict[str, dict] = {}
        for digest, item in self._installed.items():
            merged[digest] = {
                'process_name': item['process_name'],
                'sha256': digest,
                'display_name': item['display_name'],
                'source': 'installed',
                'available': True,
                'observed_names': _merge_observed_names(item['process_name'], item['observed_names']),
                'last_seen': item['last_seen'],
            }
        for digest, item in self._running.items():
            if digest in merged:
                target = merged[digest]
                target['source'] = 'both'
                target['observed_names'] = _merge_observed_names(
                    target['process_name'],
                    target['observed_names'],
                    item['observed_names'],
                )
                if item['last_seen'] > target['last_seen']:
                    target['last_seen'] = item['last_seen']
            else:
                merged[digest] = {
                    'process_name': item['process_name'],
                    'sha256': digest,
                    'display_name': item['display_name'],
                    'source': 'running',
                    'available': True,
                    'observed_names': _merge_observed_names(item['process_name'], item['observed_names']),
                    'last_seen': item['last_seen'],
                }
        items = sorted(
            merged.values(),
            key=lambda x: (x['display_name'].lower(), x['process_name'].lower(), x['sha256']),
        )
        return items[:MAX_INVENTORY_ITEMS]

    @staticmethod
    def _signature_for(items: list[dict]) -> str:
        sig_items = [
            (i['sha256'], i['process_name'], i['display_name'], i['source'], tuple(i['observed_names']))
            for i in items
        ]
        return repr(sig_items)

    def snapshot(self) -> list[dict]:
        """Return a fresh, merged, path-free, SHA-256-deduplicated inventory copy."""
        with self._lock:
            return self._snapshot_locked()

    def peek_if_changed(self, *, force: bool = False) -> tuple[list[dict], str] | None:
        """Return (items, signature) if inventory needs uploading without clearing dirty state yet."""
        with self._lock:
            if force:
                self._dirty = True
            items = self._snapshot_locked()
            sig = self._signature_for(items)
            if not force and not self._dirty and sig == self._last_uploaded_digest:
                return None
            if len(self._peeked_versions) >= 8:
                self._peeked_versions.clear()
            self._peeked_versions[sig] = self._version
            return items, sig

    def mark_uploaded(self, sig: str) -> None:
        """Record successful upload of the given snapshot signature without losing concurrent updates."""
        with self._lock:
            self._last_uploaded_digest = sig
            peeked_ver = self._peeked_versions.pop(sig, None)
            current_sig = self._signature_for(self._snapshot_locked())
            if current_sig == sig and (peeked_ver is None or peeked_ver == self._version):
                self._dirty = False
            else:
                self._dirty = True

    def consume_if_changed(self, *, force: bool = False) -> list[dict] | None:
        pending = self.peek_if_changed(force=force)
        if pending is None:
            return None
        items, sig = pending
        self.mark_uploaded(sig)
        return items
