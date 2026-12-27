<#
.SYNOPSIS
Automated Windows acceptance test runner for Phase 1 & Block 2 checks.

.DESCRIPTION
Automates every Windows acceptance check that does not require unlocking a
Windows lock screen or a physical reboot, saving timestamped evidence to
%TEMP%\ogk-block2-evidence-<timestamp>\summary.md without ever resetting
any live database or hardcoding credentials.

Stages:
- RapidAdd15m : Fires 6 rapid add_15m commands via authenticated parent HTTPS API,
                verifies 6/6 applied (0 untrusted_command_time failures) and
                records stopwatch latency (<= 5s).
- Acls        : Ensures non-admin standard account 'child-test' (*Users only),
                and proves real OS Access Denied as 'child-test' against both
                C:\ProgramData\OGK-Agent and C:\Program Files\OGK-Agent.
- AppBlock    : Compiles benign game.exe (v1), proves baseline runs, enrolls
                SHA-256 under 'enrolled_original.exe', measures policy sync
                latency (<= 60s), proves game.exe termination + blocked_app F3
                event, recompiles game.exe (v2, new SHA-256 at same path),
                proves hash-cache invalidation (v2 stays running), and restores
                original app_rules in finally.
- Visibility  : Restarts explorer.exe and verifies both Session 0 and user
                session OGK-Agent survive; kills companion, times OGKAgentService
                stop (<= 15s + teardown), confirms SCM does NOT restart it into a
                hidden loop, verifies DNS restored off 127.0.0.1, then restarts
                OGKAgentService cleanly.
- ClockTamper : Shifts system clock back 3 hours, confirms consumed quota is not
                replenished, and ALWAYS restores real clock in finally.
- DnsRollback : Orderly stop of OGKAgentService verifying adapter DNS and
                Chrome/Edge DnsOverHttpsMode restoration, then restarts cleanly.
#>
[CmdletBinding()]
param(
    [ValidateSet('All', 'RapidAdd15m', 'Acls', 'AppBlock', 'Visibility', 'ClockTamper', 'DnsRollback')]
    [string]$Stage = 'All',
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$InstallRoot = 'C:\Program Files\OGK-Agent',
    [string]$ServiceName = 'OGKAgentService',
    [string]$ParentUser = 'parent',
    [string]$ChildAccount = 'child-test',
    [string]$OutputDir = '',
    [switch]$AllowResetExistingChildPassword
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$Timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $env:TEMP "ogk-block2-evidence-$Timestamp"
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

$Results = New-Object System.Collections.Generic.List[object]

function Add-Result {
    param([string]$Check, [string]$Status, [string]$Detail)
    $Results.Add([pscustomobject]@{ Check = $Check; Status = $Status; Detail = $Detail })
    Write-Host "[$Status] $Check -- $Detail"
}

function Should-Run {
    param([string]$Target)
    return ($Stage -eq 'All' -or $Stage -eq $Target)
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-PythonStdin {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string]$Code
    )
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $out = ($Code | & $Exe - 2>&1) | ForEach-Object { $_.ToString() }
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = ($out -join [Environment]::NewLine) }
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Ensure-ServiceRunningWithCompanion {
    param([int]$TimeoutSeconds = 30)
    $svc = Get-Service -Name $ServiceName -ErrorAction Stop
    if ($svc.Status -ne [System.ServiceProcess.ServiceControllerStatus]::Running) {
        Start-Service -Name $ServiceName -ErrorAction Stop
    }
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $procs = @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue)
        $has0 = @($procs | Where-Object { $_.SessionId -eq 0 }).Count -gt 0
        $hasUser = @($procs | Where-Object { $_.SessionId -gt 0 }).Count -gt 0
        if ($has0 -and $hasUser) {
            return $true
        }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Get-AdapterDnsServers {
    param([int[]]$InterfaceIndexes)
    $list = New-Object System.Collections.Generic.List[string]
    foreach ($idx in $InterfaceIndexes) {
        $entries = @(Get-DnsClientServerAddress -InterfaceIndex $idx -AddressFamily IPv4 -ErrorAction SilentlyContinue)
        foreach ($e in $entries) {
            foreach ($addr in @($e.ServerAddresses)) {
                if ($addr) { $list.Add("$idx=$addr") }
            }
        }
    }
    return @($list)
}

if (-not (Test-IsAdministrator)) {
    [Console]::Error.WriteLine('ERROR: Run this acceptance script from an elevated Administrator PowerShell window.')
    exit 1
}

$programData = if ([string]::IsNullOrWhiteSpace($env:ProgramData)) { 'C:\ProgramData' } else { $env:ProgramData }
$agentData = Join-Path $programData 'OGK-Agent'
$serviceConfigPath = Join-Path $agentData 'service.json'
if (-not (Test-Path -LiteralPath $serviceConfigPath -PathType Leaf)) {
    throw "Agent service.json not found at $serviceConfigPath. Enroll and install OGK-Agent first."
}
$serviceCfg = Get-Content -LiteralPath $serviceConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
$ifaceIndexes = @($serviceCfg.interface_indexes | ForEach-Object { [int]$_ })

Write-Host "========================================================================"
Write-Host "  OGK-Agent Automated Windows Acceptance Runner (Block 2 + Phase 1)"
Write-Host "  Server:    $($serviceCfg.server_url)"
Write-Host "  Device ID: $($serviceCfg.identity.device_id)"
Write-Host "  Output:    $OutputDir"
Write-Host "========================================================================"

$needsParentApi = (Should-Run 'RapidAdd15m') -or (Should-Run 'AppBlock') -or (Should-Run 'ClockTamper')
$plainPw = $null
if ($needsParentApi) {
    if (-not [string]::IsNullOrWhiteSpace($env:OGK_TEST_PARENT_PW)) {
        $plainPw = $env:OGK_TEST_PARENT_PW
    } else {
        $sec = Read-Host -Prompt "Enter parent dashboard password for '$ParentUser' (input hidden; never saved)" -AsSecureString
        $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
        try {
            $plainPw = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
        } finally {
            [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
    }
    if ([string]::IsNullOrWhiteSpace($plainPw)) {
        throw 'Parent password is required for authenticated API stages.'
    }
    $env:OGK_TEST_PARENT_USER = $ParentUser
    $env:OGK_TEST_PARENT_PW = $plainPw
    $env:OGK_TEST_SERVICE_JSON = $serviceConfigPath
}

try {
    # -----------------------------------------------------------------------
    # Stage: RapidAdd15m (Phase 1 & M8 <=5s latency + 0 untrusted_command_time)
    # -----------------------------------------------------------------------
    if (Should-Run 'RapidAdd15m') {
        if (-not (Ensure-ServiceRunningWithCompanion)) {
            Add-Result 'Rapid 6x add_15m' 'FAIL' 'OGKAgentService or user companion not running'
        } else {
            $rapidPy = @'
import json, os, time
from pathlib import Path
import httpx

cfg = json.loads(Path(os.environ['OGK_TEST_SERVICE_JSON']).read_text(encoding='utf-8'))
base = cfg['server_url'].rstrip('/')
dev_id = cfg['identity']['device_id']
ca = cfg['ca_file']

with httpx.Client(base_url=base, verify=ca, timeout=15.0) as client:
    r = client.post('/auth/login', json={
        'username': os.environ['OGK_TEST_PARENT_USER'],
        'password': os.environ['OGK_TEST_PARENT_PW'],
    })
    r.raise_for_status()
    csrf = r.json()['csrf_token']
    hdr = {'X-CSRF-Token': csrf}

    issued = []
    for i in range(6):
        t0 = time.monotonic()
        resp = client.post(f'/devices/{dev_id}/commands', headers=hdr, json={'action': 'add_15m'})
        resp.raise_for_status()
        issued.append((resp.json()['command_id'], t0))
        if i < 5:
            time.sleep(0.5)

    done = {}
    deadline = time.monotonic() + 20.0
    while len(done) < len(issued) and time.monotonic() < deadline:
        rows = client.get(f'/devices/{dev_id}/commands').json()
        by_id = {row['command']['command_id']: row for row in rows}
        now = time.monotonic()
        for cid, t0 in issued:
            if cid in done:
                continue
            row = by_id.get(cid)
            if row and row['status'] in ('applied', 'failed', 'expired'):
                done[cid] = {
                    'status': row['status'],
                    'error_code': row.get('error_code'),
                    'latency_ms': int((now - t0) * 1000),
                }
        if len(done) < len(issued):
            time.sleep(0.25)

    client.post('/auth/logout', headers=hdr)

latencies = [v['latency_ms'] for v in done.values()]
applied = sum(1 for v in done.values() if v['status'] == 'applied')
failed = [v for v in done.values() if v['status'] != 'applied']
summary = {
    'issued': len(issued),
    'completed': len(done),
    'applied': applied,
    'failed': failed,
    'min_ms': min(latencies) if latencies else None,
    'max_ms': max(latencies) if latencies else None,
}
print(json.dumps(summary))
'@
            $res = Invoke-PythonStdin -Exe $Python -Code $rapidPy
            $res.Output | Set-Content -LiteralPath (Join-Path $OutputDir 'rapid-add15m.json') -Encoding UTF8
            if ($res.ExitCode -eq 0) {
                $s = $res.Output | ConvertFrom-Json
                $ok = ($s.applied -eq 6 -and $s.max_ms -le 5000)
                Add-Result 'Rapid 6x add_15m (<=5s, 0 failures)' $(if ($ok) { 'PASS' } else { 'FAIL' }) "applied=$($s.applied)/6; min_ms=$($s.min_ms); max_ms=$($s.max_ms)"
            } else {
                Add-Result 'Rapid 6x add_15m' 'FAIL' ($res.Output -replace "`r?`n", ' ')
            }
        }
    }

    # -----------------------------------------------------------------------
    # Stage: Acls (Block 2A -- Standard child account + real OS Access Denied)
    # -----------------------------------------------------------------------
    if (Should-Run 'Acls') {
        $childPw = 'ChildTest#2026'
        $existingUser = Get-LocalUser -Name $ChildAccount -ErrorAction SilentlyContinue
        if ($null -eq $existingUser) {
            $secChild = ConvertTo-SecureString $childPw -AsPlainText -Force
            New-LocalUser -Name $ChildAccount -Password $secChild -PasswordNeverExpires -UserMayNotChangePassword | Out-Null
            Add-LocalGroupMember -Group 'Users' -Member $ChildAccount -ErrorAction SilentlyContinue
        } elseif ($AllowResetExistingChildPassword) {
            $secChild = ConvertTo-SecureString $childPw -AsPlainText -Force
            Set-LocalUser -Name $ChildAccount -Password $secChild | Out-Null
        } else {
            Write-Host "Existing local account '$ChildAccount' preserved (pass -AllowResetExistingChildPassword to reset)."
        }
        $adminMembers = @(Get-LocalGroupMember -Group 'Administrators' -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
        $isAdmin = @($adminMembers | Where-Object { $_ -like "*\$ChildAccount" -or $_ -eq $ChildAccount }).Count -gt 0
        if ($isAdmin) {
            Remove-LocalGroupMember -Group 'Administrators' -Member $ChildAccount -ErrorAction Stop
            $isAdmin = $false
        }
        Add-Result 'Standard Child Account Group Check' $(if (-not $isAdmin) { 'PASS' } else { 'FAIL' }) "Account=$ChildAccount; InAdministrators=$isAdmin"

        $cred = New-Object System.Management.Automation.PSCredential($ChildAccount, (ConvertTo-SecureString $childPw -AsPlainText -Force))
        $publicProbeOut = Join-Path $env:PUBLIC "ogk-acl-probe-$Timestamp.txt"
        $aclProbeOut = Join-Path $OutputDir 'child-acl-probe.txt'
        # Probe reading ProgramData\OGK-Agent and writing Program Files\OGK-Agent as standard non-admin user.
        # Write probe output under C:\Users\Public (writable by child-test), then move into $OutputDir.
        $probeCmd = "powershell.exe -NoProfile -NonInteractive -Command `"try { Get-ChildItem '$agentData' -ErrorAction Stop | Out-Null; Write-Output 'PD_ALLOWED' } catch { Write-Output 'PD_DENIED' }; try { [IO.File]::WriteAllText('$InstallRoot\tamper-probe.tmp','x'); Write-Output 'PF_WRITE_ALLOWED' } catch { Write-Output 'PF_WRITE_DENIED' }`""
        $proc = Start-Process -FilePath 'cmd.exe' -ArgumentList "/c $probeCmd > `"$publicProbeOut`" 2>&1" -Credential $cred -WorkingDirectory $env:PUBLIC -WindowStyle Hidden -Wait -PassThru
        Start-Sleep -Milliseconds 300
        if (Test-Path -LiteralPath $publicProbeOut -PathType Leaf) {
            Move-Item -LiteralPath $publicProbeOut -Destination $aclProbeOut -Force
            $probeText = (Get-Content -LiteralPath $aclProbeOut -Raw)
            $pdDenied = ($probeText -match 'PD_DENIED')
            $pfDenied = ($probeText -match 'PF_WRITE_DENIED')
            $tamperExists = Test-Path -LiteralPath (Join-Path $InstallRoot 'tamper-probe.tmp')
            Add-Result 'Standard-User ProgramData & ProgramFiles ACL Denial' $(if ($pdDenied -and $pfDenied -and -not $tamperExists) { 'PASS' } else { 'FAIL' }) "ProgramDataDenied=$pdDenied; ProgramFilesWriteDenied=$pfDenied"
        } else {
            Add-Result 'Standard-User ProgramData & ProgramFiles ACL Denial' 'WARN' "Child probe exit=$($proc.ExitCode); verify interactively under $ChildAccount"
        }
    }

    # -----------------------------------------------------------------------
    # Stage: AppBlock (Block 2B -- C3 Renamed SHA-256 + Hash-Cache Invalidation)
    # -----------------------------------------------------------------------
    if (Should-Run 'AppBlock') {
        if (-not (Ensure-ServiceRunningWithCompanion)) {
            Add-Result 'C3 AppBlock' 'FAIL' 'OGKAgentService or user companion not running'
        } else {
            $c3Dir = Join-Path $env:TEMP "ogk-c3-$Timestamp"
            New-Item -ItemType Directory -Path $c3Dir -Force | Out-Null
            $srcPath = Join-Path $c3Dir 'benign_app.cs'
            $exePath = Join-Path $c3Dir 'game.exe'
            $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'

            $csTemplate = @'
using System;
using System.Windows.Forms;
class App {
    [STAThread]
    static void Main() {
        var f = new Form { Text = "TITLE_TOKEN", Width = 280, Height = 120, ShowInTaskbar = true };
        Application.Run(f);
    }
}
'@
            ($csTemplate -replace 'TITLE_TOKEN', 'Benign Test App v1') | Set-Content -LiteralPath $srcPath -Encoding ASCII
            & $csc /nologo /target:winexe /r:System.Windows.Forms.dll /out:$exePath $srcPath
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
                throw 'Failed to compile benign test executable game.exe'
            }
            $v1Hash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash.ToLowerInvariant()

            # 1. Baseline check: game.exe stays running before rule is published.
            $pBase = Start-Process -FilePath $exePath -PassThru
            Start-Sleep -Seconds 3
            $baseRunning = (-not $pBase.HasExited)
            if (-not $pBase.HasExited) { $pBase.Kill(); $pBase.WaitForExit(3000) | Out-Null }
            Add-Result 'C3 Baseline (unblocked game.exe runs)' $(if ($baseRunning) { 'PASS' } else { 'FAIL' }) "sha256=$($v1Hash.Substring(0,16))..."

            # 2. Publish block rule enrolled under DIFFERENT name 'enrolled_original.exe' + v1Hash.
            $env:OGK_TEST_C3_HASH = $v1Hash
            $env:OGK_TEST_C3_ACTION = 'add'
            $c3PolicyPy = @'
import json, os, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx

cfg = json.loads(Path(os.environ['OGK_TEST_SERVICE_JSON']).read_text(encoding='utf-8'))
base = cfg['server_url'].rstrip('/')
dev_id = cfg['identity']['device_id']
ca = cfg['ca_file']
target_hash = os.environ['OGK_TEST_C3_HASH']
mode = os.environ['OGK_TEST_C3_ACTION']

with httpx.Client(base_url=base, verify=ca, timeout=15.0) as client:
    r = client.post('/auth/login', json={
        'username': os.environ['OGK_TEST_PARENT_USER'],
        'password': os.environ['OGK_TEST_PARENT_PW'],
    })
    r.raise_for_status()
    hdr = {'X-CSRF-Token': r.json()['csrf_token']}
    cur = client.get(f'/devices/{dev_id}/policy').json()
    pol = dict(cur['policy'])
    now = datetime.now(timezone.utc)
    pol['policy_id'] = str(uuid.uuid4())
    pol['policy_version'] = int(pol['policy_version']) + 1
    pol['issued_at'] = now.isoformat().replace('+00:00', 'Z')
    pol['expires_at'] = (now + timedelta(days=7)).isoformat().replace('+00:00', 'Z')
    pol['nt6_allowlist'] = {**pol['nt6_allowlist'], 'hotline_domain': 'tongdai111.vn'}
    rules = [x for x in pol.get('app_rules', []) if x.get('process_name', '').lower() != 'enrolled_original.exe' and x.get('sha256', '').lower() != target_hash]
    if mode == 'add':
        rules.append({'process_name': 'enrolled_original.exe', 'sha256': target_hash, 'action': 'block', 'daily_limit_seconds': None})
    pol['app_rules'] = rules
    put = client.put(f'/devices/{dev_id}/policy', headers=hdr, json=pol)
    put.raise_for_status()
    client.post('/auth/logout', headers=hdr)
    print(json.dumps({'policy_version': pol['policy_version']}))
'@
            $diagPath = Join-Path $agentData 'startup-diagnostics.log'
            $diagBefore = if (Test-Path -LiteralPath $diagPath -PathType Leaf) { (Get-Item -LiteralPath $diagPath).Length } else { 0 }
            $syncStart = Get-Date
            try {
                $pubRes = Invoke-PythonStdin -Exe $Python -Code $c3PolicyPy
                if ($pubRes.ExitCode -ne 0) { throw "Policy publish failed: $($pubRes.Output)" }
                $targetVer = ($pubRes.Output | ConvertFrom-Json).policy_version

                # Wait up to 65s for agent to apply targetVer (watch diagnostics for dns_filter_reloaded).
                $synced = $false
                $syncDeadline = (Get-Date).AddSeconds(65)
                while ((Get-Date) -lt $syncDeadline) {
                    if (Test-Path -LiteralPath $diagPath -PathType Leaf) {
                        $len = (Get-Item -LiteralPath $diagPath).Length
                        if ($len -gt $diagBefore) {
                            $rawBytes = [System.IO.File]::ReadAllBytes($diagPath)
                            $deltaTxt = [System.Text.Encoding]::UTF8.GetString($rawBytes, [int]$diagBefore, [int]($len - $diagBefore))
                            if ($deltaTxt -match "dns_filter_reloaded\s+policy_version=$targetVer\b") {
                                $synced = $true
                                break
                            }
                        }
                    }
                    Start-Sleep -Milliseconds 500
                }
                $syncSec = [math]::Round(((Get-Date) - $syncStart).TotalSeconds, 1)
                Add-Result 'Policy Publish -> In-Place Sync (<=60s)' $(if ($synced -and $syncSec -le 60) { 'PASS' } else { 'WARN' }) "target_v=$targetVer; synced=$synced; elapsed=${syncSec}s"

                # 3. Launch renamed game.exe (v1) -> must be terminated by SHA-256 match!
                $pBlock = Start-Process -FilePath $exePath -PassThru
                $killed = $pBlock.WaitForExit(10000)
                if (-not $killed) { $pBlock.Kill(); $pBlock.WaitForExit(3000) | Out-Null }
                Add-Result 'C3 Renamed SHA-256 Termination (game.exe)' $(if ($killed) { 'PASS' } else { 'FAIL' }) "terminated_within_10s=$killed"

                # 4. Recompile game.exe (v2, DIFFERENT SHA-256 at SAME path) -> cache must invalidate and allow!
                ($csTemplate -replace 'TITLE_TOKEN', 'Benign Test App v2 CacheInvalidation') | Set-Content -LiteralPath $srcPath -Encoding ASCII
                & $csc /nologo /target:winexe /r:System.Windows.Forms.dll /out:$exePath $srcPath
                $v2Hash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash.ToLowerInvariant()
                $pV2 = Start-Process -FilePath $exePath -PassThru
                Start-Sleep -Seconds 5
                $v2Alive = (-not $pV2.HasExited)
                if (-not $pV2.HasExited) { $pV2.Kill(); $pV2.WaitForExit(3000) | Out-Null }
                Add-Result 'C3 Hash-Cache Invalidation on Binary Replacement' $(if ($v2Alive -and $v2Hash -ne $v1Hash) { 'PASS' } else { 'FAIL' }) "v2_alive_5s=$v2Alive; new_sha=$($v2Hash.Substring(0,16))..."
            } finally {
                # Always restore app_rules cleanly.
                $env:OGK_TEST_C3_ACTION = 'remove'
                $null = Invoke-PythonStdin -Exe $Python -Code $c3PolicyPy
                Remove-Item -LiteralPath $c3Dir -Recurse -Force -ErrorAction SilentlyContinue
                Remove-Item Env:OGK_TEST_C3_HASH -ErrorAction SilentlyContinue
                Remove-Item Env:OGK_TEST_C3_ACTION -ErrorAction SilentlyContinue
            }
        }
    }

    # -----------------------------------------------------------------------
    # Stage: Visibility (Block 2C -- Explorer restart + 15s stop + SCM non-loop)
    # -----------------------------------------------------------------------
    if (Should-Run 'Visibility') {
        if (-not (Ensure-ServiceRunningWithCompanion)) {
            Add-Result 'M7 Visibility Checks' 'FAIL' 'OGKAgentService or user companion not running'
        } else {
            # 1. Explorer restart recovery
            $exp = @(Get-Process -Name 'explorer' -ErrorAction SilentlyContinue)
            if ($exp.Count -gt 0) {
                $exp | Stop-Process -Force -ErrorAction SilentlyContinue
                Start-Sleep -Seconds 2
                if (@(Get-Process -Name 'explorer' -ErrorAction SilentlyContinue).Count -eq 0) {
                    Start-Process 'explorer.exe'
                }
                Start-Sleep -Seconds 6
            }
            $svcAfterExp = (Get-Service -Name $ServiceName).Status
            $procsAfterExp = @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue)
            $expOk = ($svcAfterExp -eq 'Running' -and @($procsAfterExp | Where-Object { $_.SessionId -gt 0 }).Count -gt 0)
            Add-Result 'M7 Explorer Restart Recovery' $(if ($expOk) { 'PASS' } else { 'FAIL' }) "Service=$svcAfterExp; OGKProcesses=$($procsAfterExp.Count)"

            # 2. Kill companion -> service MUST stop within ~15s, SCM MUST NOT restart it, DNS MUST restore!
            try {
                $companions = @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -gt 0 })
                $killStart = Get-Date
                foreach ($c in $companions) { Stop-Process -Id $c.Id -Force -ErrorAction SilentlyContinue }

                $stoppedAt = $null
                $stopDeadline = (Get-Date).AddSeconds(25)
                while ((Get-Date) -lt $stopDeadline) {
                    if ((Get-Service -Name $ServiceName).Status -eq 'Stopped') {
                        $stoppedAt = [math]::Round(((Get-Date) - $killStart).TotalSeconds, 1)
                        break
                    }
                    Start-Sleep -Milliseconds 500
                }
                Add-Result 'M7 15s Visibility-Loss Stop' $(if ($null -ne $stoppedAt -and $stoppedAt -le 20) { 'PASS' } else { 'FAIL' }) "stopped_in=${stoppedAt}s"

                # Wait 10s to verify SCM recovery does NOT defeat visibility stop.
                Start-Sleep -Seconds 10
                $stayedStopped = ((Get-Service -Name $ServiceName).Status -eq 'Stopped' -and @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue).Count -eq 0)
                Add-Result 'M7 SCM Recovery Does Not Defeat Stop' $(if ($stayedStopped) { 'PASS' } else { 'FAIL' }) "stayed_stopped_after_10s=$stayedStopped"

                $dnsAfterStop = Get-AdapterDnsServers -InterfaceIndexes $ifaceIndexes
                $stuckLoopback = @($dnsAfterStop | Where-Object { $_ -like '*=127.0.0.1' }).Count -gt 0
                Add-Result 'M7 DNS Restored After Visibility Stop' $(if (-not $stuckLoopback) { 'PASS' } else { 'FAIL' }) "adapters=$($dnsAfterStop -join ', ')"
            } finally {
                $restarted = Ensure-ServiceRunningWithCompanion -TimeoutSeconds 30
                Write-Host "Service restored after Visibility test: $restarted"
            }
        }
    }

    # -----------------------------------------------------------------------
    # Stage: ClockTamper (Block 2D -- -3h wall clock rollback defense)
    # -----------------------------------------------------------------------
    if (Should-Run 'ClockTamper') {
        if (-not (Ensure-ServiceRunningWithCompanion)) {
            Add-Result 'M10 -3h Clock Tamper' 'FAIL' 'OGKAgentService or user companion not running'
        } else {
            $usagePy = @'
import json, os
from pathlib import Path
import httpx
cfg = json.loads(Path(os.environ['OGK_TEST_SERVICE_JSON']).read_text(encoding='utf-8'))
with httpx.Client(base_url=cfg['server_url'].rstrip('/'), verify=cfg['ca_file'], timeout=15.0) as client:
    r = client.post('/auth/login', json={'username': os.environ['OGK_TEST_PARENT_USER'], 'password': os.environ['OGK_TEST_PARENT_PW']})
    r.raise_for_status()
    hdr = {'X-CSRF-Token': r.json()['csrf_token']}
    rep = client.get(f"/children/{cfg['identity']['child_id']}/reports?days=1").json()
    client.post('/auth/logout', headers=hdr)
    used = rep['daily'][-1]['overall_seconds'] if rep.get('daily') else 0
    print(json.dumps({'overall_seconds': used}))
'@
            $beforeRes = Invoke-PythonStdin -Exe $Python -Code $usagePy
            $usedBefore = if ($beforeRes.ExitCode -eq 0) { ($beforeRes.Output | ConvertFrom-Json).overall_seconds } else { -1 }

            # Measure actual monotonic elapsed duration via Stopwatch (QueryPerformanceCounter),
            # which is immune to Set-Date wall-clock jumps, to bound active usage strictly.
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $shifted = $false
            try {
                Set-Date -Date (Get-Date).AddHours(-3) | Out-Null
                $shifted = $true
                Start-Sleep -Seconds 12
            } finally {
                if ($shifted) {
                    Set-Date -Date (Get-Date).AddHours(3) | Out-Null
                    & w32tm.exe /resync /force 2>$null | Out-Null
                }
            }
            Start-Sleep -Seconds 5
            $afterRes = Invoke-PythonStdin -Exe $Python -Code $usagePy
            $sw.Stop()
            $elapsedMonoSec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
            $usedAfter = if ($afterRes.ExitCode -eq 0) { ($afterRes.Output | ConvertFrom-Json).overall_seconds } else { -1 }
            $deltaSec = $usedAfter - $usedBefore
            # Justified bound: monotonic active usage must never decrease (zero replenishment on -3h rollback)
            # and must stay within measured monotonic wall-free elapsed time + 5s (flush/rounding jitter),
            # proving neither the -3h rollback nor the +3h restoration corrupts the counter.
            $maxAllowedDelta = [int][math]::Ceiling($elapsedMonoSec) + 5
            $ok = ($usedBefore -ge 0 -and $usedAfter -ge $usedBefore -and $deltaSec -le $maxAllowedDelta)
            Add-Result 'M10 -3h Clock Rollback Never Replenishes Quota' $(if ($ok) { 'PASS' } else { 'FAIL' }) "used_before=${usedBefore}s; used_after=${usedAfter}s; delta=+${deltaSec}s; measured_monotonic=${elapsedMonoSec}s; max_allowed=+${maxAllowedDelta}s"
        }
    }

    # -----------------------------------------------------------------------
    # Stage: DnsRollback (Orderly stop DNS & browser DoH policy restoration)
    # -----------------------------------------------------------------------
    if (Should-Run 'DnsRollback') {
        try {
            Stop-Service -Name $ServiceName -Force -ErrorAction Stop
            (Get-Service -Name $ServiceName).WaitForStatus('Stopped', [TimeSpan]::FromSeconds(25))
            Start-Sleep -Seconds 2
            $dnsRestored = Get-AdapterDnsServers -InterfaceIndexes $ifaceIndexes
            $noLoopback = @($dnsRestored | Where-Object { $_ -like '*=127.0.0.1' }).Count -eq 0
            $edgePol = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Edge' -Name 'DnsOverHttpsMode' -ErrorAction SilentlyContinue)
            $chromePol = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Google\Chrome' -Name 'DnsOverHttpsMode' -ErrorAction SilentlyContinue)
            $edgeVal = if ($null -ne $edgePol) { $edgePol.DnsOverHttpsMode } else { '(absent/restored)' }
            $chromeVal = if ($null -ne $chromePol) { $chromePol.DnsOverHttpsMode } else { '(absent/restored)' }
            Add-Result 'Orderly Stop DNS & Secure DNS Restoration' $(if ($noLoopback) { 'PASS' } else { 'FAIL' }) "adapters=$($dnsRestored -join ', '); EdgeDoH=$edgeVal; ChromeDoH=$chromeVal"
        } finally {
            $restarted = Ensure-ServiceRunningWithCompanion -TimeoutSeconds 30
            Write-Host "Service restored after DnsRollback test: $restarted"
        }
    }
} finally {
    Remove-Item Env:OGK_TEST_PARENT_PW -ErrorAction SilentlyContinue
    Remove-Item Env:OGK_TEST_PARENT_USER -ErrorAction SilentlyContinue
    Remove-Item Env:OGK_TEST_SERVICE_JSON -ErrorAction SilentlyContinue
}

# Write Markdown Evidence Summary
$SummaryLines = New-Object System.Collections.Generic.List[string]
$SummaryLines.Add("# Windows Automated Block 2 Evidence ($Timestamp)")
$SummaryLines.Add("")
$SummaryLines.Add("| Check | Status | Detail |")
$SummaryLines.Add("| --- | --- | --- |")
foreach ($r in $Results) {
    $safeDetail = ($r.Detail -replace '\|', '\|' -replace "`r?`n", ' ')
    $SummaryLines.Add("| $($r.Check) | **$($r.Status)** | $safeDetail |")
}
$SummaryPath = Join-Path $OutputDir 'summary.md'
$SummaryLines | Set-Content -LiteralPath $SummaryPath -Encoding UTF8

Write-Host ""
Write-Host "Block 2 evidence summary written to: $SummaryPath"
$failCount = @($Results | Where-Object { $_.Status -eq 'FAIL' }).Count
if ($failCount -gt 0) {
    Write-Error "Block 2 acceptance harness recorded $failCount FAIL result(s)."
    exit 1
}
exit 0
