<#
.SYNOPSIS
Start all cluster services, port-forwards, control API, monitor loop, and open the demo UIs.
.DESCRIPTION
Wraps scripts\start-demo.ps1, waits for the Control API health endpoint, prints all
service URLs (including Swagger UI at /docs), and optionally opens them in the browser.
.PARAMETER NoBrowser
Skip opening the web browser tabs automatically.
.PARAMETER WithAppPortForward
Also forward svc/demo-app 8000:8000 for local fault-injection scripts.
#>
param(
    [switch]$NoBrowser,
    [switch]$WithAppPortForward
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'start-demo.ps1')
if ($LASTEXITCODE -ne 0) { throw 'start-demo.ps1 failed.' }

if ($WithAppPortForward) {
    $listening = [bool](Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
    if (-not $listening) {
        Start-Process powershell -ArgumentList '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle='demo-app-pf'; Set-Location '$root'; kubectl --context kind-selfheal port-forward svc/demo-app 8000:8000"
        Write-Host 'demo-app port-forward (8000) started'
    } else {
        Write-Host 'demo-app port-forward (8000) already running'
    }
}

Write-Host 'Waiting for Control API health...'
$deadline = (Get-Date).AddSeconds(30)
$healthy = $false
while ((Get-Date) -lt $deadline) {
    try {
        $resp = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/health' -TimeoutSec 2
        if ($resp.status -eq 'ok') { $healthy = $true; break }
    } catch { }
    Start-Sleep 2
}

Write-Host ''
Write-Host '=== Self-Healing Cloud Infrastructure Ready ==='
Write-Host 'Operations Console : http://127.0.0.1:8080'
Write-Host 'Swagger UI         : http://127.0.0.1:8080/docs'
Write-Host 'ReDoc              : http://127.0.0.1:8080/redoc'
Write-Host 'OpenAPI JSON       : http://127.0.0.1:8080/openapi.json'
Write-Host 'Campus Store       : http://127.0.0.1:8081'
Write-Host 'Prometheus         : http://127.0.0.1:9090'
if (-not $healthy) {
    Write-Warning 'Control API did not respond within 30s; check the api PowerShell window.'
}

if (-not $NoBrowser) {
    Start-Process 'http://127.0.0.1:8080'
    Start-Process 'http://127.0.0.1:8081'
    Start-Process 'http://127.0.0.1:8080/docs'
}
