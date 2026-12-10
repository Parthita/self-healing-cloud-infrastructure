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
    # Docker Desktop can crash on leftover socket files; move them aside first.
    $run = Join-Path $env:LOCALAPPDATA 'Docker\run'
    if (-not (Get-Process 'com.docker.backend' -ErrorAction SilentlyContinue) -and (Test-Path $run)) {
        Rename-Item $run ('run.stale-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    }
    Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
    Write-Host 'Waiting for Docker...'
    $deadline = (Get-Date).AddMinutes(5)
    while (-not (Test-Docker)) {
        if ((Get-Date) -gt $deadline) { throw 'Docker did not start. Open Docker Desktop and read its error.' }
        Start-Sleep 5
    }
}

docker start selfheal-control-plane selfheal-worker | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'The selfheal cluster does not exist. See the README to create it.' }
Write-Host 'Waiting for the cluster...'
$ErrorActionPreference = 'Continue'
$deadline = (Get-Date).AddMinutes(5)
do { Start-Sleep 5; kubectl --context kind-selfheal get --raw /readyz 2>$null | Out-Null } until ($LASTEXITCODE -eq 0 -or (Get-Date) -gt $deadline)
kubectl --context kind-selfheal rollout status deployment/demo-app --timeout=180s
kubectl --context kind-selfheal rollout status deployment/loadgen --timeout=180s
kubectl --context kind-selfheal -n monitoring wait --for=condition=Ready pods --all --timeout=300s

$python = '.\.venv\Scripts\python.exe'
Start-Part 'prometheus' 9090 'kubectl --context kind-selfheal -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090'
Start-Part 'api' 8080 "$python -m uvicorn selfheal.api:app --host 127.0.0.1 --port 8080"
if (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object CommandLine -Match 'selfheal\.loop') {
    Write-Host 'monitor already running'
} else {
    Start-Part 'monitor' $null "$python -m selfheal.loop --interval 5"
}
Start-Part 'dashboard' 8501 "$python -m streamlit run dashboard/app.py --server.headless true --server.address 127.0.0.1 --server.port 8501"

Write-Host ''
Write-Host 'Open http://127.0.0.1:8501 (give it a minute for metrics to appear).'
