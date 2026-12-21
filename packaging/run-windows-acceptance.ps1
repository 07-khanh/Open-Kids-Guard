<#
.SYNOPSIS
Non-destructive Windows 10/11 x64 acceptance verification and evidence collector.

.DESCRIPTION
Runs the automatable Phase 3 acceptance checks on a Windows 10/11 x64 test
machine and writes structured evidence into acceptance-evidence-<timestamp>\
without resetting or modifying any existing live database or ProgramData state.

Stages:
- Preflight : OS build/x64 architecture check, Chrome/Edge/Python/Node versions,
              PowerShell AST validation of install-windows.ps1 & update-windows.ps1,
              OGK-Agent.exe self-check (recording dns_udp_connreset_disabled),
              and bundle SHA-256 inventory.
- Service   : sc.exe qc/qfailure/query OGKAgentService, icacls on Program Files
              and ProgramData, bootstrap.json removal check, and non-SYSTEM
              DPAPI isolation proof (cache.key must NOT decrypt under admin/user).
- DNS       : Live 127.0.0.1:53 queries for Set1 (blocked_50), Set2 (education_20),
              Set3 (Appendix 60), Google/Bing SafeSearch CNAME checks, NT6
              tongdai111.vn check, plus before/after startup-diagnostics.log diff.
- Retention : Isolated disposable-DB 90-day cutoff verification in %TEMP%
              (never touches any existing live database).
- Tests     : Native Windows pip check, pytest -v, and Node frontend/extension suites.
#>
[CmdletBinding()]
param(
    [ValidateSet('All', 'Preflight', 'Service', 'DNS', 'Retention', 'Tests')]
    [string]$Stage = 'All',
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$BundleExe = 'dist\OGK-Agent\OGK-Agent.exe',
    [string]$InstallRoot = 'C:\Program Files\OGK-Agent',
    [string]$ServiceName = 'OGKAgentService',
    [string]$OutputDir = '',
    [switch]$SkipTkCheck
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$Timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $env:TEMP "ogk-acceptance-evidence-$Timestamp"
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

$SummaryLines = New-Object System.Collections.Generic.List[string]
$Results = New-Object System.Collections.Generic.List[object]

function Add-Result {
    param(
        [string]$Check,
        [string]$Status,
        [string]$Detail
    )
    $Results.Add([pscustomobject]@{ Check = $Check; Status = $Status; Detail = $Detail })
    Write-Host "[$Status] $Check -- $Detail"
}

function Should-Run {
    param([string]$Target)
    return ($Stage -eq 'All' -or $Stage -eq $Target)
}

function Test-PowerShellAst {
    param([string]$ScriptPath)
    $tokens = $null
    $errors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($ScriptPath, [ref]$tokens, [ref]$errors)
    if ($errors -and $errors.Count -gt 0) {
        $msg = ($errors | ForEach-Object { "line $($_.Extent.StartLineNumber): $($_.Message)" }) -join '; '
        throw "AST syntax error in $ScriptPath -- $msg"
    }
}

function Get-BrowserVersion {
    param([string[]]$CandidatePaths)
    foreach ($p in $CandidatePaths) {
        if (Test-Path -LiteralPath $p -PathType Leaf) {
            return (Get-Item -LiteralPath $p).VersionInfo.ProductVersion
        }
    }
    return 'not-found'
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

function Invoke-NativeCaptured {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$Arguments = @()
    )
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $out = (& $Exe @Arguments 2>&1) | ForEach-Object { $_.ToString() }
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = ($out -join [Environment]::NewLine) }
    } finally {
        $ErrorActionPreference = $prev
    }
}

Write-Host "========================================================================"
Write-Host "  OGK-Agent Windows 10/11 x64 Acceptance Evidence Harness"
Write-Host "  Output directory: $OutputDir"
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

function Invoke-NativeCaptured {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$Arguments = @()
    )
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $out = (& $Exe @Arguments 2>&1) | ForEach-Object { $_.ToString() }
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = ($out -join [Environment]::NewLine) }
    } finally {
        $ErrorActionPreference = $prev
    }
}

Write-Host "========================================================================"

# ---------------------------------------------------------------------------
# Stage: Preflight
# ---------------------------------------------------------------------------
if (Should-Run 'Preflight') {
    $os = Get-CimInstance Win32_OperatingSystem
    $arch = $env:PROCESSOR_ARCHITECTURE
    $isX64 = ($arch -eq 'AMD64')
    $osInfo = "$($os.Caption) Build $($os.BuildNumber) ($($os.Version)) Arch=$arch"
    Add-Result 'OS & Architecture' $(if ($isX64) { 'PASS' } else { 'WARN-NON-X64' }) $osInfo
    if (-not $isX64) {
        Write-Warning 'Host is NOT native x64 (AMD64). Results are compatibility observations only and do NOT close native Windows 10/11 x64 acceptance.'
    }

    $pyRes = Invoke-PythonStdin -Exe $Python -Code 'import sys, struct; print(sys.version.split()[0], str(struct.calcsize("P")*8) + "-bit")'
    Add-Result 'Python Runtime' $(if ($pyRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) $pyRes.Output

    $nodeRes = Invoke-NativeCaptured -Exe 'node' -Arguments @('--version')
    Add-Result 'Node.js Runtime' $(if ($nodeRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) $nodeRes.Output

    $edgeVer = Get-BrowserVersion @(
        'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        'C:\Program Files\Microsoft\Edge\Application\msedge.exe'
    )
    $chromeVer = Get-BrowserVersion @(
        'C:\Program Files\Google\Chrome\Application\chrome.exe',
        'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'
    )
    Add-Result 'Declared Browsers' 'INFO' "Edge=$edgeVer; Chrome=$chromeVer"

    foreach ($psFile in @('packaging\install-windows.ps1', 'packaging\update-windows.ps1', 'packaging\build-windows.ps1', 'packaging\run-windows-acceptance.ps1', 'packaging\run-windows-block2.ps1')) {
        $fullPs = Join-Path $RepoRoot $psFile
        try {
            Test-PowerShellAst -ScriptPath $fullPs
            Add-Result "PowerShell AST ($psFile)" 'PASS' '0 parse errors'
        } catch {
            Add-Result "PowerShell AST ($psFile)" 'FAIL' $_.Exception.Message
        }
    }

    $exeToCheck = if (Test-Path -LiteralPath $BundleExe -PathType Leaf) { $BundleExe } else { Join-Path $InstallRoot 'OGK-Agent.exe' }
    if (Test-Path -LiteralPath $exeToCheck -PathType Leaf) {
        $checkArgs = @('self-check')
        if ($SkipTkCheck) { $checkArgs += '--no-tk' }
        $scRes = Invoke-NativeCaptured -Exe $exeToCheck -Arguments $checkArgs
        $selfCheckOut = $scRes.Output
        $selfCheckOut | Set-Content -LiteralPath (Join-Path $OutputDir 'self-check.json') -Encoding UTF8
        if ($scRes.ExitCode -eq 0) {
            try {
                $parsed = $selfCheckOut | ConvertFrom-Json
                $async = $parsed.async_dns_ipc
                Add-Result 'Bundle self-check' 'PASS' (
                    "udp_connreset_disabled=$($async.dns_udp_connreset_disabled); " +
                    "ipv6=$($async.dns_ipv6_listening); " +
                    "in_place_reload=$($async.dns_in_place_reload); " +
                    "skew_guard=$($async.command_skew_guard)"
                )
            } catch {
                Add-Result 'Bundle self-check' 'PASS' 'Exit 0 (see self-check.json)'
            }
        } else {
            Add-Result 'Bundle self-check' 'FAIL' "Exit $($scRes.ExitCode) (see self-check.json)"
        }
        $exeHash = (Get-FileHash -LiteralPath $exeToCheck -Algorithm SHA256).Hash
        Add-Result 'Bundle EXE SHA-256' 'INFO' "$exeToCheck -> $exeHash"
    } else {
        Add-Result 'Bundle self-check' 'PENDING' 'OGK-Agent.exe not built/installed yet (run packaging\build-windows.ps1)'
    }

    $csvPath = Join-Path $RepoRoot 'dist\windows-bundle-sha256.csv'
    if (Test-Path -LiteralPath $csvPath -PathType Leaf) {
        Copy-Item -LiteralPath $csvPath -Destination (Join-Path $OutputDir 'windows-bundle-sha256.csv') -Force
    }
}

# ---------------------------------------------------------------------------
# Stage: Service (SCM, ACLs, DPAPI isolation)
# ---------------------------------------------------------------------------
if (Should-Run 'Service') {
    $programData = if ([string]::IsNullOrWhiteSpace($env:ProgramData)) { 'C:\ProgramData' } else { $env:ProgramData }
    $agentData = Join-Path $programData 'OGK-Agent'

    $qc = (Invoke-NativeCaptured -Exe 'sc.exe' -Arguments @('qc', $ServiceName)).Output
    $qfail = (Invoke-NativeCaptured -Exe 'sc.exe' -Arguments @('qfailure', $ServiceName)).Output
    $qstat = (Invoke-NativeCaptured -Exe 'sc.exe' -Arguments @('query', $ServiceName)).Output
    ($qc + "`n---`n" + $qfail + "`n---`n" + $qstat) | Set-Content -LiteralPath (Join-Path $OutputDir 'scm-status.txt') -Encoding UTF8
    $isLocalSystem = ($qc -match 'LocalSystem')
    $isRunning = ($qstat -match 'RUNNING')
    Add-Result 'SCM Service Status' $(if ($isLocalSystem -and $isRunning) { 'PASS' } else { 'WARN' }) "LocalSystem=$isLocalSystem; Running=$isRunning (see scm-status.txt)"

    if (Test-Path -LiteralPath $InstallRoot -PathType Container) {
        (Invoke-NativeCaptured -Exe 'icacls.exe' -Arguments @($InstallRoot)).Output | Set-Content -LiteralPath (Join-Path $OutputDir 'acl-program-files.txt') -Encoding UTF8
        Add-Result 'Program Files ACLs' 'INFO' 'Saved to acl-program-files.txt (verify SYSTEM/Admin F, Users RX)'
    }
    if (Test-Path -LiteralPath $agentData -PathType Container) {
        (Invoke-NativeCaptured -Exe 'icacls.exe' -Arguments @($agentData)).Output | Set-Content -LiteralPath (Join-Path $OutputDir 'acl-program-data.txt') -Encoding UTF8
        $hasKey = Test-Path -LiteralPath (Join-Path $agentData 'cache.key') -PathType Leaf
        $hasDb = Test-Path -LiteralPath (Join-Path $agentData 'agent.sqlite3') -PathType Leaf
        $hasCfg = Test-Path -LiteralPath (Join-Path $agentData 'service.json') -PathType Leaf
        $hasBoot = Test-Path -LiteralPath (Join-Path $agentData 'bootstrap.json') -PathType Leaf
        Add-Result 'ProgramData State Files' $(if ($hasKey -and $hasDb -and $hasCfg -and -not $hasBoot) { 'PASS' } else { 'WARN' }) "cache.key=$hasKey; agent.sqlite3=$hasDb; service.json=$hasCfg; bootstrap.json=$hasBoot"

        # Non-SYSTEM DPAPI isolation proof: current interactive user/admin MUST NOT be able to unwrap LocalSystem cache.key.
        if ($hasKey) {
            try {
                Add-Type -AssemblyName System.Security
                $rawKey = [System.IO.File]::ReadAllBytes((Join-Path $agentData 'cache.key'))
                $null = [System.Security.Cryptography.ProtectedData]::Unprotect(
                    $rawKey,
                    $null,
                    [System.Security.Cryptography.DataProtectionScope]::CurrentUser
                )
                Add-Result 'LocalSystem DPAPI Isolation' 'FAIL' 'Interactive account unexpectedly decrypted cache.key!'
            } catch {
                Add-Result 'LocalSystem DPAPI Isolation' 'PASS' "Interactive account rejected as expected ($($_.Exception.GetType().Name))"
            }
        }
    } else {
        Add-Result 'ProgramData State Files' 'PENDING' "$agentData not provisioned yet"
    }
}

# ---------------------------------------------------------------------------
# Stage: DNS (C2 Corpora, SafeSearch, NT6, diagnostics diff)
# ---------------------------------------------------------------------------
if (Should-Run 'DNS') {
    $programData = if ([string]::IsNullOrWhiteSpace($env:ProgramData)) { 'C:\ProgramData' } else { $env:ProgramData }
    $diagPath = Join-Path $programData 'OGK-Agent\startup-diagnostics.log'
    $beforeLen = if (Test-Path -LiteralPath $diagPath -PathType Leaf) { (Get-Item -LiteralPath $diagPath).Length } else { 0 }

    $dnsPy = @'
import json, sys
import dns.message, dns.query, dns.rcode, dns.rdatatype

corpus = json.load(open('agent/dns_data/corpus.json', encoding='utf-8'))

def ask(name, rdtype='A', server='127.0.0.1'):
    q = dns.message.make_query(name, rdtype)
    try:
        r = dns.query.udp(q, server, port=53, timeout=3.0)
        return dns.rcode.to_text(r.rcode()), [rr.to_text() for rr in r.answer]
    except Exception as exc:
        return f'ERR:{type(exc).__name__}', [str(exc)]

def run_set(names):
    counts = {}
    noerror_with_answers = 0
    refused = 0
    non_noerror = []
    empty_noerror = []
    errors = []
    for host in names:
        rc, ans = ask(host)
        counts[rc] = counts.get(rc, 0) + 1
        if rc == 'REFUSED':
            refused += 1
        if rc == 'NOERROR':
            if len(ans) >= 1:
                noerror_with_answers += 1
            else:
                empty_noerror.append(host)
        else:
            non_noerror.append((host, rc))
        if rc.startswith('ERR:'):
            errors.append((host, rc, ans))
    return {
        'total': len(names),
        'rcodes': counts,
        'refused': refused,
        'noerror_with_answers': noerror_with_answers,
        'empty_noerror': empty_noerror[:10],
        'non_noerror': non_noerror[:10],
        'errors': errors[:10],
    }

report = {
    'set1_blocked_50': run_set(corpus['blocked_50']),
    'set2_education_20': run_set(corpus['education']),
    'set3_appendix': {
        group: run_set(corpus[group])
        for group in ('education', 'child_entertainment', 'social_media', 'games', 'doh', 'simulated_blocked_10')
    },
    'safesearch_google': ask('www.google.com', 'CNAME'),
    'safesearch_google_a': ask('www.google.com', 'A'),
    'safesearch_google_aaaa': ask('www.google.com', 'AAAA'),
    'safesearch_bing': ask('www.bing.com', 'CNAME'),
    'safesearch_bing_a': ask('www.bing.com', 'A'),
    'safesearch_bing_aaaa': ask('www.bing.com', 'AAAA'),
    'nt6_tongdai111': ask('tongdai111.vn', 'A'),
    'non_exempt_111vn': ask('111.vn', 'A'),
}
print(json.dumps(report, indent=2))
'@
    $dnsRes = Invoke-PythonStdin -Exe $Python -Code $dnsPy
    $dnsJson = $dnsRes.Output
    $dnsJson | Set-Content -LiteralPath (Join-Path $OutputDir 'dns-corpus-report.json') -Encoding UTF8
    if ($dnsRes.ExitCode -eq 0) {
        $d = $dnsJson | ConvertFrom-Json
        $b50 = [int]$d.set1_blocked_50.refused
        $b50Err = @($d.set1_blocked_50.errors).Count
        Add-Result 'DNS Set1 blocked_50 (>=48/50 REFUSED)' $(if ($b50 -ge 48 -and $b50Err -eq 0) { 'PASS' } else { 'FAIL' }) "REFUSED=$b50/50; errors=$b50Err"

        $e20Ref = [int]$d.set2_education_20.refused
        $e20NoErr = [int]$d.set2_education_20.noerror_with_answers
        $e20Err = @($d.set2_education_20.errors).Count
        Add-Result 'DNS Set2 education_20 (0 FP, NOERROR+ans)' $(if ($e20Ref -eq 0 -and $e20NoErr -eq 20 -and $e20Err -eq 0) { 'PASS' } else { 'FAIL' }) "NOERROR_ANS=$e20NoErr/20; REFUSED=$e20Ref/20; errors=$e20Err"

        $appendixSpecs = @(
            @{ Name = 'education';            Mode = 'allow'; Total = 20 },
            @{ Name = 'child_entertainment';  Mode = 'allow'; Total = 10 },
            @{ Name = 'social_media';         Mode = 'block'; Total = 8  },
            @{ Name = 'games';                Mode = 'block'; Total = 7  },
            @{ Name = 'doh';                  Mode = 'block'; Total = 5  },
            @{ Name = 'simulated_blocked_10'; Mode = 'block'; Total = 10 }
        )
        foreach ($spec in $appendixSpecs) {
            $grp = $d.set3_appendix.($spec.Name)
            $grpErr = @($grp.errors).Count
            if ($spec.Mode -eq 'allow') {
                $ok = ([int]$grp.refused -eq 0 -and [int]$grp.noerror_with_answers -eq $spec.Total -and $grpErr -eq 0)
                Add-Result "DNS Appendix $($spec.Name) (allow)" $(if ($ok) { 'PASS' } else { 'FAIL' }) "NOERROR_ANS=$($grp.noerror_with_answers)/$($spec.Total); REFUSED=$($grp.refused); errors=$grpErr"
            } else {
                $ok = ([int]$grp.refused -eq $spec.Total -and $grpErr -eq 0)
                Add-Result "DNS Appendix $($spec.Name) (block)" $(if ($ok) { 'PASS' } else { 'FAIL' }) "REFUSED=$($grp.refused)/$($spec.Total); errors=$grpErr"
            }
        }

        $gCname = ($d.safesearch_google[1] -join ' ') -match 'forcesafesearch\.google\.com'
        $gA = ($d.safesearch_google_a[0] -eq 'NOERROR' -and @($d.safesearch_google_a[1]).Count -ge 1)
        $gAAAA = ($d.safesearch_google_aaaa[0] -eq 'NOERROR')
        $bCname = ($d.safesearch_bing[1] -join ' ') -match 'strict\.bing\.com'
        $bA = ($d.safesearch_bing_a[0] -eq 'NOERROR' -and @($d.safesearch_bing_a[1]).Count -ge 1)
        $bAAAA = ($d.safesearch_bing_aaaa[0] -eq 'NOERROR')
        Add-Result 'SafeSearch DNS (Google & Bing CNAME/A/AAAA)' $(if ($gCname -and $gA -and $gAAAA -and $bCname -and $bA -and $bAAAA) { 'PASS' } else { 'FAIL' }) "Google(CNAME=$gCname,A=$gA,AAAA=$gAAAA); Bing(CNAME=$bCname,A=$bA,AAAA=$bAAAA)"

        $nt6Ans = @($d.nt6_tongdai111[1]).Count
        $nt6Ok = ($d.nt6_tongdai111[0] -eq 'NOERROR' -and $nt6Ans -ge 1)
        Add-Result 'NT6 Hotline (tongdai111.vn NOERROR+ans)' $(if ($nt6Ok) { 'PASS' } else { 'FAIL' }) "rcode=$($d.nt6_tongdai111[0]); answers=$nt6Ans"
    } else {
        Add-Result 'DNS Corpus Run' 'FAIL' "Python DNS check exited $($dnsRes.ExitCode) (see dns-corpus-report.json)"
    }

    if (Test-Path -LiteralPath $diagPath -PathType Leaf) {
        $afterLen = (Get-Item -LiteralPath $diagPath).Length
        if ($afterLen -gt $beforeLen) {
            $bytes = [System.IO.File]::ReadAllBytes($diagPath)
            $delta = [System.Text.Encoding]::UTF8.GetString($bytes, [int]$beforeLen, [int]($afterLen - $beforeLen))
            $delta | Set-Content -LiteralPath (Join-Path $OutputDir 'diagnostics-delta-during-dns.log') -Encoding UTF8
            Add-Result 'DNS Diagnostics Delta' 'INFO' "Captured $($afterLen - $beforeLen) new bytes in diagnostics-delta-during-dns.log"
        } else {
            Add-Result 'DNS Diagnostics Delta' 'PASS' '0 new diagnostic/restart lines during corpus run'
        }
    }
}

# ---------------------------------------------------------------------------
# Stage: Retention (isolated disposable DB in %TEMP%)
# ---------------------------------------------------------------------------
if (Should-Run 'Retention') {
    $retPy = @'
import base64, json, os, secrets, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone
from uuid import uuid4

with tempfile.TemporaryDirectory(prefix='ogk-ret-accept-') as tmp:
    db_path = os.path.join(tmp, 'disposable.db')
    env = {
        **os.environ,
        'MMT_DB_PATH': db_path,
        'MMT_DATA_KEY': base64.b64encode(secrets.token_bytes(32)).decode(),
        'MMT_SIGNING_KEY': base64.b64encode(secrets.token_bytes(32)).decode(),
        'MMT_SEED_PASSWORD': 'RetentionAcceptPass#2026',
    }
    subprocess.run([sys.executable, '-m', 'backend.scripts.database', 'seed'], env=env, check=True, capture_output=True)
    # Insert 90d-1s (keep) and 90d+60s (purge) rows, then invoke retention CLI.
    insert_code = """
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from backend.app import database, core_models as m
from backend.scripts.database import CHILD_ID
now = datetime.now(timezone.utc)
old_ts = (now - timedelta(days=90, seconds=60)).timestamp()
new_ts = (now - timedelta(days=90) + timedelta(seconds=60)).timestamp()
with database.SessionLocal.begin() as db:
    dev = db.query(m.Device).first()
    for label, ts in (('old.example', old_ts), ('keep.example', new_ts)):
        did = str(uuid4())
        db.add(m.Activity(delivery_id=did, device_id=dev.id, child_id=CHILD_ID, ts=ts,
                          type='domain_query', subject=label, duration_sec=0, policy_id=str(uuid4()), canonical='{}'))
"""
    subprocess.run([sys.executable, '-c', insert_code], env=env, check=True)
    out = subprocess.run([sys.executable, '-m', 'backend.scripts.retention'], env=env, check=True, capture_output=True, text=True)
    verify_code = """
from backend.app import database, core_models as m
with database.SessionLocal() as db:
    subjects = sorted(r.subject for r in db.query(m.Activity).all())
assert subjects == ['keep.example'], f'Unexpected surviving subjects: {subjects}'
print('SURVIVED:', subjects)
"""
    ver = subprocess.run([sys.executable, '-c', verify_code], env=env, check=True, capture_output=True, text=True)
    print(out.stdout.strip(), '|', ver.stdout.strip())
'@
    $retRes = Invoke-PythonStdin -Exe $Python -Code $retPy
    Add-Result 'Disposable 90-day Retention CLI' $(if ($retRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) ($retRes.Output -replace "`r?`n", ' ')
}

# ---------------------------------------------------------------------------
# Stage: Tests (Native Windows pytest + Node)
# ---------------------------------------------------------------------------
if (Should-Run 'Tests') {
    $pipRes = Invoke-NativeCaptured -Exe $Python -Arguments @('-m', 'pip', 'check')
    Add-Result 'Windows pip check' $(if ($pipRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) ($pipRes.Output -replace "`r?`n", ' ')

    $pyRes = Invoke-NativeCaptured -Exe $Python -Arguments @('-m', 'pytest', '-v')
    $pyRes.Output | Set-Content -LiteralPath (Join-Path $OutputDir 'pytest-windows.log') -Encoding UTF8
    $pyTail = (Get-Content -LiteralPath (Join-Path $OutputDir 'pytest-windows.log') -Tail 3) -join ' | '
    Add-Result 'Windows pytest -v' $(if ($pyRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) $pyTail

    $nodeFiles = @(Get-ChildItem -Path 'frontend-tests\*.test.cjs', 'browser-extension\tests\*.test.cjs' | ForEach-Object { $_.FullName })
    $nodeRes = Invoke-NativeCaptured -Exe 'node' -Arguments (@('--test') + $nodeFiles)
    $nodeRes.Output | Set-Content -LiteralPath (Join-Path $OutputDir 'node-tests-windows.log') -Encoding UTF8
    $nodeTail = (Get-Content -LiteralPath (Join-Path $OutputDir 'node-tests-windows.log') -Tail 6) -join ' | '
    Add-Result 'Windows Node tests' $(if ($nodeRes.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) $nodeTail
}

# ---------------------------------------------------------------------------
# Write Markdown Summary Report
# ---------------------------------------------------------------------------
$SummaryLines.Add("# Windows 10/11 x64 Acceptance Evidence ($Timestamp)")
$SummaryLines.Add("")
$SummaryLines.Add("| Check | Status | Detail |")
$SummaryLines.Add("| --- | --- | --- |")
foreach ($r in $Results) {
    $safeDetail = ($r.Detail -replace '\|', '\|' -replace "`r?`n", ' ')
    $SummaryLines.Add("| $($r.Check) | **$($r.Status)** | $safeDetail |")
}
$SummaryLines.Add("")
$SummaryLines.Add("## Remaining Interactive / Two-Device Checks (Record Manually)")
$SummaryLines.Add("- [ ] Phase C1: Edge/Chrome disk cache, memory cache, BFCache, open tabs, omnibox dedup vs InPrivate fallback, stale-session CSRF feedback, extension re-enable reattach, school_portals block override.")
$SummaryLines.Add("- [ ] Phase C3 (standard non-admin child user): renamed executable SHA-256 block, binary replacement cache invalidation, unreadable binary fault, emergency/system process safety.")
$SummaryLines.Add("- [ ] Phase M7 visibility: Explorer crash/restart recovery, companion kill/freeze/hidden-icon -> 15s stop (SCM does not defeat stop), logoff/fast-user-switching stop.")
$SummaryLines.Add("- [ ] Phase M8-M10 stopwatch measurements: policy <=60s, rapid add_15m/lock/unlock <=5s (confirm 0 untrusted_command_time failures), 3-min quota (180s lock), schedule <=5s, 1-hour accuracy (<=+/-30s), -3h clock tamper, sleep/reboot/DST/7-day fail-open/100-MiB queue.")
$SummaryLines.Add("- [ ] Two-device manual demo: shared online device-seconds, offline overspend + reconnect reconciliation, online+offline child deletion/pending wipe/receipt, clean uninstall DNS restoration.")

$SummaryPath = Join-Path $OutputDir 'summary.md'
$SummaryLines | Set-Content -LiteralPath $SummaryPath -Encoding UTF8

Write-Host ""
Write-Host "Evidence summary written to: $SummaryPath"
exit 0
