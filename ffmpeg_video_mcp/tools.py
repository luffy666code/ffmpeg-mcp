from __future__ import annotations

import asyncio
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

from .config import ffmpeg_path, ffprobe_path, output_dir
from .process import run_process
from .runtime import runtime_status

MEDIA_EXTS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".m4v", ".ts", ".mts", ".m2ts",
    ".mp3", ".aac", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".wma",
}


def _input_file(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"File not found: {value}")
    if not path.is_file():
        raise ValueError(f"Not a file: {value}")
    return path


def _output_path(input_path: Path, suffix: str, output_path: Optional[str] = None, ext: Optional[str] = None) -> Path:
    if output_path:
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        return out
    extension = ext if ext is not None else input_path.suffix
    return output_dir() / f"{input_path.stem}{suffix}{extension}"


async def get_info(file_path: str) -> dict[str, Any]:
    path = _input_file(file_path)
    cmd = [
        ffprobe_path(), "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)
    ]
    stdout, _ = await run_process(cmd, timeout=60)
    data = json.loads(stdout)
    streams = []
    for stream in data.get("streams", []):
        item: dict[str, Any] = {
            "index": stream.get("index"), "codec_type": stream.get("codec_type"), "codec_name": stream.get("codec_name")
        }
        if stream.get("codec_type") == "video":
            item.update(width=stream.get("width"), height=stream.get("height"), fps=stream.get("r_frame_rate"), pix_fmt=stream.get("pix_fmt"))
        elif stream.get("codec_type") == "audio":
            item.update(sample_rate=stream.get("sample_rate"), channels=stream.get("channels"), bit_rate=stream.get("bit_rate"))
        streams.append(item)
    fmt = data.get("format", {})
    return {
        "file": str(path),
        "format": {
            "format_name": fmt.get("format_name"), "duration": fmt.get("duration"), "size": fmt.get("size"), "bit_rate": fmt.get("bit_rate")
        },
        "streams": streams,
    }


async def convert(file_path: str, output_format: str, scale: Optional[str] = None, video_codec: Optional[str] = None,
                  audio_codec: Optional[str] = None, output_path: Optional[str] = None) -> str:
    path = _input_file(file_path)
    fmt = output_format.lower().lstrip(".")
    if not fmt or any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789" for ch in fmt):
        raise ValueError("Invalid output_format")
    out = _output_path(path, "_converted", output_path, f".{fmt}")
    cmd = [ffmpeg_path(), "-i", str(path), "-y"]
    if scale:
        cmd += ["-vf", f"scale={scale}"]
    if video_codec:
        cmd += ["-c:v", video_codec]
    if audio_codec:
        cmd += ["-c:a", audio_codec]
    cmd.append(str(out))
    await run_process(cmd)
    return f"Converted successfully: {out}"


async def compress(file_path: str, quality: str = "medium", scale: Optional[str] = None,
                   preset: str = "medium", output_path: Optional[str] = None) -> str:
    path = _input_file(file_path)
    crf_map = {"low": 28, "medium": 23, "high": 18}
    if quality not in crf_map:
        raise ValueError("quality must be low, medium, or high")
    allowed_presets = {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"}
    if preset not in allowed_presets:
        raise ValueError("Invalid preset")
    out = _output_path(path, "_compressed", output_path, ".mp4")
    cmd = [ffmpeg_path(), "-i", str(path), "-y", "-c:v", "libx264", "-crf", str(crf_map[quality]),
           "-preset", preset, "-c:a", "aac", "-b:a", "128k"]
    if scale:
        cmd += ["-vf", f"scale={scale}"]
    cmd.append(str(out))
    await run_process(cmd)
    original = path.stat().st_size
    final = out.stat().st_size
    reduction = (1 - final / original) * 100 if original else 0
    return f"Compressed successfully: {out}\nOriginal: {original/1048576:.2f} MB\nCompressed: {final/1048576:.2f} MB\nReduction: {reduction:.1f}%"


async def trim(file_path: str, start_time: str, end_time: Optional[str] = None, duration: Optional[str] = None,
               output_path: Optional[str] = None, reencode: bool = False) -> str:
    if bool(end_time) == bool(duration):
        raise ValueError("Specify exactly one of end_time or duration")
    path = _input_file(file_path)
    out = _output_path(path, "_trimmed", output_path)
    cmd = [ffmpeg_path(), "-ss", str(start_time), "-i", str(path)]
    if end_time:
        cmd += ["-to", str(end_time)]
    else:
        cmd += ["-t", str(duration)]
    if reencode:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac"]
    else:
        cmd += ["-c", "copy"]
    cmd += ["-y", str(out)]
    await run_process(cmd)
    return f"Trimmed successfully: {out}"


async def extract_audio(file_path: str, audio_format: str = "mp3", bitrate: Optional[str] = None,
                        output_path: Optional[str] = None) -> str:
    path = _input_file(file_path)
    codec_map = {"mp3": "libmp3lame", "aac": "aac", "wav": "pcm_s16le", "flac": "flac", "ogg": "libvorbis", "opus": "libopus"}
    if audio_format not in codec_map:
        raise ValueError(f"audio_format must be one of: {', '.join(codec_map)}")
    out = _output_path(path, "_audio", output_path, f".{audio_format}")
    cmd = [ffmpeg_path(), "-i", str(path), "-vn", "-y", "-c:a", codec_map[audio_format]]
    if bitrate:
        cmd += ["-b:a", bitrate]
    cmd.append(str(out))
    await run_process(cmd)
    return f"Audio extracted successfully: {out}"


async def extract_frames(file_path: str, interval: Optional[float] = None, count: Optional[int] = None,
                         image_format: str = "jpg", output_folder: Optional[str] = None) -> str:
    if bool(interval) == bool(count):
        raise ValueError("Specify exactly one of interval or count")
    if image_format not in {"jpg", "png", "bmp", "webp"}:
        raise ValueError("image_format must be jpg, png, bmp, or webp")
    path = _input_file(file_path)
    out_dir = Path(output_folder).expanduser().resolve() if output_folder else output_dir() / f"{path.stem}_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_path(), "-i", str(path), "-y"]
    if interval:
        if interval <= 0:
            raise ValueError("interval must be > 0")
        cmd += ["-vf", f"fps=1/{interval}"]
    else:
        info = await get_info(str(path))
        duration = float(info["format"].get("duration") or 0)
        if duration <= 0 or not count or count <= 0:
            raise ValueError("Unable to determine duration or invalid count")
        cmd += ["-vf", f"fps={count/duration}", "-frames:v", str(count)]
    cmd.append(str(out_dir / f"frame_%04d.{image_format}"))
    await run_process(cmd)
    found = len(list(out_dir.glob(f"*.{image_format}")))
    return f"Extracted {found} frames to: {out_dir}"


def _subtitle_escape(path: Path) -> str:
    value = str(path).replace("\\", "/")
    value = value.replace(":", "\\:").replace("'", "\\'")
    return value


async def add_subtitles(file_path: str, subtitle_path: str, style: str = "outline", font_size: int = 24,
                        output_path: Optional[str] = None) -> str:
    video = _input_file(file_path)
    sub = _input_file(subtitle_path)
    styles = {
        "outline": "Outline=2,OutlineColour=&H00000000,BorderStyle=1,Shadow=1",
        "shadow": "Outline=1,OutlineColour=&H00000000,BorderStyle=1,Shadow=3",
        "background": "BorderStyle=3,BackColour=&H80000000,Outline=0,Shadow=0",
        "glow": "Outline=3,OutlineColour=&H40000000,BorderStyle=1,Shadow=0",
    }
    if style not in styles:
        raise ValueError("style must be outline, shadow, background, or glow")
    out = _output_path(video, "_subtitled", output_path)
    force = f"FontSize={int(font_size)},FontName=Arial,PrimaryColour=&H00FFFFFF,Alignment=2,MarginV=30,{styles[style]}"
    filt = f"subtitles='{_subtitle_escape(sub)}':force_style='{force}'"
    cmd = [ffmpeg_path(), "-i", str(video), "-vf", filt, "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-c:a", "copy", "-y", str(out)]
    await run_process(cmd)
    return f"Subtitles added successfully: {out}"


async def scale_video(file_path: str, width: int, height: int, output_path: Optional[str] = None) -> str:
    path = _input_file(file_path)
    if width == 0 or height == 0:
        raise ValueError("width/height cannot be 0; use -1 or -2 for automatic aspect handling")
    out = _output_path(path, "_scaled", output_path)
    cmd = [ffmpeg_path(), "-i", str(path), "-vf", f"scale={width}:{height}", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-c:a", "copy", "-y", str(out)]
    await run_process(cmd)
    return f"Scaled successfully: {out}"


async def overlay_video(background_video: str, overlay_video_path: str, position: str = "bottom-right", dx: int = 20, dy: int = 20,
                        output_path: Optional[str] = None) -> str:
    bg = _input_file(background_video)
    ov = _input_file(overlay_video_path)
    positions = {
        "top-left": f"{dx}:{dy}",
        "top-right": f"W-w-{dx}:{dy}",
        "bottom-left": f"{dx}:H-h-{dy}",
        "bottom-right": f"W-w-{dx}:H-h-{dy}",
        "center": "(W-w)/2:(H-h)/2",
    }
    if position not in positions:
        raise ValueError(f"position must be one of: {', '.join(positions)}")
    out = _output_path(bg, "_overlay", output_path, ".mp4")
    cmd = [ffmpeg_path(), "-i", str(bg), "-i", str(ov), "-filter_complex", f"[0:v][1:v]overlay={positions[position]}:shortest=1",
           "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-c:a", "aac", "-y", str(out)]
    await run_process(cmd)
    return f"Overlay created successfully: {out}"


async def find_media(directory: str, name: Optional[str] = None, recursive: bool = True, limit: int = 100) -> list[str]:
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Directory not found: {directory}")
    pattern_iter = root.rglob("*") if recursive else root.glob("*")
    needle = name.lower() if name else None
    found: list[str] = []
    for path in pattern_iter:
        if not path.is_file() or path.suffix.lower() not in MEDIA_EXTS:
            continue
        if needle and needle not in path.name.lower() and needle not in path.stem.lower():
            continue
        found.append(str(path))
        if len(found) >= max(1, min(int(limit), 1000)):
            break
    return found


def _parse_fps(value: str | None) -> float:
    if not value or value in {"0/0", "N/A"}:
        return 30.0
    if "/" in value:
        a, b = value.split("/", 1)
        try:
            return float(a) / float(b)
        except (ValueError, ZeroDivisionError):
            return 30.0
    try:
        return float(value)
    except ValueError:
        return 30.0


async def _probe_profile(path: Path) -> dict[str, Any]:
    cmd = [ffprobe_path(), "-v", "error", "-print_format", "json", "-show_streams", str(path)]
    out, _ = await run_process(cmd, timeout=60)
    data = json.loads(out)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not video:
        raise ValueError(f"No video stream: {path}")
    return {
        "width": int(video.get("width") or 1280),
        "height": int(video.get("height") or 720),
        "fps": _parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")),
        "video_codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "sample_rate": audio.get("sample_rate") if audio else None,
        "channels": audio.get("channels") if audio else None,
    }


async def _concat_copy(paths: list[Path], out: Path) -> None:
    fd, list_name = tempfile.mkstemp(prefix="ffmpeg_concat_", suffix=".txt")
    os.close(fd)
    Path(list_name).unlink(missing_ok=True)
    concat_file = Path(list_name)
    try:
        with concat_file.open("w", encoding="utf-8") as f:
            for p in paths:
                escaped = str(p).replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")
        await run_process([ffmpeg_path(), "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", "-y", str(out)])
    finally:
        concat_file.unlink(missing_ok=True)


async def merge(file_paths: list[str], output_path: Optional[str] = None, mode: str = "auto") -> str:
    if len(file_paths) < 2:
        raise ValueError("Need at least 2 files")
    if mode not in {"auto", "copy", "reencode"}:
        raise ValueError("mode must be auto, copy, or reencode")
    paths = [_input_file(x) for x in file_paths]
    out = Path(output_path).expanduser().resolve() if output_path else output_dir() / f"{paths[0].stem}_merged.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    profiles = [await _probe_profile(p) for p in paths]
    first = profiles[0]
    compatible = all(
        p["width"] == first["width"]
        and p["height"] == first["height"]
        and abs(p["fps"] - first["fps"]) < 0.01
        and p["video_codec"] == first["video_codec"]
        and p["pix_fmt"] == first["pix_fmt"]
        and p["has_audio"] == first["has_audio"]
        and p["audio_codec"] == first["audio_codec"]
        and p["sample_rate"] == first["sample_rate"]
        and p["channels"] == first["channels"]
        for p in profiles[1:]
    )
    if mode == "copy" or (mode == "auto" and compatible):
        try:
            await _concat_copy(paths, out)
            return f"Merged {len(paths)} files successfully (stream-copy): {out}"
        except Exception:
            if mode == "copy":
                raise
            out.unlink(missing_ok=True)

    profile = first
    width, height = profile["width"], profile["height"]
    fps = max(1.0, min(profile["fps"], 120.0))
    normalized: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="ffmpeg_mcp_merge_") as td:
        temp_dir = Path(td)
        for i, path in enumerate(paths):
            p = profiles[i]
            normalized_path = temp_dir / f"part_{i:04d}.mp4"
            vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.6f}"
            if p["has_audio"]:
                cmd = [ffmpeg_path(), "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-vf", vf,
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-y", str(normalized_path)]
            else:
                cmd = [ffmpeg_path(), "-i", str(path), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0", "-vf", vf,
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-shortest", "-y", str(normalized_path)]
            await run_process(cmd)
            normalized.append(normalized_path)
        await _concat_copy(normalized, out)
    return f"Merged {len(paths)} files successfully (normalized re-encode): {out}"


async def thumbnail(file_path: str, time: str = "00:00:01", width: Optional[int] = None,
                    output_path: Optional[str] = None) -> str:
    path = _input_file(file_path)
    out = _output_path(path, "_thumbnail", output_path, ".jpg")
    cmd = [ffmpeg_path(), "-ss", time, "-i", str(path), "-frames:v", "1"]
    if width:
        cmd += ["-vf", f"scale={int(width)}:-2"]
    cmd += ["-q:v", "2", "-y", str(out)]
    await run_process(cmd, timeout=120)
    return f"Thumbnail created successfully: {out}"


TOOLS: dict[str, tuple[Any, dict[str, Any]]] = {}


def _register(name: str, fn: Any, description: str, properties: dict[str, Any], required: list[str] | None = None) -> None:
    TOOLS[name] = (fn, {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False},
    })


_register("ffmpeg_runtime_status", lambda: runtime_status(), "Check which FFmpeg/FFprobe runtime is active and verify versions.", {})
_register("ffmpeg_find_media", find_media, "Find video/audio files under a directory, optionally filtering by file name.", {
    "directory": {"type": "string"}, "name": {"type": "string"}, "recursive": {"type": "boolean", "default": True}, "limit": {"type": "integer", "default": 100, "minimum": 1, "maximum": 1000}
}, ["directory"])
_register("ffmpeg_get_info", get_info, "Get media metadata including duration, streams, codecs, resolution and bitrate.", {"file_path": {"type": "string"}}, ["file_path"])
_register("ffmpeg_convert", convert, "Convert video/audio format with optional scale and codec selection.", {
    "file_path": {"type": "string"}, "output_format": {"type": "string"}, "scale": {"type": "string"}, "video_codec": {"type": "string"}, "audio_codec": {"type": "string"}, "output_path": {"type": "string"}
}, ["file_path", "output_format"])
_register("ffmpeg_compress", compress, "Compress a video using H.264 CRF presets.", {
    "file_path": {"type": "string"}, "quality": {"type": "string", "enum": ["low", "medium", "high"], "default": "medium"}, "scale": {"type": "string"}, "preset": {"type": "string", "default": "medium"}, "output_path": {"type": "string"}
}, ["file_path"])
_register("ffmpeg_trim", trim, "Trim a video by start + end or duration. Stream-copy by default; reencode for frame-accurate output.", {
    "file_path": {"type": "string"}, "start_time": {"type": "string"}, "end_time": {"type": "string"}, "duration": {"type": "string"}, "output_path": {"type": "string"}, "reencode": {"type": "boolean", "default": False}
}, ["file_path", "start_time"])
_register("ffmpeg_merge", merge, "Merge videos. auto first tries fast stream-copy and falls back to normalized H.264/AAC re-encode.", {
    "file_paths": {"type": "array", "items": {"type": "string"}, "minItems": 2}, "output_path": {"type": "string"}, "mode": {"type": "string", "enum": ["auto", "copy", "reencode"], "default": "auto"}
}, ["file_paths"])
_register("ffmpeg_extract_audio", extract_audio, "Extract audio to MP3, AAC, WAV, FLAC, OGG or Opus.", {
    "file_path": {"type": "string"}, "audio_format": {"type": "string", "enum": ["mp3", "aac", "wav", "flac", "ogg", "opus"], "default": "mp3"}, "bitrate": {"type": "string"}, "output_path": {"type": "string"}
}, ["file_path"])
_register("ffmpeg_extract_frames", extract_frames, "Extract frames at a time interval or as an approximate even count.", {
    "file_path": {"type": "string"}, "interval": {"type": "number", "exclusiveMinimum": 0}, "count": {"type": "integer", "minimum": 1}, "image_format": {"type": "string", "enum": ["jpg", "png", "bmp", "webp"], "default": "jpg"}, "output_folder": {"type": "string"}
}, ["file_path"])
_register("ffmpeg_add_subtitles", add_subtitles, "Burn SRT/ASS/VTT subtitles into video.", {
    "file_path": {"type": "string"}, "subtitle_path": {"type": "string"}, "style": {"type": "string", "enum": ["outline", "shadow", "background", "glow"], "default": "outline"}, "font_size": {"type": "integer", "default": 24, "minimum": 8, "maximum": 120}, "output_path": {"type": "string"}
}, ["file_path", "subtitle_path"])
_register("ffmpeg_scale", scale_video, "Resize video. Use -2 for one dimension to preserve aspect ratio.", {
    "file_path": {"type": "string"}, "width": {"type": "integer"}, "height": {"type": "integer"}, "output_path": {"type": "string"}
}, ["file_path", "width", "height"])
_register("ffmpeg_overlay", overlay_video, "Overlay a foreground video on a background video at a named position.", {
    "background_video": {"type": "string"}, "overlay_video_path": {"type": "string"}, "position": {"type": "string", "enum": ["top-left", "top-right", "bottom-left", "bottom-right", "center"], "default": "bottom-right"}, "dx": {"type": "integer", "default": 20}, "dy": {"type": "integer", "default": 20}, "output_path": {"type": "string"}
}, ["background_video", "overlay_video_path"])
_register("ffmpeg_thumbnail", thumbnail, "Create a JPEG thumbnail from a video at a specified timestamp.", {
    "file_path": {"type": "string"}, "time": {"type": "string", "default": "00:00:01"}, "width": {"type": "integer", "minimum": 1}, "output_path": {"type": "string"}
}, ["file_path"])


async def call_tool(name: str, arguments: dict[str, Any]) -> Any:
    if name not in TOOLS:
        raise KeyError(f"Unknown tool: {name}")
    fn = TOOLS[name][0]
    result = fn(**arguments)
    if asyncio.iscoroutine(result):
        return await result
    return result


def tool_definitions() -> list[dict[str, Any]]:
    return [TOOLS[name][1] for name in sorted(TOOLS)]
