#!/usr/bin/env python
# coding: utf-8
"""TTS model detection & background download manager for TRPG-Replay Studio."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from studio_server.log_hub import log_hub

STUDIO_SERVER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_SERVER_DIR.parent
MODELS_DIR = Path(os.environ.get("TRPG_MODELS_DIR", str(REPO_ROOT / "models")))
DOWNLOAD_SCRIPT = REPO_ROOT / "scripts" / "download_models.py"
HF_HUB_CACHE = Path.home() / ".cache" / "huggingface" / "hub"

MODEL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "qwen3_base",
        "name": "Qwen3-TTS 1.7B Base",
        "subtitle": "零样本克隆 & 高自然度中文语音合成",
        "size_hint": "约 4.2 GB",
        "dir_name": "Qwen3-TTS-12Hz-1.7B-Base",
        "hf_cache_name": "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base",
        "default_selected": True,
    },
    {
        "id": "qwen3_design",
        "name": "Qwen3-TTS 1.7B VoiceDesign",
        "subtitle": "AI 声线捏脸台（用文字描述凭空捏造新音色）",
        "size_hint": "约 4.2 GB",
        "dir_name": "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "hf_cache_name": "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "default_selected": True,
    },
    {
        "id": "indextts2",
        "name": "IndexTTS-2",
        "subtitle": "强演技 / 情绪解耦合成（惊恐、哭腔、愤怒表现极佳）",
        "size_hint": "约 5.5 GB",
        "dir_name": "IndexTTS-2",
        "hf_cache_name": "models--IndexTeam--IndexTTS-2",
        "default_selected": True,
    },
]


def _has_qwen_weights(folder: Path) -> bool:
    if not folder.is_dir():
        return False
    cfg = folder / "config.json"
    if not cfg.is_file():
        return False
    return any(folder.glob("*.safetensors"))


def _check_hf_cache(cache_name: str) -> Optional[Path]:
    base = HF_HUB_CACHE / cache_name / "snapshots"
    if not base.is_dir():
        return None
    for snap in base.iterdir():
        if snap.is_dir() and _has_qwen_weights(snap):
            return snap
    return None


_MODEL_ENGINE_MAP = {
    "qwen3_base": "qwen3",
    "qwen3_design": "qwen3",
    "indextts2": "indextts2",
}


def inspect_models(engine_runtimes: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    for meta in MODEL_CATALOG:
        mid = meta["id"]
        local_dir = MODELS_DIR / meta["dir_name"]
        weights_installed = False
        location = ""

        if mid == "indextts2":
            main_ok = (
                (local_dir / "config.yaml").is_file()
                and (local_dir / "gpt.pth").is_file()
                and (local_dir / "s2mel.pth").is_file()
            )
            aux = local_dir / "hf_cache"
            aux_ok = (
                (aux / "bigvgan" / "config.json").is_file()
                and (aux / "bigvgan" / "bigvgan_generator.pt").is_file()
                and (aux / "campplus_cn_common.bin").is_file()
                and (aux / "semantic_codec_model.safetensors").is_file()
                and (aux / "w2v-bert-2.0" / "model.safetensors").is_file()
            )
            if main_ok and aux_ok:
                weights_installed = True
                location = str(local_dir)
        else:
            if _has_qwen_weights(local_dir):
                weights_installed = True
                location = str(local_dir)
            else:
                cached = _check_hf_cache(meta["hf_cache_name"])
                if cached is not None:
                    weights_installed = True
                    location = str(cached)

        eng_key = _MODEL_ENGINE_MAP.get(mid, "")
        runtime_installed: Optional[bool] = None
        if isinstance(engine_runtimes, dict) and eng_key in engine_runtimes:
            runtime_installed = bool(engine_runtimes[eng_key])

        if not weights_installed:
            status = "missing_weights"
        elif runtime_installed is False:
            status = "missing_runtime"
        else:
            status = "ready"

        items.append(
            {
                **meta,
                "installed": status == "ready",
                "weights_installed": weights_installed,
                "runtime_installed": runtime_installed,
                "status": status,
                "location": location,
                "target_dir": str(local_dir),
            }
        )

    installed_ids = [x["id"] for x in items if x["installed"]]
    any_weights = any(x["weights_installed"] for x in items)
    return {
        "models": items,
        "installed_ids": installed_ids,
        "any_installed": len(installed_ids) > 0,
        "any_weights_installed": any_weights,
        "all_installed": len(installed_ids) == len(items),
        "engine_runtimes": engine_runtimes or {},
        "models_dir": str(MODELS_DIR),
    }


def _pick_download_python() -> str:
    tts_py = REPO_ROOT / ".venv_tts" / "Scripts" / "python.exe"
    if tts_py.is_file():
        return str(tts_py)
    return sys.executable


class ModelDownloadManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._cancel_flag = False
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "active": False,
            "phase": "idle",  # idle | listing | downloading | restarting | done | cancelled | error
            "source": "modelscope",
            "queue": [],
            "queue_index": 0,
            "current_model": "",
            "current_file": "",
            "file_idx": 0,
            "file_total": 0,
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "percent": 0.0,
            "speed_bps": 0,
            "message": "",
            "error": "",
        }

    def get_download_state(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _update(self, **patch: Any) -> None:
        with self._lock:
            self._state.update(patch)

    def start_download(self, model_ids: List[str], source: str = "modelscope") -> Dict[str, Any]:
        valid_ids = [m for m in model_ids if any(c["id"] == m for c in MODEL_CATALOG)]
        if "indextts2" in valid_ids and "indextts2_aux" not in valid_ids:
            idx = valid_ids.index("indextts2") + 1
            valid_ids.insert(idx, "indextts2_aux")
        if not valid_ids:
            return {"ok": False, "error": "请至少选择一个有效的 TTS 模型"}
        if source not in ("modelscope", "hf-mirror", "huggingface"):
            source = "modelscope"

        with self._lock:
            if self._state.get("active"):
                return {"ok": False, "error": "当前已有模型下载任务正在进行中"}
            self._cancel_flag = False
            self._state = {
                "active": True,
                "phase": "listing",
                "source": source,
                "queue": valid_ids,
                "queue_index": 0,
                "current_model": valid_ids[0],
                "current_file": "",
                "file_idx": 0,
                "file_total": 0,
                "downloaded_bytes": 0,
                "total_bytes": 0,
                "percent": 0.0,
                "speed_bps": 0,
                "message": "正在获取模型文件清单...",
                "error": "",
            }

        log_hub.emit(
            f"开始后台下载 TTS 模型: {', '.join(valid_ids)} (镜像源={source})",
            level="INFO",
            source="ModelMgr",
        )
        t = threading.Thread(target=self._worker, args=(valid_ids, source), daemon=True, name="model-downloader")
        self._thread = t
        t.start()
        return {"ok": True, "queue": valid_ids, "source": source}

    def cancel_download(self) -> Dict[str, Any]:
        with self._lock:
            self._cancel_flag = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._update(active=False, phase="cancelled", message="已取消下载（支持断点续传）")
        log_hub.emit("用户取消了 TTS 模型下载", level="WARN", source="ModelMgr")
        return {"ok": True}

    def _worker(self, model_ids: List[str], source: str) -> None:
        py_exe = _pick_download_python()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            for q_idx, mid in enumerate(model_ids, 1):
                if self._cancel_flag:
                    return
                if mid == "indextts2_aux":
                    spec = {"id": "indextts2_aux", "name": "IndexTTS-2 辅助模型", "dir_name": "IndexTTS-2/hf_cache"}
                else:
                    spec = next(c for c in MODEL_CATALOG if c["id"] == mid)
                target_dir = MODELS_DIR / spec["dir_name"]
                self._update(
                    queue_index=q_idx,
                    current_model=mid,
                    current_file="",
                    file_idx=0,
                    file_total=0,
                    downloaded_bytes=0,
                    total_bytes=0,
                    percent=0.0,
                    speed_bps=0,
                    phase="listing",
                    message=f"[{q_idx}/{len(model_ids)}] 正在连接 {source} 获取 {spec['name']} 文件列表...",
                )
                proc = subprocess.Popen(
                    [
                        py_exe,
                        str(DOWNLOAD_SCRIPT),
                        "--model",
                        mid,
                        "--source",
                        source,
                        "--target",
                        str(target_dir),
                    ],
                    cwd=str(REPO_ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creationflags,
                )
                with self._lock:
                    self._proc = proc

                last_err = ""
                assert proc.stdout is not None
                for raw in iter(proc.stdout.readline, ""):
                    if self._cancel_flag:
                        break
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        evt = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    kind = evt.get("event")
                    if kind == "start":
                        self._update(
                            phase="downloading",
                            file_total=evt.get("file_total", 0),
                            total_bytes=evt.get("total_bytes", 0),
                            message=f"[{q_idx}/{len(model_ids)}] 开始下载 {spec['name']}...",
                        )
                    elif kind in ("progress", "file_done"):
                        self._update(
                            phase="downloading",
                            current_file=evt.get("current_file", ""),
                            file_idx=evt.get("file_idx", 0),
                            file_total=evt.get("file_total", 0),
                            downloaded_bytes=evt.get("downloaded_bytes", 0),
                            total_bytes=evt.get("total_bytes", 0),
                            percent=float(evt.get("percent", 0.0)),
                            speed_bps=int(evt.get("speed_bps", 0)),
                            message=f"[{q_idx}/{len(model_ids)}] {spec['name']} · {evt.get('current_file', '')}",
                        )
                    elif kind == "error":
                        last_err = evt.get("error", "未知下载错误")

                rc = proc.wait()
                with self._lock:
                    self._proc = None
                if self._cancel_flag:
                    return
                if rc != 0:
                    stderr_tail = proc.stderr.read().strip() if proc.stderr else ""
                    err_msg = last_err or stderr_tail or f"下载脚本退出码 {rc}"
                    raise RuntimeError(f"{spec['name']} 下载失败: {err_msg}")
                log_hub.emit(f"模型下载完成: {spec['name']} -> {target_dir}", level="INFO", source="ModelMgr")

            self._update(phase="restarting", percent=100.0, message="模型下载完成，正在重连本地 TTS 服务（按需动态加载）...")
            try:
                from studio_server.tts_manager import tts_manager

                tts_manager.restart(auto_warmup=False)
            except Exception as exc:
                log_hub.emit(f"自动重启 TTS 服务提示: {exc}", level="WARN", source="ModelMgr")

            self._update(
                active=False,
                phase="done",
                percent=100.0,
                speed_bps=0,
                message="所选模型已全部下载就绪，本地 TTS 服务正在载入模型！",
                error="",
            )
        except Exception as exc:
            log_hub.emit(f"模型下载失败: {exc}", level="ERROR", source="ModelMgr")
            self._update(
                active=False,
                phase="error",
                speed_bps=0,
                error=str(exc),
                message=f"下载出错: {exc}",
            )


model_download_mgr = ModelDownloadManager()
