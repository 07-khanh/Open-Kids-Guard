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

from agent.startup_diagnostics import sanitize_diagnostic_text


BROWSERS = (r"SOFTWARE\Policies\Google\Chrome", r"SOFTWARE\Policies\Microsoft\Edge")
MAX_STDERR_DETAIL = 1200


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


class WindowsDNSDriver:
    def __init__(self, interface_indexes, *, run=subprocess.run):
        if os.name != "nt":
            raise OSError("Windows DNS adapter required")
        if not interface_indexes or any(type(i) is not int or i <= 0 for i in interface_indexes):
            raise ValueError("explicit positive Windows interface indexes required")
        self.indexes, self.run = tuple(interface_indexes), run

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

    def snapshot_script(self):
        indexes = ",".join(str(i) for i in self.indexes)
        return (
            f"$ErrorActionPreference='Stop'; Get-NetAdapter | Where-Object {{$_.ifIndex -in @({indexes})}} | ForEach-Object {{ "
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
            "[pscustomobject]@{index=[int]$adapter.ifIndex; family=$family; "
            "servers=@(($servers -split '[,; ]+') | Where-Object {$_}); "
            "effective_servers=$effective; enabled=$enabled} } } | ConvertTo-Json -Depth 5 -Compress"
        )

    def snapshot(self):
        import winreg
        script = self.snapshot_script()
        data = json.loads(self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]))
        rows = data if isinstance(data, list) else [data]
        if {(r["index"], r["family"]) for r in rows} != {(i, f) for i in self.indexes for f in ("ipv4", "ipv6")}:
            raise RuntimeError("incomplete adapter snapshot")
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

    def restore(self, snapshot):
        failures = []
        for row in snapshot["adapters"]:
            if (not row.get("enabled", True)
                    and not row["servers"] and not row.get("effective_servers")):
                continue
            try:
                self.dns(row, row["servers"])
            except Exception as exc:
                failures.append(exc)
        try:
            self.policies(snapshot["policies"])
        except Exception as exc:
            failures.append(exc)
        if failures:
            raise RuntimeError("DNS/settings restore incomplete; retain recovery journal") from failures[0]
        self.command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Clear-DnsClientCache -ErrorAction Stop"])
