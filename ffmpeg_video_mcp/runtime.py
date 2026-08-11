from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


def _application_root() -> Path:
    """Return the directory that contains the deployed MCP executable/source.

    PyInstaller --onefile extracts Python modules into a temporary directory,
    so __file__ is not the package directory at runtime.  For frozen builds we
    deliberately resolve resources next to sys.executable instead.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


PACKAGE_ROOT = _application_root()


@dataclass(frozen=True)
class RuntimePaths:
    ffmpeg: Path
    ffprobe: Path
    source: str
    platform_key: str


def _platform_key() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if machine in {"amd64", "x86_64"}:
        arch = "x64"
    else:
        arch = machine
    if system == "windows" and arch == "x64":
        return "windows-x64"
    if system == "linux" and arch == "x64":
        return "linux-x64"
    return f"{system}-{arch}"


def _is_usable(path: Optional[str | Path]) -> bool:
    if not path:
        return False
    p = Path(path).expanduser()
    return p.exists() and p.is_file()


def _ensure_executable(path: Path) -> None:
    if platform.system() != "Windows" and path.exists():
        try:
            path.chmod(path.stat().st_mode | 0o111)
        except OSError:
            pass


def resolve_runtime() -> RuntimePaths:
    key = _platform_key()

    # 1. Explicit paths always win.
    env_ffmpeg = os.environ.get("FFMPEG_PATH")
    env_ffprobe = os.environ.get("FFPROBE_PATH")
    if _is_usable(env_ffmpeg) and _is_usable(env_ffprobe):
        ffmpeg = Path(env_ffmpeg).expanduser().resolve()
        ffprobe = Path(env_ffprobe).expanduser().resolve()
        _ensure_executable(ffmpeg)
        _ensure_executable(ffprobe)
        return RuntimePaths(ffmpeg, ffprobe, "environment", key)

    # 2. Portable runtime bundled next to ffmpegwin.exe / ffmpeglinux.
    runtime_dir = PACKAGE_ROOT / "run" / key
    if key == "windows-x64":
        bundled_ffmpeg = runtime_dir / "ffmpeg.exe"
        bundled_ffprobe = runtime_dir / "ffprobe.exe"
    else:
        bundled_ffmpeg = runtime_dir / "ffmpeg"
        bundled_ffprobe = runtime_dir / "ffprobe"

    if bundled_ffmpeg.is_file() and bundled_ffprobe.is_file():
        _ensure_executable(bundled_ffmpeg)
        _ensure_executable(bundled_ffprobe)
        return RuntimePaths(bundled_ffmpeg, bundled_ffprobe, "bundled", key)

    # 3. Last fallback: system PATH.
    system_ffmpeg = shutil.which("ffmpeg")
    system_ffprobe = shutil.which("ffprobe")
    if system_ffmpeg and system_ffprobe:
        return RuntimePaths(Path(system_ffmpeg), Path(system_ffprobe), "system-path", key)

    raise RuntimeError(
        "FFmpeg runtime not found. Set FFMPEG_PATH/FFPROBE_PATH, "
        f"or bundle binaries under run/{key}/, or install ffmpeg/ffprobe in PATH."
    )


def runtime_status() -> dict:
    key = _platform_key()
    try:
        rt = resolve_runtime()
        ffmpeg_version = subprocess.run(
            [str(rt.ffmpeg), "-version"], capture_output=True, text=True, timeout=10
        ).stdout.splitlines()
        ffprobe_version = subprocess.run(
            [str(rt.ffprobe), "-version"], capture_output=True, text=True, timeout=10
        ).stdout.splitlines()
        return {
            "ok": True,
            "platform": key,
            "source": rt.source,
            "package_root": str(PACKAGE_ROOT),
            "ffmpeg": str(rt.ffmpeg),
            "ffprobe": str(rt.ffprobe),
            "ffmpeg_version": ffmpeg_version[0] if ffmpeg_version else "unknown",
            "ffprobe_version": ffprobe_version[0] if ffprobe_version else "unknown",
        }
    except Exception as exc:
        return {"ok": False, "platform": key, "package_root": str(PACKAGE_ROOT), "error": str(exc)}