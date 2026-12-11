"""Run scripts/start-demo.ps1 with Docker, kubectl and process creation replaced."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "start-demo.ps1"
pytestmark = pytest.mark.skipif(sys.platform != "win32" or not shutil.which("powershell"), reason="Windows script")

# Functions take precedence over programs and cmdlets, so nothing real is started.
HARNESS = r"""
$global:up = $false
$global:running = @()
$env:LOCALAPPDATA = '@TMP@'
function docker {
    $global:LASTEXITCODE = 0
    switch ($args[0]) {
        'info'  { if (-not $global:up) { $global:LASTEXITCODE = 1 } }
        'ps'    { if ($args -contains '-a') { 'selfheal-control-plane'; 'selfheal-worker' } else { $global:running } }
        'start' { $global:running = @('selfheal-control-plane', 'selfheal-worker'); Write-Host "CALL docker start" }
    }
}
function kubectl { $global:LASTEXITCODE = 0 }
function Start-Process {
    param($FilePath, $ArgumentList)
    if ($FilePath -like '*Docker Desktop.exe') { $global:up = $true; Write-Host 'CALL desktop' }
    else { Write-Host "CALL part $($ArgumentList[-1])" }
}
function Start-Sleep { }
function Get-NetTCPConnection { @LISTENING@ }
function Get-CimInstance { }
function Get-Process { }
& '@SCRIPT@'
"""


def run(tmp_path, listening="$null"):
    harness = tmp_path / "harness.ps1"
    harness.write_text(HARNESS.replace("@TMP@", str(tmp_path)).replace("@SCRIPT@", str(SCRIPT))
                       .replace("@LISTENING@", listening), encoding="utf-8")
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_cold_start_brings_up_docker_the_cluster_and_every_part(tmp_path):
    (tmp_path / "Docker" / "run").mkdir(parents=True)
    (tmp_path / "docker-secrets-engine").mkdir()
    output = run(tmp_path)
    assert output.index("CALL desktop") < output.index("CALL docker start") < output.index("CALL part")
    parts = [line for line in output.splitlines() if line.startswith("CALL part")]
    assert len(parts) == 4
    for expected in ("9090:9090", "8081:8000", "selfheal.api:app", "selfheal.loop"):
        assert any(expected in line for line in parts), expected
    # Leftover socket folders are moved aside before Docker Desktop starts.
    assert not (tmp_path / "Docker" / "run").exists()
    assert list((tmp_path / "Docker").glob("run.stale-*"))
    assert not (tmp_path / "docker-secrets-engine").exists()
    assert list(tmp_path.glob("docker-secrets-engine.stale-*"))


def test_running_it_again_skips_parts_that_are_listening(tmp_path):
    output = run(tmp_path, listening="'busy'")
    parts = [line for line in output.splitlines() if line.startswith("CALL part")]
    assert len(parts) == 1 and "selfheal.loop" in parts[0]
