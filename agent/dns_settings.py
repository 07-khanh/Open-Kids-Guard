"""Reversible Windows DNS/Chrome/Edge changes, isolated from DNS packet logic.

Run only in the authorized privileged service. The host supplies a protected,
durable journal exposing read()/write(snapshot)/clear(); write MUST be atomic
and durable before returning. On service recovery/uninstall call restore first.
No firewall, certificate, hosts-file or unrelated browser policy changes.
"""
import inspect
import ipaddress
import json
import os
import subprocess
from pathlib import Path

from agent.startup_diagnostics import sanitize_diagnostic_text


BROWSERS = (r"SOFTWARE\Policies\Google\Chrome", r"SOFTWARE\Policies\Microsoft\Edge")
LOOPBACK_DNS_ADDRS = frozenset({"127.0.0.1", "::1"})
MAX_STDERR_DETAIL = 1200


class JsonFileDnsJournal:
    """Atomic, durable JSON recovery journal for Windows DNS/DoH settings.

    Stores ONLY adapter indexes/GUIDs/names, pre-agent DNS server IPs (empty for DHCP),
    and Chrome/Edge DnsOverHttpsMode policy values — zero credentials, tokens, or keys.
    Readable by elevated Administrators during repair/uninstall even when LocalSystem
    DPAPI state is unavailable after a crash or reboot.
    """

    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self):
        if not self.path.is_file():
            return None
        return json.loads(self.path.read_text(encoding="utf-8"))

    def write(self, snapshot) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = json.dumps(snapshot, indent=2)
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


class MirroredDnsJournal:
    """Mirrors the LocalSystem encrypted SQLite DNS journal to an atomic JSON file
    inside the protected ProgramData directory so Administrator uninstall/repair can
    always restore original DHCP/static DNS & DoH settings if the service crashed."""

    def __init__(self, primary, mirror_path: Path):
        self.primary = primary
        self.mirror = JsonFileDnsJournal(mirror_path)

    def read(self):
        primary_snap = self.primary.read()
        if primary_snap is not None:
            return primary_snap
        try:
            return self.mirror.read()
        except Exception:
            return None

    def write(self, snapshot) -> None:
        self.primary.write(snapshot)
        try:
            self.mirror.write(snapshot)
        except OSError:
            # Primary SQLite journal is durable; mirror failure must not break LocalSystem apply.
            pass

    def clear(self) -> None:
        self.primary.clear()
        try:
            self.mirror.clear()
        except OSError:
            pass


def find_loopback_dns_rows(rows: list[dict]) -> list[dict]:
    """Return adapter family rows whose configured or effective DNS points to loopback."""
    stuck: list[dict] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        servers = [str(s).strip().lower() for s in (row.get("servers") or []) if str(s).strip()]
        effective = [str(s).strip().lower() for s in (row.get("effective_servers") or []) if str(s).strip()]
        if any(addr in LOOPBACK_DNS_ADDRS for addr in (*servers, *effective)):
            stuck.append(row)
    return stuck


class SubprocessCommandError(subprocess.CalledProcessError):
    """CalledProcessError that exposes bounded, redacted stderr in diagnostics."""

    def __str__(self):
        base = super().__str__()
        raw_stderr = self.stderr.decode("utf-8", errors="replace") if isinstance(self.stderr, bytes) else (self.stderr or "")
        detail = " ".join(sanitize_diagnostic_text(raw_stderr).split())
        if len(detail) > MAX_STDERR_DETAIL:
            detail = detail[:MAX_STDERR_DETAIL - 3] + "..."
        if detail:
            return f"{base} stderr: {detail}"
        return base


class SettingsTransaction:
    def __init__(self, driver, journal):
        self.driver, self.journal = driver, journal

    def apply(self, *, ipv6_enabled=False):
        if self.journal.read() is not None:
            raise RuntimeError("restore pending DNS settings before activation")
        snapshot = self.driver.snapshot()
        self.journal.write(snapshot)
        try:
            params = inspect.signature(self.driver.enable).parameters
            if "ipv6_enabled" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
                self.driver.enable(snapshot, ipv6_enabled=ipv6_enabled)
            else:
                self.driver.enable(snapshot)
        except BaseException:
            self.restore()
            raise

    def restore(self):
        snapshot = self.journal.read()
        if snapshot is not None:
            # Keep the journal if any restoration operation fails. Repeating
            # restore is safe, including partial apply/reboot/uninstall cases.
            self.driver.restore(snapshot)
            self.journal.clear()


def _normalize_guid(value) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if not text.startswith("{"):
        text = "{" + text
    if not text.endswith("}"):
        text = text + "}"
    return text


def _normalize_adapter_records(adapters) -> list[dict]:
    normalized: list[dict] = []
    for item in (adapters or ()):
        if not isinstance(item, dict):
            continue
        raw_idx = item.get("index")
        idx = int(raw_idx) if isinstance(raw_idx, int) and raw_idx > 0 else None
        guid = _normalize_guid(item.get("guid"))
        name = str(item.get("name") or "").strip()
        if idx is not None or guid or name:
            normalized.append({"index": idx, "guid": guid, "name": name})
    return normalized


def _parse_json_rows(raw: str) -> list[dict]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid adapter snapshot JSON: {exc}") from None
    if data is None:
        return []
    rows = data if isinstance(data, list) else [data]
    return [r for r in rows if isinstance(r, dict)]


def inspect_windows_adapters(interface_indexes=None, *, run=subprocess.run) -> list[dict]:
    """Return live Windows network adapters with stable InterfaceGuid and Name."""
    if os.name != "nt":
        return []
    script = (
        "$ErrorActionPreference='Stop'; "
        "@(Get-NetAdapter | ForEach-Object { "
        "[pscustomobject]@{index=[int]$_.ifIndex; "
        "guid=([guid]$_.InterfaceGuid).ToString('B'); "
        "name=[string]$_.Name; status=[string]$_.Status; virtual=[bool]$_.Virtual} "
        "}) | ConvertTo-Json -Depth 3 -Compress"
    )
    kwargs = {'check': True, 'capture_output': True, 'text': True, 'timeout': 15}
    no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    if run is subprocess.run and no_window:
        kwargs['creationflags'] = no_window
    try:
        raw = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], **kwargs).stdout
    except subprocess.CalledProcessError as exc:
        raise SubprocessCommandError(
            exc.returncode, exc.cmd, output=exc.output, stderr=exc.stderr
        ) from None
    rows = _parse_json_rows(raw)
    wanted = {int(i) for i in interface_indexes} if interface_indexes else None
    result: list[dict] = []
    for row in rows:
        try:
            idx = int(row.get("index", 0))
        except (TypeError, ValueError):
            continue
        if idx <= 0:
            continue
        if wanted is not None and idx not in wanted:
            continue
        result.append({
            "index": idx,
            "guid": _normalize_guid(row.get("guid")),
            "name": str(row.get("name") or "").strip(),
            "status": str(row.get("status") or "").strip(),
            "virtual": bool(row.get("virtual", False)),
        })
    return result


class WindowsDNSDriver:
    def __init__(self, interface_indexes, *, adapters=None, on_adapters_resolved=None, run=subprocess.run):
        if os.name != "nt":
            raise OSError("Windows DNS adapter required")
        if not interface_indexes or any(type(i) is not int or i <= 0 for i in interface_indexes):
            raise ValueError("explicit positive Windows interface indexes required")
        self.indexes, self.run = tuple(interface_indexes), run
        self.adapters = _normalize_adapter_records(adapters)
        self._on_adapters_resolved = on_adapters_resolved

    def configure_adapter_identity(self, *, adapters=None, on_resolved=None):
        """Attach saved adapter identity ({index, guid, name}) and update callback."""
        if adapters is not None:
            self.adapters = _normalize_adapter_records(adapters)
        if on_resolved is not None:
            self._on_adapters_resolved = on_resolved
        return self

    def command(self, args):
        kwargs = {'check': True, 'capture_output': True, 'text': True, 'timeout': 15}
        no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        if self.run is subprocess.run and no_window:
            kwargs['creationflags'] = no_window
        try:
            return self.run(args, **kwargs).stdout
        except subprocess.CalledProcessError as exc:
            raise SubprocessCommandError(
                exc.returncode, exc.cmd, output=exc.output, stderr=exc.stderr
            ) from None

    def snapshot_script(self, indexes=None):
        target_indexes = self.indexes if indexes is None else tuple(indexes)
        indexes_expr = ",".join(str(i) for i in target_indexes)
        return (
            f"$ErrorActionPreference='Stop'; Get-NetAdapter | Where-Object {{$_.ifIndex -in @({indexes_expr})}} | ForEach-Object {{ "
            "$adapter=$_; "
            "$escapedName=[Management.Automation.WildcardPattern]::Escape($adapter.Name); "
            "$bindings=@(Get-NetAdapterBinding -Name $escapedName -IncludeHidden); "
            "foreach($family in @('ipv4','ipv6')) { "
            "$service=if($family -eq 'ipv4'){'Tcpip'}else{'Tcpip6'}; "
            "$af=if($family -eq 'ipv4'){'IPv4'}else{'IPv6'}; "
            "$comp=if($family -eq 'ipv4'){'ms_tcpip'}else{'ms_tcpip6'}; "
            "$key='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\'+$service+'\\Parameters\\Interfaces\\'+([guid]$adapter.InterfaceGuid).ToString('B'); "
            "$servers=''; "
            "if (Test-Path -LiteralPath $key) { "
            "$item=Get-ItemProperty -LiteralPath $key; "
            "if ($null -ne $item -and $null -ne $item.PSObject.Properties['NameServer']) { $servers=[string]$item.NameServer } "
            "}; "
            "$dns=@(Get-DnsClientServerAddress -InterfaceIndex $adapter.ifIndex -AddressFamily $af -ErrorAction SilentlyContinue); "
            "$effective=@($dns | ForEach-Object {$_.ServerAddresses} | Where-Object {$_}); "
            "$binding=$bindings | Where-Object {$_.ComponentID -eq $comp} | Select-Object -First 1; "
            "$enabled=if($null -eq $binding){$false}else{[bool]$binding.Enabled}; "
            "[pscustomobject]@{index=[int]$adapter.ifIndex; "
            "guid=([guid]$adapter.InterfaceGuid).ToString('B'); "
            "name=[string]$adapter.Name; family=$family; "
            "servers=@(($servers -split '[,; ]+') | Where-Object {$_}); "
            "effective_servers=$effective; enabled=$enabled} } } | ConvertTo-Json -Depth 5 -Compress"
        )

    def _list_live_adapters(self) -> list[dict]:
        return inspect_windows_adapters(run=self.run)

    def _resolve_rebound_indexes(self, present_indexes: set[int]) -> list[int] | None:
        """Resolve stale Windows ifIndex values after reboot via InterfaceGuid, Name,
        or safe non-virtual fallback when legacy config lacks saved adapter identity."""
        live = self._list_live_adapters()
        if not live:
            return None
        by_index = {a["index"]: a for a in live}
        by_guid = {a["guid"]: a for a in live if a.get("guid")}
        name_counts: dict[str, int] = {}
        for item in live:
            nm = str(item.get("name") or "").strip().lower()
            if nm:
                name_counts[nm] = name_counts.get(nm, 0) + 1
        by_unique_name = {
            str(a.get("name") or "").strip().lower(): a
            for a in live
            if str(a.get("name") or "").strip().lower() and name_counts.get(str(a.get("name") or "").strip().lower()) == 1
        }
        saved_by_index = {a["index"]: a for a in self.adapters if a.get("index") is not None}

        resolved: list[int] = []
        used_indexes: set[int] = set()
        unresolved_without_meta = 0

        for idx in self.indexes:
            if idx in present_indexes and idx in by_index:
                resolved.append(idx)
                used_indexes.add(idx)
                continue
            meta = saved_by_index.get(idx)
            if meta is None and len(self.indexes) == 1 and len(self.adapters) == 1:
                meta = self.adapters[0]
            matched = None
            if meta:
                if meta.get("guid"):
                    matched = by_guid.get(_normalize_guid(meta["guid"]))
                if matched is None and meta.get("name"):
                    matched = by_unique_name.get(meta["name"].lower())
            if matched is not None and matched["index"] not in used_indexes:
                resolved.append(matched["index"])
                used_indexes.add(matched["index"])
            elif meta is None and idx not in by_index:
                unresolved_without_meta += 1

        # Legacy upgrade fallback (service.json had only interface_indexes without GUID/Name):
        # ONLY rebind when the remaining candidate set is strictly unambiguous (exact count match).
        # Never guess among multiple physical adapters (e.g. Ethernet + Wi-Fi) or touch an unrelated NIC.
        if unresolved_without_meta > 0:
            physical = [a for a in live if not a.get("virtual", False) and a["index"] not in used_indexes]
            candidates = physical if physical else [a for a in live if a["index"] not in used_indexes]
            if len(candidates) != unresolved_without_meta:
                raise RuntimeError(
                    f"ambiguous network adapters after Windows interface index change "
                    f"(need {unresolved_without_meta}, found {len(candidates)} candidates without saved GUID/Name); "
                    "refusing to modify an unrelated adapter"
                )
            for cand in sorted(candidates, key=lambda a: a["index"]):
                resolved.append(cand["index"])
                used_indexes.add(cand["index"])

        if len(resolved) != len(self.indexes) or set(resolved) == set(self.indexes):
            return None
        return resolved

    def _record_resolved_identity(self, rows: list[dict]) -> None:
        discovered: dict[int, dict] = {}
        for row in rows:
            idx = row.get("index")
            guid = _normalize_guid(row.get("guid"))
            name = str(row.get("name") or "").strip()
            if isinstance(idx, int) and idx > 0 and (guid or name):
                discovered[idx] = {"index": idx, "guid": guid, "name": name}
        if not discovered:
            return
        self.adapters = [discovered[i] for i in sorted(discovered)]
        if self._on_adapters_resolved is not None:
            self._on_adapters_resolved(list(self.adapters))

    def snapshot(self):
        import winreg
        rows = _parse_json_rows(
            self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", self.snapshot_script()])
        )
        expected = {(i, f) for i in self.indexes for f in ("ipv4", "ipv6")}
        actual = {(r.get("index"), r.get("family")) for r in rows}
        if actual != expected:
            present_complete = {
                i for i in self.indexes
                if (i, "ipv4") in actual and (i, "ipv6") in actual
            }
            # Only attempt adapter re-resolution when at least one configured index
            # is completely absent from the snapshot (not merely missing one family).
            present_any = {r.get("index") for r in rows}
            missing_indexes = [i for i in self.indexes if i not in present_any]
            if missing_indexes:
                rebound = self._resolve_rebound_indexes(present_complete)
                if rebound:
                    rebound_rows = _parse_json_rows(
                        self.command([
                            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            self.snapshot_script(rebound),
                        ])
                    )
                    rebound_expected = {(i, f) for i in rebound for f in ("ipv4", "ipv6")}
                    rebound_actual = {(r.get("index"), r.get("family")) for r in rebound_rows}
                    if rebound_actual == rebound_expected:
                        rows = rebound_rows
                        self.indexes = tuple(rebound)
                        actual = rebound_actual
                        expected = rebound_expected
        if actual != expected:
            raise RuntimeError("incomplete adapter snapshot")
        self._record_resolved_identity(rows)
        policies = []
        for path in BROWSERS:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                    value, kind = winreg.QueryValueEx(key, "DnsOverHttpsMode")
                    policies.append({"present": True, "value": value, "kind": kind})
            except FileNotFoundError:
                policies.append({"present": False})
        return {"adapters": rows, "policies": policies}

    def dns(self, row, servers):
        prefix = ["netsh.exe", "interface", row["family"], "set", "dnsservers", f"name={int(row['index'])}"]
        if not servers:
            self.command(prefix + ["source=dhcp"])
            return
        servers = [str(ipaddress.ip_address(value)) for value in servers]
        self.command(prefix + ["source=static", f"address={servers[0]}", "validate=no"])
        for position, address in enumerate(servers[1:], start=2):
            self.command(["netsh.exe", "interface", row["family"], "add", "dnsservers",
                f"name={int(row['index'])}", f"address={address}", f"index={position}", "validate=no"])

    def policies(self, values):
        import winreg
        for path, value in zip(BROWSERS, values, strict=True):
            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, path, access=winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
                if value["present"]:
                    winreg.SetValueEx(key, "DnsOverHttpsMode", 0, value["kind"], value["value"])
                else:
                    try:
                        winreg.DeleteValue(key, "DnsOverHttpsMode")
                    except FileNotFoundError:
                        pass

    def enable(self, snapshot, *, ipv6_enabled=False):
        import winreg
        by_index = {}
        for row in snapshot["adapters"]:
            by_index.setdefault(int(row["index"]), {})[row["family"]] = row
        for index, families in by_index.items():
            v4 = families.get("ipv4")
            v6 = families.get("ipv6")
            addresses = []
            if v4 and (v4.get("enabled", True) or bool(v4.get("effective_servers", v4["servers"]))):
                addresses.append("127.0.0.1")
            if v6:
                v6_active = bool(v6.get("effective_servers", v6["servers"]))
                v6_bound = bool(v6.get("enabled", True))
                if not ipv6_enabled:
                    if v6_active:
                        raise RuntimeError(
                            f"IPv6 DNS resolvers are active on adapter {index} without a working ::1:53 listener"
                        )
                elif v6_bound or v6_active:
                    addresses.append("::1")
            if addresses:
                ps_list = ",".join(f"'{addr}'" for addr in addresses)
                self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    f"$ErrorActionPreference='Stop'; Set-DnsClientServerAddress -InterfaceIndex {index} -ServerAddresses @({ps_list})"])
        self.policies([{"present": True, "value": "off", "kind": winreg.REG_SZ}] * 2)
        self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Clear-DnsClientCache -ErrorAction Stop"])

    def _resolve_live_index_for_row(self, row: dict, live_cache: list[dict] | None) -> tuple[int | None, list[dict]]:
        if live_cache is None:
            live_cache = self._list_live_adapters()
        guid = _normalize_guid(row.get("guid"))
        name = str(row.get("name") or "").strip().lower()
        if guid:
            for item in live_cache:
                if item.get("guid") == guid:
                    return item["index"], live_cache
        if name:
            matches = [item for item in live_cache if str(item.get("name") or "").strip().lower() == name]
            if len(matches) == 1:
                return matches[0]["index"], live_cache
        return None, live_cache

    def restore(self, snapshot):
        failures = []
        live_cache = None
        for row in snapshot["adapters"]:
            if (not row.get("enabled", True)
                    and not row["servers"] and not row.get("effective_servers")):
                continue
            try:
                self.dns(row, row["servers"])
            except Exception as exc:
                # If a reboot shifted the adapter ifIndex while a journal was pending,
                # retry restoration against the adapter's current live ifIndex via GUID/Name.
                if row.get("guid") or row.get("name"):
                    try:
                        live_idx, live_cache = self._resolve_live_index_for_row(row, live_cache)
                        if live_idx is not None and live_idx != int(row["index"]):
                            self.dns({**row, "index": live_idx}, row["servers"])
                            continue
                    except Exception as retry_exc:
                        failures.append(retry_exc)
                        continue
                failures.append(exc)
        try:
            self.policies(snapshot["policies"])
        except Exception as exc:
            failures.append(exc)
        if failures:
            raise RuntimeError("DNS/settings restore incomplete; retain recovery journal") from failures[0]
        self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Clear-DnsClientCache -ErrorAction Stop"])
