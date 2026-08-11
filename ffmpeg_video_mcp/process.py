from __future__ import annotations

import asyncio
from typing import Sequence


async def run_process(cmd: Sequence[str], timeout: int = 1800) -> tuple[str, str]:
    proc = await asyncio.create_subprocess_exec(
        *[str(x) for x in cmd],
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise RuntimeError(f"Command timed out after {timeout}s")
    out = stdout.decode("utf-8", errors="replace")
    err = stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        tail = err[-12000:] if err else out[-12000:]
        raise RuntimeError(f"FFmpeg command failed (code {proc.returncode}):\n{tail}")
    return out, err
