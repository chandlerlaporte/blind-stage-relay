#!/usr/bin/env python3
"""Assemble the private Windows Python runtime that ships inside the installer.

Works on Windows, Linux or macOS (wheels are fetched for win_amd64):
  1. Downloads the official CPython for Windows from NuGet (package "python").
  2. Installs the backend and its pinned dependencies as win_amd64 wheels into it.
  3. Downloads the Windows Stockfish binary (see fetch_stockfish.py).

Output: resources/python-win/  (copied to <install>/resources/python by electron-builder)

The bundled interpreter is started with -I (isolated mode), so it ignores PYTHON*
environment variables and user site-packages on the user's machine.
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PY_VERSION = "3.13.17"
NUGET = f"https://api.nuget.org/v3-flatcontainer/python/{PY_VERSION}/python.{PY_VERSION}.nupkg"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resources" / "python-win"

# Not needed at runtime; removed to keep the installer small.
SDIST_ONLY = {"chess"}
# pip evaluates environment markers for the build host, so dependencies that are only
# required on Windows ("; sys_platform == 'win32'") are added explicitly.
WINDOWS_ONLY = ["colorama==0.4.6", "tzdata"]
PRUNE_DIRS = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "__pycache__", "pydoc_data"}


def fetch_python() -> None:
    print(f"Downloading CPython {PY_VERSION} for Windows (NuGet)")
    with urllib.request.urlopen(NUGET, timeout=300) as r:  # noqa: S310 - fixed https URL
        data = r.read()
    if OUT.exists():
        shutil.rmtree(OUT)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if not name.startswith("tools/") or name.endswith("/"):
                continue
            rel = Path(name[len("tools/") :])
            if any(p in PRUNE_DIRS for p in rel.parts):
                continue
            dest = OUT / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(name))
    if not (OUT / "python.exe").exists():
        raise SystemExit("python.exe missing from the NuGet package")


def install_packages() -> None:
    site = OUT / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    reqs = [ln.strip() for ln in (ROOT / "backend" / "requirements.txt").read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    # Pure-Python packages published only as source: build their (platform-independent) wheels here.
    sdist_only = [r for r in reqs if r.split("==")[0].split("[")[0] in SDIST_ONLY]
    binary = [r for r in reqs if r not in sdist_only]
    with tempfile.TemporaryDirectory() as tmp:
        pip = [sys.executable, "-m", "pip"]
        subprocess.run([*pip, "wheel", "--use-pep517", "--no-deps", "-w", tmp, str(ROOT / "backend"), *sdist_only], check=True)
        local = sorted(Path(tmp).glob("*.whl"))
        bad = [w.name for w in local if not w.name.endswith("-py3-none-any.whl")]
        if bad:
            raise SystemExit(f"Expected pure-Python wheels only, got {bad}")
        common = [
            *pip, "install", "--no-compile", "--disable-pip-version-check",
            "--target", str(site), "--platform", "win_amd64", "--python-version", PY_VERSION.rsplit(".", 1)[0],
            "--implementation", "cp", "--only-binary=:all:", "--upgrade",
        ]
        subprocess.run([*common, *binary, *WINDOWS_ONLY], check=True)
        subprocess.run([*common, "--no-deps", *map(str, local)], check=True)
    for d in list(site.rglob("__pycache__")):
        shutil.rmtree(d, ignore_errors=True)
    if not (site / "chessvision" / "server.py").exists():
        raise SystemExit("backend was not installed")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-stockfish", action="store_true")
    args = ap.parse_args()
    fetch_python()
    install_packages()
    if not args.skip_stockfish:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_stockfish.py"), "--platform", "windows"], check=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) // (1024 * 1024)
    print(f"Windows runtime ready in {OUT} ({size} MiB)")


if __name__ == "__main__":
    main()
