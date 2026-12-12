#!/usr/bin/env python3
"""Download the official Stockfish release binary into resources/stockfish/bin.

Stockfish is GPLv3 software (https://github.com/official-stockfish/Stockfish).
The binary is downloaded unmodified from the official GitHub release; its license
(COPYING.txt) and AUTHORS are kept next to it in resources/stockfish/.

Usage:
  python scripts/fetch_stockfish.py                 # binary for this machine
  python scripts/fetch_stockfish.py --platform windows
  python scripts/fetch_stockfish.py --platform windows --variant sse41-popcnt
"""

from __future__ import annotations

import argparse
import io
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE = "sf_18"
BASE = f"https://github.com/official-stockfish/Stockfish/releases/download/{RELEASE}"
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "resources" / "stockfish" / "bin"


def asset(plat: str, variant: str) -> tuple[str, str]:
    if plat == "windows":
        return f"stockfish-windows-x86-64-{variant}.zip", f"stockfish-windows-x86-64-{variant}.exe"
    if plat == "linux":
        return f"stockfish-ubuntu-x86-64-{variant}.tar", f"stockfish-linux-x86-64-{variant}"
    raise SystemExit(f"Unsupported platform: {plat}")


def download(url: str) -> bytes:
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 - fixed https URL
        return r.read()


def extract(data: bytes, archive: str) -> bytes:
    if archive.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".exe")]
            if not names:
                raise SystemExit("No executable in the archive")
            return z.read(names[0])
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        members = [m for m in t.getmembers() if m.isfile() and Path(m.name).name.startswith("stockfish-") and "." not in Path(m.name).name]
        if not members:
            raise SystemExit("No executable in the archive")
        f = t.extractfile(members[0])
        assert f is not None
        return f.read()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--platform", choices=["windows", "linux"], default="windows" if sys.platform == "win32" else "linux")
    ap.add_argument("--variant", default="avx2", help="avx2 (default), sse41-popcnt, bmi2, x86-64 ...")
    args = ap.parse_args()
    if platform.machine().lower() not in {"x86_64", "amd64"} and args.platform != "windows":
        raise SystemExit("Only x86-64 builds are fetched automatically; install Stockfish and set STOCKFISH_PATH.")
    archive, target = asset(args.platform, args.variant)
    binary = extract(download(f"{BASE}/{archive}"), archive)
    DEST.mkdir(parents=True, exist_ok=True)
    out = DEST / target
    out.write_bytes(binary)
    out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Saved {out} ({len(binary) // 1024} KiB)")
    # Make sure the license travels with the binary.
    for name in ("COPYING.txt", "AUTHORS.txt"):
        if not (DEST.parent / name).exists():
            shutil.copyfile(ROOT / "resources" / "stockfish" / name, DEST.parent / name)


if __name__ == "__main__":
    main()
