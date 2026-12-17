"""Local server for the packaged React client, API and live connections."""

import argparse
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent


def fingerprint() -> None:
    """启动前生成 GLB 指纹副本（幂等，13 MB 资产约耗时 < 0.2 s）。"""
    script = ROOT / "scripts" / "fingerprint.py"
    subprocess.run([sys.executable, str(script)], cwd=str(ROOT), check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop-on-eof", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not all(
        (Path(__file__).parent / f"dist/{app}/index.html").exists()
        for app in ["game", "admin"]
    ):
        raise SystemExit("Run npm run build to prepare the React frontend.")
    fingerprint()
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            if args.no_browser:
                raise
            sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        print(f"Breeze Bay  {url}    Ctrl+C to stop", flush=True)
        if not args.no_browser:
            threading.Timer(1, webbrowser.open, args=[url]).start()
        config = uvicorn.Config("backend.app:app", ws_max_size=4096)
        server = uvicorn.Server(config)
        if args.stop_on_eof:

            def shutdown():
                sys.stdin.buffer.read()
                server.should_exit = True

            threading.Thread(target=shutdown, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
