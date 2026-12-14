#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay Studio — Native Desktop App Launcher (pywebview + Edge WebView2)."""

from __future__ import annotations

import faulthandler
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = REPO_ROOT / "bin"
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
CACHE_DIR = REPO_ROOT / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
try:
    _CRASH_FP = open(CACHE_DIR / "crash.log", "a", encoding="utf-8")
    faulthandler.enable(file=_CRASH_FP, all_threads=True)
except Exception:
    pass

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


class DesktopAPI:
    """Native OS file/folder dialogs exposed to the frontend via window.pywebview.api."""

    def __init__(self) -> None:
        self._window = None
        self._dialog_lock = threading.Lock()

    def bind(self, window) -> None:
        self._window = window

    def _default_dir(self, start_dir: Optional[str] = None) -> str:
        if start_dir:
            p = Path(start_dir).expanduser()
            if p.is_file():
                p = p.parent
            if p.is_dir():
                return str(p)
        sample = REPO_ROOT / "sample_project"
        return str(sample if sample.is_dir() else REPO_ROOT)

    def open_project(self, start_dir: Optional[str] = None) -> Optional[str]:
        import webview
        from studio_server.log_hub import log_hub

        if not self._window or not self._dialog_lock.acquire(blocking=False):
            return None
        try:
            res = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=self._default_dir(start_dir),
                allow_multiple=False,
                file_types=("回声工坊工程 (*.rgpj)", "所有文件 (*.*)"),
            )
            return str(res[0]) if res else None
        except Exception as exc:
            log_hub.emit(f"打开工程对话框异常: {exc}", level="ERROR", source="Desktop")
            return None
        finally:
            self._dialog_lock.release()

    def save_project_as(self, default_name: str = "untitled.rgpj", start_dir: Optional[str] = None) -> Optional[str]:
        import webview
        from studio_server.log_hub import log_hub

        if not self._window or not self._dialog_lock.acquire(blocking=False):
            return None
        try:
            if not default_name.endswith(".rgpj"):
                default_name += ".rgpj"
            res = self._window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=self._default_dir(start_dir),
                save_filename=default_name,
                file_types=("回声工坊工程 (*.rgpj)", "所有文件 (*.*)"),
            )
            if not res:
                return None
            path_str = str(res[0] if isinstance(res, (list, tuple)) else res)
            if not path_str.lower().endswith(".rgpj"):
                path_str += ".rgpj"
            return path_str
        except Exception as exc:
            log_hub.emit(f"另存工程对话框异常: {exc}", level="ERROR", source="Desktop")
            return None
        finally:
            self._dialog_lock.release()

    def save_zip_as(self, default_name: str = "project_bundle.zip", start_dir: Optional[str] = None) -> Optional[str]:
        import webview
        from studio_server.log_hub import log_hub

        if not self._window or not self._dialog_lock.acquire(blocking=False):
            return None
        try:
            if not default_name.lower().endswith(".zip"):
                default_name += ".zip"
            res = self._window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=self._default_dir(start_dir),
                save_filename=default_name,
                file_types=("完整工程压缩包 (*.zip)", "所有文件 (*.*)"),
            )
            if not res:
                return None
            path_str = str(res[0] if isinstance(res, (list, tuple)) else res)
            if not path_str.lower().endswith(".zip"):
                path_str += ".zip"
            return path_str
        except Exception as exc:
            log_hub.emit(f"导出完整工程压缩包对话框异常: {exc}", level="ERROR", source="Desktop")
            return None
        finally:
            self._dialog_lock.release()

    def pick_folder(self, start_dir: Optional[str] = None) -> Optional[str]:
        import webview
        from studio_server.log_hub import log_hub

        if not self._window or not self._dialog_lock.acquire(blocking=False):
            return None
        try:
            res = self._window.create_file_dialog(
                webview.FOLDER_DIALOG,
                directory=self._default_dir(start_dir),
            )
            return str(res[0]) if res else None
        except Exception as exc:
            log_hub.emit(f"选择目录对话框异常: {exc}", level="ERROR", source="Desktop")
            return None
        finally:
            self._dialog_lock.release()

    def pick_files(
        self,
        kind: str = "all",
        allow_multiple: bool = True,
        start_dir: Optional[str] = None,
    ) -> List[str]:
        import webview
        from studio_server.log_hub import log_hub

        if not self._window or not self._dialog_lock.acquire(blocking=False):
            return []
        try:
            ft_map = {
                "scripts": ("回声工坊工程文件 (*.rgl;*.tsv;*.txt;*.csv)", "所有文件 (*.*)"),
                "image": ("图片素材 (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif)", "所有文件 (*.*)"),
                "audio": ("音频素材 (*.wav;*.mp3;*.ogg;*.flac)", "所有文件 (*.*)"),
                "font": ("字体文件 (*.ttf;*.otf;*.ttc)", "所有文件 (*.*)"),
                "media": (
                    "媒体素材 (*.png;*.jpg;*.jpeg;*.webp;*.wav;*.mp3;*.ogg;*.ttf;*.otf)",
                    "所有文件 (*.*)",
                ),
                "log": ("跑团记录 (*.txt;*.json;*.log)", "所有文件 (*.*)"),
                "all": ("所有文件 (*.*)",),
            }
            res = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=self._default_dir(start_dir),
                allow_multiple=allow_multiple,
                file_types=ft_map.get(kind, ft_map["all"]),
            )
            return [str(p) for p in res] if res else []
        except Exception as exc:
            log_hub.emit(f"选择文件对话框异常: {exc}", level="ERROR", source="Desktop")
            return []
        finally:
            self._dialog_lock.release()


def main() -> None:
    import uvicorn
    import webview
    from studio_server.app import app as fastapi_app
    from studio_server.render_client import render_client
    from studio_server.tts_manager import tts_manager

    port = _pick_free_port(int(os.environ.get("TRPG_STUDIO_PORT", "9890")))

    server_config = uvicorn.Config(
        fastapi_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(server_config)
    server.install_signal_handlers = lambda: None

    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    if not _wait_for_server(port, timeout=12.0):
        print("[TRPG-Replay Studio] Backend failed to start within timeout.", file=sys.stderr)
        sys.exit(1)

    # Automatically start local TTS backend inside unified IDE lifecycle (on-demand dynamic VRAM loading)
    tts_manager.ensure_started_async(auto_warmup=False)

    api = DesktopAPI()
    url = f"http://127.0.0.1:{port}/"
    window = webview.create_window(
        title="TRPG-Replay Studio",
        url=url,
        width=1500,
        height=920,
        min_size=(1120, 700),
        background_color="#181818",
        text_select=True,
        js_api=api,
    )
    api.bind(window)

    ico_path = REPO_ROOT / "studio_web" / "app_icon.ico"
    start_kwargs = {"debug": False}
    if ico_path.is_file():
        start_kwargs["icon"] = str(ico_path)

    try:
        webview.start(**start_kwargs)
    finally:
        render_client.stop()
        tts_manager.stop()
        server.should_exit = True


if __name__ == "__main__":
    main()
