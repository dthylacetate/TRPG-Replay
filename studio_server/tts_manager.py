#!/usr/bin/env python
# coding: utf-8
"""Unified Local TTS Lifecycle Manager for TRPG-Replay Studio.

Automatically spawns `tts_server` inside `.venv_tts` alongside the IDE backend,
streams its logs to `log_hub`, warms up an installed local engine when models are
present, and terminates cleanly on IDE exit so the user never needs two windows.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from studio_server.log_hub import log_hub
from studio_server.model_manager import inspect_models

STUDIO_SERVER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_SERVER_DIR.parent
TTS_HOST = os.environ.get("TRPG_TTS_HOST", "127.0.0.1")
TTS_PORT = int(os.environ.get("TRPG_TTS_PORT", "9880"))
TTS_BASE_URL = os.environ.get("TRPG_TTS_URL", f"http://{TTS_HOST}:{TTS_PORT}").rstrip("/")


class ManagedTTSManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._owned = False
        self._state = "idle"  # idle | missing_venv | starting | loading_model | ready | offline | error
        self._last_error = ""
        atexit.register(self.stop)

    def find_tts_python(self) -> Optional[Path]:
        override = os.environ.get("TRPG_TTS_PYTHON", "").strip()
        if override:
            p = Path(override).expanduser()
            if p.is_file():
                return p
        candidates = [
            REPO_ROOT / ".venv_tts" / "Scripts" / "python.exe",
            REPO_ROOT / ".venv_tts" / "bin" / "python",
        ]
        for c in candidates:
            if c.is_file():
                return c
        return None

    def ping_health(self, timeout: float = 0.8) -> Optional[Dict[str, Any]]:
        try:
            resp = requests.get(f"{TTS_BASE_URL}/health", timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return None

    def get_state(self) -> Dict[str, Any]:
        py = self.find_tts_python()
        with self._lock:
            return {
                "state": self._state,
                "owned": self._owned,
                "pid": self._proc.pid if (self._proc and self._proc.poll() is None) else None,
                "tts_python_found": py is not None,
                "tts_python": str(py) if py else None,
                "last_error": self._last_error,
            }

    def ensure_started_async(self, auto_warmup: bool = False) -> Dict[str, Any]:
        threading.Thread(
            target=self.ensure_started,
            kwargs={"auto_warmup": auto_warmup},
            daemon=True,
            name="tts-autostart",
        ).start()
        return {"ok": True, "started": True}

    def ensure_started(self, auto_warmup: bool = False) -> bool:
        if os.environ.get("TRPG_DISABLE_AUTO_TTS", "0") == "1":
            return False

        # Reuse existing external/managed instance if healthy
        h = self.ping_health()
        if h is not None:
            self._maybe_warmup(h, auto_warmup=auto_warmup)
            with self._lock:
                self._state = "ready"
            return True

        tts_py = self.find_tts_python()
        if tts_py is None:
            with self._lock:
                self._state = "missing_venv"
                self._last_error = "未找到 .venv_tts 运行环境，请先运行根目录 setup_env.bat 安装语音合成依赖。"
            log_hub.emit(self._last_error, level="WARN", source="LocalTTS")
            return False

        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._state = "starting"
                self._last_error = ""
                env = os.environ.copy()
                bin_dir = REPO_ROOT / "bin"
                env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
                env["PYTHONUNBUFFERED"] = "1"
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                try:
                    proc = subprocess.Popen(
                        [
                            str(tts_py),
                            "-m",
                            "uvicorn",
                            "tts_server.server:app",
                            "--host",
                            TTS_HOST,
                            "--port",
                            str(TTS_PORT),
                        ],
                        cwd=str(REPO_ROOT),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=env,
                        creationflags=creationflags,
                    )
                    self._proc = proc
                    self._owned = True
                    log_hub.emit(f"正在随主程序自动启动本地 TTS 服务 (PID={proc.pid})...", level="INFO", source="LocalTTS")
                    log_hub.tail_subprocess(proc, source="LocalTTS")
                except Exception as exc:
                    self._state = "error"
                    self._last_error = str(exc)
                    log_hub.emit(f"启动本地 TTS 服务失败: {exc}", level="ERROR", source="LocalTTS")
                    return False

        # Wait up to 25s for uvicorn /health
        deadline = time.time() + 25.0
        health_data = None
        while time.time() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                with self._lock:
                    self._state = "error"
                    self._last_error = f"TTS 进程提前退出 (code={self._proc.returncode})"
                log_hub.emit(self._last_error, level="ERROR", source="LocalTTS")
                return False
            health_data = self.ping_health(timeout=0.6)
            if health_data is not None:
                break
            time.sleep(0.35)

        if health_data is None:
            with self._lock:
                self._state = "error"
                self._last_error = "本地 TTS 服务启动超时"
            return False

        log_hub.emit("本地 TTS 服务已就绪 (127.0.0.1:9880)", level="INFO", source="LocalTTS")
        self._maybe_warmup(health_data, auto_warmup=auto_warmup)
        with self._lock:
            self._state = "ready"
        return True

    def _maybe_warmup(self, health_data: Dict[str, Any], auto_warmup: bool = True) -> None:
        if not auto_warmup or os.environ.get("TRPG_TTS_AUTO_WARMUP", "1") == "0":
            return
        if health_data.get("active_engine"):
            return

        runtimes = health_data.get("engine_runtimes") or {}
        status = inspect_models(engine_runtimes=runtimes if runtimes else None)
        by_id = {m["id"]: m for m in status.get("models") or []}

        has_any_weights = any(m.get("weights_installed") for m in by_id.values())
        if not has_any_weights:
            log_hub.emit("暂未检测到本地 TTS 模型权重，等待用户引导下载", level="INFO", source="LocalTTS")
            return

        pref_eng = os.environ.get("TRPG_DEFAULT_ENGINE", "indextts2").lower().strip()
        raw_order = []
        for candidate in (pref_eng, "qwen3", "indextts2"):
            if candidate in ("qwen3", "indextts2") and candidate not in raw_order:
                raw_order.append(candidate)

        candidates = []
        for eng in raw_order:
            model_key = "qwen3_base" if eng == "qwen3" else "indextts2"
            weights_ok = bool((by_id.get(model_key) or {}).get("weights_installed"))
            runtime_ok = bool(runtimes.get(eng, True))
            if weights_ok and runtime_ok:
                candidates.append(eng)

        if not candidates and (by_id.get("qwen3_design") or {}).get("weights_installed") and runtimes.get("qwen3", True):
            candidates.append("qwen3_design")

        if not candidates:
            log_hub.emit(
                "本地已下载模型权重，但 .venv_tts 缺少对应引擎推理依赖，请重新运行 setup_env.bat。",
                level="WARN",
                source="LocalTTS",
            )
            return

        with self._lock:
            self._state = "loading_model"

        for target_eng in candidates:
            log_hub.emit(f"检测到本地模型，正在自动预载引擎 {target_eng} 到显存...", level="INFO", source="LocalTTS")
            try:
                resp = requests.post(f"{TTS_BASE_URL}/warmup", params={"engine": target_eng}, timeout=120)
                if resp.status_code == 200:
                    log_hub.emit(f"本地 TTS 引擎 {target_eng} 已自动载入显存就绪", level="INFO", source="LocalTTS")
                    return
                log_hub.emit(
                    f"自动预载 {target_eng} 失败，尝试回退其他可用引擎: {resp.text[:200]}",
                    level="WARN",
                    source="LocalTTS",
                )
            except Exception as exc:
                log_hub.emit(f"自动预载 {target_eng} 异常，尝试回退其他可用引擎: {exc}", level="WARN", source="LocalTTS")

    def restart(self, auto_warmup: bool = False) -> None:
        self.stop()
        time.sleep(0.4)
        self.ensure_started_async(auto_warmup=auto_warmup)

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            owned = self._owned
            self._proc = None
            self._owned = False
            self._state = "idle"
        if owned and proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


tts_manager = ManagedTTSManager()
