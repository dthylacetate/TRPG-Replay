#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay Studio — Native Desktop App Launcher (pywebview + Edge WebView2)."""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = REPO_ROOT / "bin"
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
os.environ["PATH"] = f"{BIN_DIR}{os.pathsep}{REPLAY_APP_DIR}{os.pathsep}{os.environ.get('PATH', '')}"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _pick_free_port(preferred: int = 9890) -> int:
    for port in (preferred, *range(9891, 9910)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_server(port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


def main() -> None:
    import uvicorn
    import webview
    from studio_server.app import app as fastapi_app

    port = _pick_free_port(int(os.environ.get("TRPG_STUDIO_PORT", "9890")))

    server_config = uvicorn.Config(
        fastapi_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(server_config)

    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    if not _wait_for_server(port, timeout=12.0):
        print("[TRPG-Replay Studio] Backend failed to start within timeout.", file=sys.stderr)
        sys.exit(1)

    url = f"http://127.0.0.1:{port}/"
    window = webview.create_window(
        title="TRPG-Replay Studio",
        url=url,
        width=1480,
        height=900,
        min_size=(1080, 680),
        background_color="#181818",
        text_select=True,
    )

    try:
        webview.start(debug=False)
    finally:
        server.should_exit = True


if __name__ == "__main__":
    main()
