#!/usr/bin/env python
# coding: utf-8
"""Abstract base class for local TTS engines."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
import gc

from ..voice_library import VoiceInfo, ResolvedEmotion


class BaseTTSEngine(ABC):
    name: str = "base"

    def __init__(self) -> None:
        self.is_loaded: bool = False

    @abstractmethod
    def load(self) -> None:
        """Load model weights into VRAM."""

    @abstractmethod
    def unload(self) -> None:
        """Unload model weights and release VRAM."""

    @abstractmethod
    def synthesize(
        self,
        text: str,
        voice: VoiceInfo,
        emotion: ResolvedEmotion,
        output_path: Path,
        speed: float = 1.0,
        seed: Optional[int] = None,
    ) -> Path:
        """Synthesize speech to output_path and return output_path."""

    @staticmethod
    def clear_cuda_cache() -> None:
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass

    @staticmethod
    def set_seed(seed: Optional[int]) -> None:
        if seed is None:
            return
        import random

        random.seed(seed)
        try:
            import numpy as np

            np.random.seed(seed)
        except Exception:
            pass
        try:
            import torch

            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
        except Exception:
            pass
