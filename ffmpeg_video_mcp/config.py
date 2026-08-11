from __future__ import annotations

import os
from pathlib import Path

from .runtime import PACKAGE_ROOT, resolve_runtime


def output_dir() -> Path:
    raw = os.environ.get("FFMPEG_OUTPUT_DIR")
    if raw and raw.strip().startswith("{$") and raw.strip().endswith("}"):
        raw = None
    path = Path(raw).expanduser() if raw and raw.strip() else PACKAGE_ROOT / "output"
    path = path.resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def ffmpeg_path() -> str:
    return str(resolve_runtime().ffmpeg)


def ffprobe_path() -> str:
    return str(resolve_runtime().ffprobe)
