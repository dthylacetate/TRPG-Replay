#!/usr/bin/env python
# coding: utf-8
"""IndexTTS2 engine adapter (FP16 optimized for RTX 3080 10GB)."""

import sys
from pathlib import Path
from typing import Optional

from ..config import INDEXTTS2_MODEL_DIR, INDEXTTS2_USE_FP16, ROOT_DIR
from ..voice_library import VoiceInfo, ResolvedEmotion
from .base import BaseTTSEngine


def ensure_indextts_on_path() -> None:
    """Allow importing bundled `third_party/index-tts` without requiring editable pip install."""
    tp = ROOT_DIR / "third_party" / "index-tts"
    if (tp / "indextts").is_dir() and str(tp) not in sys.path:
        sys.path.insert(0, str(tp))


class IndexTTS2Engine(BaseTTSEngine):
    name = "indextts2"

    def __init__(
        self,
        model_dir: Path = INDEXTTS2_MODEL_DIR,
        use_fp16: bool = INDEXTTS2_USE_FP16,
    ) -> None:
        super().__init__()
        self.model_dir = Path(model_dir)
        self.use_fp16 = use_fp16
        self._model = None

    def load(self) -> None:
        if self.is_loaded and self._model is not None:
            return
        ensure_indextts_on_path()
        try:
            from indextts.infer_v2 import IndexTTS2
        except ImportError as exc:
            raise RuntimeError(
                "IndexTTS2 is not installed in tts_server venv. "
                "Install it from https://github.com/index-tts/index-tts"
            ) from exc

        cfg_path = self.model_dir / "config.yaml"
        if not cfg_path.is_file():
            raise FileNotFoundError(
                f"IndexTTS2 checkpoints not found at {self.model_dir}. "
                f"Expected {cfg_path}. Download checkpoints or set INDEXTTS2_MODEL_DIR."
            )

        self._model = IndexTTS2(
            cfg_path=str(cfg_path),
            model_dir=str(self.model_dir),
            use_fp16=self.use_fp16,
            use_cuda_kernel=False,
            use_deepspeed=False,
        )
        self.is_loaded = True

    def unload(self) -> None:
        if self._model is not None:
            del self._model
            self._model = None
        self.is_loaded = False
        self.clear_cuda_cache()

    def synthesize(
        self,
        text: str,
        voice: VoiceInfo,
        emotion: ResolvedEmotion,
        output_path: Path,
        speed: float = 1.0,
        seed: Optional[int] = None,
    ) -> Path:
        if not self.is_loaded or self._model is None:
            self.load()

        self.set_seed(seed)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        kwargs = {
            "spk_audio_prompt": str(voice.ref_audio),
            "text": text,
            "output_path": str(output_path),
            "verbose": False,
        }

        # Priority: explicit emotion reference wav > emotion vector > emotion text
        if emotion.key != "neutral":
            if emotion.indextts2_emo_audio and emotion.indextts2_emo_audio.is_file():
                kwargs["emo_audio_prompt"] = str(emotion.indextts2_emo_audio)
                kwargs["emo_alpha"] = emotion.indextts2_emo_alpha
            elif emotion.indextts2_emo_vector:
                kwargs["emo_vector"] = emotion.indextts2_emo_vector
                kwargs["emo_alpha"] = emotion.indextts2_emo_alpha
            elif emotion.indextts2_emo_text:
                kwargs["use_emo_text"] = True
                kwargs["emo_text"] = emotion.indextts2_emo_text
                kwargs["emo_alpha"] = emotion.indextts2_emo_alpha

        self._model.infer(**kwargs)

        # Optional speed post-processing if speed != 1.0
        if abs(speed - 1.0) > 0.02:
            _apply_speed_ffmpeg(output_path, speed)

        return output_path


def _apply_speed_ffmpeg(wav_path: Path, speed: float) -> None:
    """Adjust playback tempo cleanly without changing pitch using ffmpeg atempo."""
    import subprocess

    clamped = max(0.5, min(2.0, float(speed)))
    tmp_path = wav_path.with_suffix(".spd.wav")
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(wav_path),
                "-filter:a",
                f"atempo={clamped:.3f}",
                str(tmp_path),
            ],
            check=True,
        )
        tmp_path.replace(wav_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
