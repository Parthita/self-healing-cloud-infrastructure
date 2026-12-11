# Starts everything for the presentation on Windows. Safe to run again: running parts are skipped.
# Usage, from the repository root:  powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

function Test-Docker { try { docker info 2>&1 | Out-Null; return $LASTEXITCODE -eq 0 } catch { return $false } }
function Test-Port($port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Start-Part($name, $port, $command) {
    if ($port -and (Test-Port $port)) { Write-Host "$name already running"; return }
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle='$name'; Set-Location '$root'; $command"
    Write-Host "$name started"
}

if (-not (Test-Docker)) {
    # Docker Desktop can crash on leftover socket files; move their folders aside first.
    if (-not (Get-Process 'com.docker.backend' -ErrorAction SilentlyContinue)) {
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        foreach ($folder in 'Docker\run', 'docker-secrets-engine') {
            $path = Join-Path $env:LOCALAPPDATA $folder
            if (Test-Path $path) { Rename-Item $path ((Split-Path $path -Leaf) + ".stale-$stamp") }
        }
    }
    Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
    Write-Host 'Waiting for Docker...'
    $deadline = (Get-Date).AddMinutes(5)
    while (-not (Test-Docker)) {
        if ((Get-Date) -gt $deadline) { throw 'Docker did not start. Open Docker Desktop and read its error.' }
        Start-Sleep 5
    }
}

$ErrorActionPreference = 'Continue'
$nodes = 'selfheal-control-plane', 'selfheal-worker'
$found = docker ps -a --format '{{.Names}}'
if (@($nodes | Where-Object { $found -notcontains $_ }).Count) { throw 'The selfheal cluster does not exist. See the README to create it.' }
Write-Host 'Waiting for the cluster...'
# After a reboot Docker restarts the nodes itself, and starting one mid-restart fails
# with "port is not available". So start only what is stopped, and try again.
$deadline = (Get-Date).AddMinutes(3)
while ($true) {
    Start-Sleep 5
    $running = docker ps --format '{{.Names}}'
    $stopped = @($nodes | Where-Object { $running -notcontains $_ })
    if (-not $stopped.Count) { break }
    if ((Get-Date) -gt $deadline) { throw "Could not start: $($stopped -join ', '). Restart Docker Desktop and run this again." }
    docker start $stopped | Out-Null
}
$deadline = (Get-Date).AddMinutes(5)
do { Start-Sleep 5; kubectl --context kind-selfheal get --raw /readyz 2>$null | Out-Null } until ($LASTEXITCODE -eq 0 -or (Get-Date) -gt $deadline)
kubectl --context kind-selfheal rollout status deployment/demo-app --timeout=180s
kubectl --context kind-selfheal rollout status deployment/storefront --timeout=180s
kubectl --context kind-selfheal rollout status deployment/loadgen --timeout=180s
kubectl --context kind-selfheal -n monitoring wait --for=condition=Ready pods --all --timeout=300s

$python = '.\.venv\Scripts\python.exe'
Start-Part 'prometheus' 9090 'kubectl --context kind-selfheal -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090'
Start-Part 'storefront' 8081 'kubectl --context kind-selfheal port-forward svc/storefront 8081:8000'
Start-Part 'api' 8080 "$python -m uvicorn selfheal.api:app --host 127.0.0.1 --port 8080"
if (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object CommandLine -Match 'selfheal\.loop') {
    Write-Host 'monitor already running'
} else {
    Start-Part 'monitor' $null "$python -m selfheal.loop --interval 5"
}

$tokenSet = $env:POLICY_ADMIN_TOKEN -or ((Test-Path .env) -and (Select-String -Path .env -Pattern '^POLICY_ADMIN_TOKEN=\s*\S' -Quiet))
if (-not $tokenSet) { Write-Warning 'Set POLICY_ADMIN_TOKEN in .env: the console needs it to deploy, inject faults and reset.' }

Write-Host ''
Write-Host 'Console:    http://127.0.0.1:8080 (give it a minute for metrics to appear)'
Write-Host 'Storefront: http://127.0.0.1:8081'
