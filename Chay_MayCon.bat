@echo off
chcp 65001 >nul
echo [RETIRED] Chay_MayCon.bat (legacy plain-HTTP/hosts launcher) has been retired.
echo.
echo Use the supported Windows OGK-Agent SCM service workflow instead:
echo   1. Stage trust and enrollment as Administrator:
echo        "C:\Program Files\OGK-Agent\OGK-Agent.exe" enroll --server https://^<LAN-IP^>:8008/api/v1 --ca-file C:\OGK\lab-ca.pem --trust-bundle C:\OGK\trust.json --dns-upstream ^<RESOLVER-IP^> --interface-index ^<IDX^>
echo   2. Install and start the LocalSystem service:
echo        "C:\Program Files\OGK-Agent\OGK-Agent.exe" --startup auto install
echo        "C:\Program Files\OGK-Agent\OGK-Agent.exe" start
echo.
echo See agent\SERVICE.md and docs\windows-acceptance.md for full instructions.
exit /b 1
