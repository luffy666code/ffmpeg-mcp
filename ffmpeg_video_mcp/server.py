from __future__ import annotations

import asyncio
import json
import sys
import traceback
from typing import Any

from . import __version__
from .tools import call_tool, tool_definitions

DEFAULT_PROTOCOL = "2024-11-05"


def _send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _result(req_id: Any, result: Any) -> None:
    _send({"jsonrpc": "2.0", "id": req_id, "result": result})


def _error(req_id: Any, code: int, message: str, data: Any = None) -> None:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    _send({"jsonrpc": "2.0", "id": req_id, "error": err})


async def _handle(msg: dict[str, Any]) -> None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if req_id is None:
        return

    if method == "initialize":
        requested = params.get("protocolVersion")
        # Maximum compatibility with legacy MCP clients: this server only uses
        # stable tools semantics, so echo the client-requested legacy protocol
        # version instead of forcing a newer revision that could make the client disconnect.
        protocol = requested if isinstance(requested, str) and requested else DEFAULT_PROTOCOL
        _result(req_id, {
            "protocolVersion": protocol,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {
                "name": "ffmpeg-video-mcp",
                "version": __version__,
            },
        })
        return

    if method == "ping":
        _result(req_id, {})
        return

    if method == "tools/list":
        _result(req_id, {"tools": tool_definitions()})
        return

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            _error(req_id, -32602, "Invalid params")
            return
        try:
            value = await call_tool(name, args)
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
            _result(req_id, {"content": [{"type": "text", "text": text}], "isError": False})
        except KeyError as exc:
            _error(req_id, -32601, str(exc))
        except Exception as exc:
            print(f"[ffmpeg-video-mcp] tool error: {exc}", file=sys.stderr, flush=True)
            _result(req_id, {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True})
        return

    _error(req_id, -32601, f"Method not found: {method}")


async def serve() -> None:
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if isinstance(msg, list):
                for item in msg:
                    if isinstance(item, dict):
                        await _handle(item)
            elif isinstance(msg, dict):
                await _handle(msg)
        except json.JSONDecodeError as exc:
            _error(None, -32700, "Parse error", str(exc))
        except Exception:
            traceback.print_exc(file=sys.stderr)


def main() -> None:
    asyncio.run(serve())
