from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def send(proc, obj):
    proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def main():
    proc = subprocess.Popen([sys.executable, str(ROOT / "__main__.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        init = send(proc, {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"self-test","version":"1"}}})
        tools = send(proc, {"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}})
        status = send(proc, {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"ffmpeg_runtime_status","arguments":{}}})
        print("initialize:", init.get("result", {}).get("serverInfo"))
        print("tool_count:", len(tools.get("result", {}).get("tools", [])))
        print("runtime_status:", status.get("result", {}).get("content", [{}])[0].get("text"))
        return 0
    finally:
        proc.terminate()

if __name__ == "__main__":
    raise SystemExit(main())
