#!/usr/bin/env python
# coding: utf-8
"""Single-slot VRAM Engine Manager for RTX 3080 10GB.

Guarantees at most ONE TTS model is resident in GPU VRAM at any moment.
Automatically unloads the previous engine and clears CUDA cache before loading another.
"""

import importlib.util
import threading
import time
from typing import Any, Dict, List, Optional

from .engines import BaseTTSEngine, IndexTTS2Engine, Qwen3CloneEngine, Qwen3DesignEngine
from .engines.indextts2_engine import ensure_indextts_on_path


def check_engine_runtimes() -> Dict[str, bool]:
    """Check whether Python inference packages for each engine are importable."""
    qwen_ok = importlib.util.find_spec("qwen_tts") is not None

    ensure_indextts_on_path()
    idx_deps = ("indextts", "omegaconf", "einops", "whisper")
    wetext_ok = (
        importlib.util.find_spec("wetext") is not None
        or importlib.util.find_spec("WeTextProcessing") is not None
    )
    indextts_ok = wetext_ok and all(importlib.util.find_spec(m) is not None for m in idx_deps)

    return {
        "qwen3": qwen_ok,
        "qwen3_design": qwen_ok,
        "indextts2": indextts_ok,
    }


class EngineManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engines: Dict[str, BaseTTSEngine] = {
            "indextts2": IndexTTS2Engine(),
            "qwen3": Qwen3CloneEngine(),
            "qwen3_design": Qwen3DesignEngine(),
        }
        self._active_key: Optional[str] = None

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    @property
    def active_engine(self) -> Optional[str]:
        return self._active_key

    def available_engines(self) -> list:
        return ["indextts2", "qwen3"]

    def check_engine_runtimes(self) -> Dict[str, bool]:
        return check_engine_runtimes()

    def is_runtime_available(self, engine_key: str) -> bool:
        key = (engine_key or "").lower().strip()
        return bool(check_engine_runtimes().get(key, False))

    def get_engine(self, engine_key: str) -> BaseTTSEngine:
        """Return the requested engine, swapping out any other loaded engine first.

        Caller MUST hold `self.lock`.
        """
        key = engine_key.lower().strip()
        if key not in self._engines:
            raise ValueError(
                f"Unknown engine '{engine_key}'. Available: {list(self._engines.keys())}"
            )

        if self._active_key == key and self._engines[key].is_loaded:
            return self._engines[key]

        # Unload currently resident engine to keep VRAM within 10GB
        if self._active_key is not None and self._active_key != key:
            prev = self._engines[self._active_key]
            t0 = time.time()
            print(f"[EngineManager] Unloading '{self._active_key}' from VRAM...")
            prev.unload()
            self._active_key = None
            print(f"[EngineManager] Unloaded in {time.time() - t0:.2f}s")

        target = self._engines[key]
        t0 = time.time()
        print(f"[EngineManager] Loading '{key}' into VRAM...")
        target.load()
        self._active_key = key
        print(f"[EngineManager] Loaded '{key}' in {time.time() - t0:.2f}s")
        return target

    def unload_all(self) -> None:
        with self._lock:
            if self._active_key is not None:
                self._engines[self._active_key].unload()
                self._active_key = None

    def get_status(self) -> Dict[str, Any]:
        gpu_info: Dict[str, Any] = {"available": False}
        try:
            import torch

            if torch.cuda.is_available():
                props = torch.cuda.get_device_properties(0)
                gpu_info = {
                    "available": True,
                    "name": props.name,
                    "vram_total_mb": round(props.total_memory / (1024 * 1024), 1),
                    "vram_allocated_mb": round(torch.cuda.memory_allocated(0) / (1024 * 1024), 1),
                    "vram_reserved_mb": round(torch.cuda.memory_reserved(0) / (1024 * 1024), 1),
                }
        except Exception:
            pass

        runtimes = check_engine_runtimes()
        installed_engines = [eng for eng in self.available_engines() if runtimes.get(eng)]

        return {
            "active_engine": self._active_key,
            "available_engines": self.available_engines(),
            "installed_engines": installed_engines,
            "engine_runtimes": runtimes,
            "voice_design_engine": "qwen3_design",
            "gpu": gpu_info,
        }
