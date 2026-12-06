# Start Vowel Coach and share it over the internet through a free Cloudflare quick tunnel.
#
#   powershell -ExecutionPolicy Bypass -File scripts\share.ps1 [-Port 8000]
#
# Prints the GitHub Pages link with ?api=https://<random-words>.trycloudflare.com (also copied to the
# clipboard) that works on any phone or computer, microphone included. The tunnel address changes on
# every start; a browser that opened an older link asks for the new address (or open the new link).
# Anyone who has the address can use the app while this runs. Press Ctrl+C to stop sharing.
param([int]$Port = 8000)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) {
    $cloudflared = @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe", "$env:ProgramFiles\cloudflared\cloudflared.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $cloudflared) { throw "cloudflared not found. Install it: winget install --id Cloudflare.cloudflared -e" }

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No .venv found - see README 'Run'." }

$logDir = Join-Path $root "data"
New-Item -ItemType Directory -Force $logDir | Out-Null
$appLog = Join-Path $logDir "share-app.log"
$tunnelLog = Join-Path $logDir "share-tunnel.log"

$started = @()
try {
    $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        Write-Host "Port $Port is already in use - assuming Vowel Coach is running there."
    } else {
        Write-Host "Starting Vowel Coach on port $Port ..."
        $started += Start-Process $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", $Port `
            -WorkingDirectory $root -RedirectStandardOutput $appLog -RedirectStandardError "$appLog.err" -PassThru -WindowStyle Hidden
        $deadline = (Get-Date).AddSeconds(60)
        while (-not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
            if ($started[-1].HasExited) { throw "The app failed to start - see $appLog.err" }
            if ((Get-Date) -gt $deadline) { throw "The app did not start within 60 s - see $appLog.err" }
            Start-Sleep -Milliseconds 500
        }
    }

    Write-Host "Opening the tunnel ..."
    Remove-Item $tunnelLog -ErrorAction SilentlyContinue
    $started += Start-Process $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://localhost:$Port" `
        -RedirectStandardOutput "$tunnelLog.out" -RedirectStandardError $tunnelLog -PassThru -WindowStyle Hidden
    $url = $null
    $deadline = (Get-Date).AddSeconds(60)
    while (-not $url) {
        if ($started[-1].HasExited) { throw "cloudflared stopped - see $tunnelLog" }
        if ((Get-Date) -gt $deadline) { throw "No tunnel address after 60 s - see $tunnelLog" }
        Start-Sleep -Milliseconds 500
        $m = Select-String -Path $tunnelLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value }
    }
    $pages = "https://sergeyvbo.github.io/vowel-coach/?api=$url"
    Set-Clipboard $pages
    Write-Host ""
    Write-Host "  Vowel Coach is shared at:  $pages" -ForegroundColor Green
    Write-Host "  (or directly:              $url)"
    Write-Host "  (copied to the clipboard; it can take ~30 s before the address resolves)"
    Write-Host ""
    Write-Host "Press Ctrl+C to stop sharing."
    while ($true) {
        if ($started | Where-Object HasExited) { throw "The app or the tunnel stopped - see the logs in data\" }
        Start-Sleep -Seconds 2
    }
} finally {
    foreach ($p in $started) { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } }
    Write-Host "Stopped."
}
