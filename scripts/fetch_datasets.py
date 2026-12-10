#!/usr/bin/env python3
"""Fetch optional research data into data/raw; never adds files to Git."""
from __future__ import annotations

import argparse
import hashlib
import html
import re
import subprocess
from pathlib import Path
import zipfile
from urllib.parse import urljoin

import requests


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def sparse_checkout(repo: str, destination: Path, paths: list[str]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not (destination / ".git").exists():
        if destination.exists() and any(destination.iterdir()):
            raise FileExistsError(f"{destination} is not empty and is not the expected repository")
        subprocess.run(["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse", repo, str(destination)], check=True)
    subprocess.run(["git", "-C", str(destination), "sparse-checkout", "set", "--skip-checks", *paths], check=True)


def download_lfs_object(owner: str, repository: str, relative: str, destination: Path) -> None:
    pointer_url = f"https://raw.githubusercontent.com/{owner}/{repository}/main/{relative}"
    pointer = requests.get(pointer_url, timeout=30)
    pointer.raise_for_status()
    fields = dict(line.split(" ", 1) for line in pointer.text.splitlines() if " " in line)
    expected_hash = fields.get("oid", "").removeprefix("sha256:")
    expected_size = int(fields.get("size", "0"))
    if not expected_hash or expected_size < 1:
        raise ValueError("AIOpsArena LFS pointer did not include a valid checksum and size")
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_suffix(destination.suffix + ".part")
    if destination.exists() and destination.stat().st_size == expected_size and _sha256(destination) == expected_hash:
        print(f"Already fetched and verified {destination} ({expected_size} bytes)")
        return
    offset = part.stat().st_size if part.exists() else 0
    response = requests.get(
        f"https://media.githubusercontent.com/media/{owner}/{repository}/main/{relative}",
        headers={"Range": f"bytes={offset}-"} if offset else {}, stream=True, timeout=60,
    )
    response.raise_for_status()
    if offset and response.status_code != 206:
        offset = 0
    with part.open("ab" if offset else "wb") as output:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                output.write(chunk)
    if part.stat().st_size != expected_size or _sha256(part) != expected_hash:
        raise ValueError(f"Incomplete or checksum-invalid download at {part}; rerun to resume")
    with zipfile.ZipFile(part) as archive:
        if archive.testzip() is not None:
            raise ValueError("Downloaded archive failed CRC validation")
    part.replace(destination)
    print(f"Fetched and verified {destination} ({expected_size} bytes, sha256 {expected_hash})")


def fetch_aiopsarena(scenario: str) -> None:
    if scenario not in {"single/case1", "single/case2", "complex/case1", "complex/case2"}:
        raise ValueError("Choose a documented AIOpsArena case path")
    case = scenario.split("/")[-1]
    zip_name = "Case-1.zip" if case == "case1" else "Case-2.zip"
    relative = f"{scenario}/{zip_name}"
    download_lfs_object("AIOpsArena", "dataset", relative, RAW / "aiopsarena" / relative)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_gaia(part: str) -> None:
    choices = {
        "metrics": ["Companion_Data/metric_detection.zip"],
        "forecast": ["Companion_Data/metric_forecast.zip"],
        "logs": ["Companion_Data/log.zip"],
        "micross": ["MicroSS/metric", "MicroSS/trace", "MicroSS/business", "MicroSS/run"],
    }
    if part not in choices:
        raise ValueError(f"Choose one of {', '.join(choices)}")
    if part == "micross":
        sparse_checkout("https://github.com/CloudWise-OpenSource/GAIA-DataSet.git", RAW / "gaia", choices[part])
    else:
        relative = f"Companion_Data/{part}.zip" if part != "metrics" else "Companion_Data/metric_detection.zip"
        download_github_archive("CloudWise-OpenSource", "GAIA-DataSet", relative, RAW / "gaia" / relative)
    print(f"Fetched GAIA subset '{part}' to {RAW / 'gaia'}")


def download_github_archive(owner: str, repository: str, relative: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        with zipfile.ZipFile(destination) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"ZIP integrity check failed: {destination}")
        print(f"Already fetched and ZIP-verified {destination} ({destination.stat().st_size} bytes, sha256 {_sha256(destination)})")
        return
    part = destination.with_suffix(destination.suffix + ".part")
    url = f"https://raw.githubusercontent.com/{owner}/{repository}/main/{relative}"
    offset = part.stat().st_size if part.exists() else 0
    response = requests.get(url, headers={"Range": f"bytes={offset}-"} if offset else {}, stream=True, timeout=60)
    response.raise_for_status()
    if offset and response.status_code != 206:
        offset = 0
    with part.open("ab" if offset else "wb") as output:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                output.write(chunk)
    expected_size = int(response.headers.get("content-length", "0"))
    if expected_size and not offset and part.stat().st_size != expected_size:
        raise ValueError(f"Incomplete GAIA download at {part}; rerun to resume")
    with zipfile.ZipFile(part) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"ZIP integrity check failed: {part}")
    part.replace(destination)
    print(f"Fetched and ZIP-verified {destination} ({destination.stat().st_size} bytes, sha256 {_sha256(destination)})")


def fetch_challenge(accept_noncommercial: bool, inspect_only: bool = False, max_size_mib: int = 2048) -> None:
    if not accept_noncommercial:
        raise SystemExit("AIOps Challenge 2020 is limited to non-commercial research/classroom use. Re-run with --accept-noncommercial-use after reviewing the source terms.")
    # Official Google Drive artifact linked by the dataset repository README.
    file_id = "1nkEsD1g7THm_T58KwUQZ7o-b174fdx-n"
    destination = RAW / "aiops-challenge-2020" / "stage-one.zip"
    destination.parent.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    url = "https://drive.google.com/uc?export=download"
    endpoint = url
    params = {"id": file_id}
    response = session.get(url, params={"id": file_id}, stream=True, timeout=60)
    response.raise_for_status()
    token = next((value for key, value in response.cookies.items() if key.startswith("download_warning")), None)
    if token:
        response.close()
        params = {"id": file_id, "confirm": token}
        response = session.get(endpoint, params=params, stream=True, timeout=60)
    elif "text/html" in response.headers.get("content-type", ""):
        page = response.raw.read(64 * 1024).decode("utf-8", "replace")
        form = re.search(r'<form\b[^>]*id="download-form"[^>]*>(.*?)</form>', page, re.DOTALL)
        action = re.search(r'<form\b[^>]*action="([^"]+)"[^>]*>', page, re.DOTALL)
        fields = dict(re.findall(r'<input\b[^>]*name="([^"]+)"[^>]*value="([^"]*)"[^>]*>', form.group(1))) if form else {}
        response.close()
        if action and fields:
            endpoint = urljoin("https://drive.google.com/", html.unescape(action.group(1)))
            params = fields
            response = session.get(endpoint, params=params, stream=True, timeout=60)
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if "text/html" in content_type:
        raise RuntimeError("Google Drive returned a confirmation/error page instead of the ZIP")
    size = int(response.headers.get("content-length", "0"))
    print(f"Challenge archive response: content_type={content_type}, size_bytes={size or 'not advertised'}")
    if inspect_only:
        response.close()
        return
    if size and size > max_size_mib * 1024 * 1024:
        response.close()
        raise ValueError(f"Archive exceeds configured size cap ({max_size_mib} MiB); no bytes were saved")
    part = destination.with_suffix(destination.suffix + ".part")
    offset = part.stat().st_size if part.exists() else 0
    if offset >= size and size:
        offset = 0
    if offset:
        response.close()
        response = session.get(endpoint, params=params, headers={"Range": f"bytes={offset}-"}, stream=True, timeout=60)
        response.raise_for_status()
        if response.status_code != 206:
            offset = 0
            response.close()
            response = session.get(endpoint, params=params, stream=True, timeout=60)
    with part.open("ab" if offset else "wb") as output:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                output.write(chunk)
    actual_size = part.stat().st_size
    if size and actual_size != size:
        raise ValueError(f"Incomplete download at {part}: expected {size} bytes, got {actual_size}; rerun to resume")
    digest = hashlib.md5()
    with part.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != "fac7fe1b4e048c81ef88874334b73534":
        raise ValueError(f"Challenge archive MD5 mismatch at {part}")
    part.replace(destination)
    print(f"Downloaded and verified {destination} ({actual_size} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="dataset", required=True)
    arena = sub.add_parser("aiopsarena", help="Download one fault scenario only")
    arena.add_argument("--scenario", default="single/case1")
    gaia = sub.add_parser("gaia", help="Download one GAIA data subset")
    gaia.add_argument("--part", choices=["metrics", "forecast", "logs", "micross"], default="metrics")
    challenge = sub.add_parser("challenge2020", help="Download official stage-one ZIP")
    challenge.add_argument("--accept-noncommercial-use", action="store_true")
    challenge.add_argument("--inspect-only", action="store_true", help="Inspect download headers without saving the archive")
    challenge.add_argument("--max-size-mib", type=int, default=2048)
    args = parser.parse_args()
    if args.dataset == "aiopsarena":
        fetch_aiopsarena(args.scenario)
    elif args.dataset == "gaia":
        fetch_gaia(args.part)
    else:
        fetch_challenge(args.accept_noncommercial_use, args.inspect_only, args.max_size_mib)


if __name__ == "__main__":
    main()
