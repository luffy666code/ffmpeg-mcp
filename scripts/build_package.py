from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

RELEASE_API = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest"
WIN_NAME = "ffmpeg-master-latest-win64-gpl.zip"
LINUX_NAME = "ffmpeg-master-latest-linux64-gpl.tar.xz"
SUM_NAME = "checksums.sha256"


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "ffmpeg-video-mcp-packager/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url: str, dst: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "ffmpeg-video-mcp-packager/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, dst.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"    {dst.name}: {done * 100 / total:5.1f}%", end="\r", flush=True)
        if total:
            print(f"    {dst.name}: 100.0%")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_checksums(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw in text.splitlines():
        parts = raw.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            result[parts[-1].lstrip("*")] = parts[0].lower()
    return result


def extract_zip_binary(archive: Path, target_dir: Path, names: tuple[str, ...]) -> None:
    with zipfile.ZipFile(archive) as z:
        entries = z.namelist()
        for name in names:
            candidates = [x for x in entries if Path(x).name.lower() == name.lower()]
            if not candidates:
                raise RuntimeError(f"{name} not found in {archive.name}")
            with z.open(candidates[0]) as src, (target_dir / name).open("wb") as dst:
                shutil.copyfileobj(src, dst)


def extract_tar_binary(archive: Path, target_dir: Path, names: tuple[str, ...]) -> None:
    with tarfile.open(archive, "r:xz") as t:
        members = t.getmembers()
        for name in names:
            candidates = [m for m in members if Path(m.name).name == name and m.isfile()]
            if not candidates:
                raise RuntimeError(f"{name} not found in {archive.name}")
            src = t.extractfile(candidates[0])
            if src is None:
                raise RuntimeError(f"Could not extract {name}")
            out = target_dir / name
            with src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def copy_project(root: Path, stage: Path) -> None:
    for filename in ("__main__.py", "ffmpeg-video-mcp.md", "README.md", "self_test.py"):
        shutil.copy2(root / filename, stage / filename)
    shutil.copytree(root / "ffmpeg_video_mcp", stage / "ffmpeg_video_mcp", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(root / "licenses", stage / "licenses")
    (stage / "run" / "windows-x64").mkdir(parents=True)
    (stage / "run" / "linux-x64").mkdir(parents=True)


def make_zip(stage: Path, out_zip: Path) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as z:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(stage).as_posix())


def main() -> int:
    ap = argparse.ArgumentParser(description="Build portable FFmpeg Video MCP ZIP")
    ap.add_argument("--no-runtime", action="store_true", help="Build source-only ZIP for protocol testing")
    ap.add_argument("--output", help="Output zip path")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent.parent
    out_zip = Path(args.output).resolve() if args.output else root / "dist" / ("ffmpeg-video-mcp-source.zip" if args.no_runtime else "ffmpeg-video-mcp.zip")

    with tempfile.TemporaryDirectory(prefix="ffmpeg-video-mcp-stage-") as td:
        stage = Path(td)
        copy_project(root, stage)

        manifest = {
            "package": "ffmpeg-video-mcp",
            "version": "1.0.0",
            "built_at_utc": datetime.now(timezone.utc).isoformat(),
            "runtime_resolution": ["environment", "bundled", "system-path"],
            "targets": ["windows-x64", "linux-x64"],
            "ffmpeg_source": "BtbN/FFmpeg-Builds",
            "runtime_included": not args.no_runtime,
        }

        if not args.no_runtime:
            print("[1/5] Resolving latest BtbN release...")
            release = fetch_json(RELEASE_API)
            assets = {a["name"]: a for a in release.get("assets", [])}
            missing = [n for n in (WIN_NAME, LINUX_NAME, SUM_NAME) if n not in assets]
            if missing:
                raise RuntimeError(f"Release missing assets: {missing}")
            manifest["release_name"] = release.get("name")
            manifest["release_published_at"] = release.get("published_at")

            with tempfile.TemporaryDirectory(prefix="ffmpeg-video-mcp-download-") as dd:
                dl = Path(dd)
                paths = {name: dl / name for name in (WIN_NAME, LINUX_NAME, SUM_NAME)}
                print("[2/5] Downloading Windows/Linux FFmpeg runtimes...")
                for name, path in paths.items():
                    print(f"  - {name}")
                    download(assets[name]["browser_download_url"], path)

                print("[3/5] Verifying SHA-256...")
                sums = parse_checksums(paths[SUM_NAME].read_text(encoding="utf-8", errors="replace"))
                for name in (WIN_NAME, LINUX_NAME):
                    expected = sums.get(name)
                    actual = sha256(paths[name])
                    api_digest = str(assets[name].get("digest") or "")
                    if expected and actual != expected:
                        raise RuntimeError(f"Checksum mismatch for {name}: {actual} != {expected}")
                    if api_digest.startswith("sha256:") and actual != api_digest.split(":", 1)[1].lower():
                        raise RuntimeError(f"GitHub digest mismatch for {name}")
                    manifest.setdefault("archives", {})[name] = {"sha256": actual, "size": paths[name].stat().st_size}
                print("  Checksums OK")

                print("[4/5] Extracting ffmpeg + ffprobe only...")
                extract_zip_binary(paths[WIN_NAME], stage / "run" / "windows-x64", ("ffmpeg.exe", "ffprobe.exe"))
                extract_tar_binary(paths[LINUX_NAME], stage / "run" / "linux-x64", ("ffmpeg", "ffprobe"))

        (stage / "runtime-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[5/5] Creating portable ZIP..." if not args.no_runtime else "[1/1] Creating source-only ZIP...")
        make_zip(stage, out_zip)

    print(f"[OK] {out_zip}")
    print(f"     {out_zip.stat().st_size / 1024 / 1024:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
