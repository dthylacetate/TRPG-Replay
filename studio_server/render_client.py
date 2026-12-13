#!/usr/bin/env python
# coding: utf-8
"""Thread-safe subprocess client managing `studio_server/render_worker.py`.

Keeps all pygame initialization and offscreen rendering out of the pywebview/FastAPI
process so UI threads and Win32 message pumps can never deadlock or crash.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from studio_server.log_hub import log_hub

STUDIO_SERVER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_SERVER_DIR.parent
WORKER_SCRIPT = STUDIO_SERVER_DIR / "render_worker.py"


class RenderWorkerClient:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._stdout_queue: Optional[queue.Queue] = None
        atexit.register(self.stop)

    def _spawn(self) -> None:
        self._kill_locked()
        env = os.environ.copy()
        env["SDL_VIDEODRIVER"] = "dummy"
        env["SDL_AUDIODRIVER"] = "dummy"
        env["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [sys.executable, str(WORKER_SCRIPT)],
            cwd=str(REPO_ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            creationflags=creationflags,
        )
        self._proc = proc
        q: queue.Queue = queue.Queue()
        self._stdout_queue = q

        def _read_stdout():
            assert proc.stdout is not None
            try:
                for line in iter(proc.stdout.readline, ""):
                    if line:
                        q.put(line)
            except Exception:
                pass
            finally:
                q.put(None)

        def _read_stderr():
            assert proc.stderr is not None
            try:
                for line in iter(proc.stderr.readline, ""):
                    txt = line.rstrip()
                    if txt:
                        log_hub.emit(txt, level="INFO", source="RenderWorker")
            except Exception:
                pass

        threading.Thread(target=_read_stdout, daemon=True, name="render-stdout").start()
        threading.Thread(target=_read_stderr, daemon=True, name="render-stderr").start()
        log_hub.emit(f"已启动隔离渲染子进程 (PID={proc.pid})", level="INFO", source="RenderWorker")

    def _ensure_worker_locked(self) -> None:
        if self._proc is None or self._proc.poll() is not None:
            self._spawn()

    def _kill_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._stdout_queue = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def request(self, payload: Dict[str, Any], timeout: float = 30.0) -> Dict[str, Any]:
        with self._lock:
            self._ensure_worker_locked()
            proc = self._proc
            q = self._stdout_queue
            assert proc is not None and proc.stdin is not None and q is not None

            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
                proc.stdin.flush()
            except Exception as exc:
                self._kill_locked()
                raise RuntimeError(f"Render worker write failed: {exc}") from exc

            try:
                line = q.get(timeout=timeout)
            except queue.Empty as exc:
                log_hub.emit(f"渲染子进程超时 ({timeout}s)，正在重启", level="WARN", source="RenderWorker")
                self._kill_locked()
                raise TimeoutError(f"Render worker timed out after {timeout}s") from exc

            if line is None:
                self._kill_locked()
                raise RuntimeError("Render worker exited unexpectedly")

            try:
                return json.loads(line)
            except json.JSONDecodeError as exc:
                self._kill_locked()
                raise RuntimeError(f"Render worker returned invalid JSON: {line[:200]}") from exc

    def stop(self) -> None:
        with self._lock:
            self._kill_locked()


render_client = RenderWorkerClient()
