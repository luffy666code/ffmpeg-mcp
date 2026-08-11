import os
import platform
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "mcp-startup.log"


def _log(message):
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(message.rstrip() + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    _log("=== ffmpeg-video-mcp start ===")
    _log("python=" + sys.version.replace("\n", " "))
    _log("executable=" + sys.executable)
    _log("cwd=" + os.getcwd())
    _log("platform=" + platform.platform())
    try:
        from ffmpeg_video_mcp.server import main
        _log("import=ok")
        main()
        _log("server=closed normally")
    except BaseException:
        text = traceback.format_exc()
        _log("FATAL:\n" + text)
        try:
            sys.stderr.write(text)
            sys.stderr.flush()
        except Exception:
            pass
        raise
