#!/usr/bin/env python
# coding: utf-8
"""Qwen3-TTS engine adapters: Voice Clone (Base) and Voice Design (BF16 for RTX 3080 10GB)."""

from pathlib import Path
from typing import Optional

from ..config import MODELS_DIR, QWEN3_BASE_MODEL, QWEN3_DESIGN_MODEL, QWEN3_DEVICE, QWEN3_DTYPE
from ..voice_library import VoiceInfo, ResolvedEmotion
from .base import BaseTTSEngine
from .indextts2_engine import _apply_speed_ffmpeg


def _has_qwen_files(folder: Path) -> bool:
    return folder.is_dir() and (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))


def _resolve_qwen_local_dir(dir_name: str, hf_cache_name: str) -> Optional[Path]:
    """Dynamically locate local Qwen3-TTS weights in models/ or HuggingFace local cache."""
    local_dir = MODELS_DIR / dir_name
    if _has_qwen_files(local_dir):
        return local_dir
    snaps = Path.home() / ".cache" / "huggingface" / "hub" / hf_cache_name / "snapshots"
    if snaps.is_dir():
        for snap in sorted(snaps.iterdir(), reverse=True):
            if _has_qwen_files(snap):
                return snap
    return None


def _resolve_torch_dtype(dtype_name: str):
    import torch

    mapping = {
        "bfloat16": torch.bfloat16,
        "bf16": torch.bfloat16,
        "float16": torch.float16,
        "fp16": torch.float16,
        "float32": torch.float32,
        "fp32": torch.float32,
    }
    return mapping.get(dtype_name.lower(), torch.bfloat16)


class Qwen3CloneEngine(BaseTTSEngine):
    """Qwen3-TTS Base model for zero-shot voice cloning."""

    name = "qwen3"

    def __init__(
        self,
        model_id: str = QWEN3_BASE_MODEL,
        device: str = QWEN3_DEVICE,
        dtype_name: str = QWEN3_DTYPE,
    ) -> None:
        super().__init__()
        self.model_id = model_id
        self.device = device
        self.dtype_name = dtype_name
        self._model = None
        self._prompt_cache = {}

    def load(self) -> None:
        if self.is_loaded and self._model is not None:
            return
        try:
            from qwen_tts import Qwen3TTSModel
        except ImportError as exc:
            raise RuntimeError(
                "qwen-tts is not installed in tts_server venv. "
                "Install it with: pip install qwen-tts soundfile"
            ) from exc

        dtype = _resolve_torch_dtype(self.dtype_name)
        local_path = _resolve_qwen_local_dir(
            "Qwen3-TTS-12Hz-1.7B-Base",
            "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base",
        )
        if local_path is None:
            cand = Path(self.model_id)
            if _has_qwen_files(cand):
                local_path = cand
        if local_path is None:
            raise FileNotFoundError(
                "未找到本地 Qwen3-TTS Base 模型权重，请点击底部状态栏 TTS 打开「模型管理与下载」通过 ModelScope 下载。"
            )

        self._model = Qwen3TTSModel.from_pretrained(
            str(local_path),
            device_map=self.device,
            dtype=dtype,
            local_files_only=True,
        )
        self._prompt_cache.clear()
        self.is_loaded = True

    def unload(self) -> None:
        self._prompt_cache.clear()
        if self._model is not None:
            del self._model
            self._model = None
        self.is_loaded = False
        self.clear_cuda_cache()

    def _get_voice_prompt(self, voice: VoiceInfo):
        cache_key = (voice.id, str(voice.ref_audio), voice.ref_text)
        if cache_key not in self._prompt_cache:
            x_vec_only = not bool(voice.ref_text)
            self._prompt_cache[cache_key] = self._model.create_voice_clone_prompt(
                ref_audio=str(voice.ref_audio),
                ref_text=voice.ref_text if voice.ref_text else None,
                x_vector_only_mode=x_vec_only,
            )
        return self._prompt_cache[cache_key]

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

        import soundfile as sf

        self.set_seed(seed)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        voice_prompt = self._get_voice_prompt(voice)
        kwargs = {
            "text": text,
            "language": "Chinese",
            "voice_clone_prompt": voice_prompt,
        }
        if emotion.key != "neutral" and emotion.qwen3_instruct:
            kwargs["instruct"] = emotion.qwen3_instruct

        try:
            wavs, sr = self._model.generate_voice_clone(**kwargs)
        except TypeError:
            # Older qwen-tts versions may not accept `instruct` on Base model
            kwargs.pop("instruct", None)
            wavs, sr = self._model.generate_voice_clone(**kwargs)

        sf.write(str(output_path), wavs[0], sr)

        if abs(speed - 1.0) > 0.02:
            _apply_speed_ffmpeg(output_path, speed)

        return output_path


class Qwen3DesignEngine(BaseTTSEngine):
    """Qwen3-TTS VoiceDesign model for inventing new copyright-free voices from text."""

    name = "qwen3_design"

    def __init__(
        self,
        model_id: str = QWEN3_DESIGN_MODEL,
        device: str = QWEN3_DEVICE,
        dtype_name: str = QWEN3_DTYPE,
    ) -> None:
        super().__init__()
        self.model_id = model_id
        self.device = device
        self.dtype_name = dtype_name
        self._model = None

    def load(self) -> None:
        if self.is_loaded and self._model is not None:
            return
        try:
            from qwen_tts import Qwen3TTSModel
        except ImportError as exc:
            raise RuntimeError(
                "qwen-tts is not installed in tts_server venv. "
                "Install it with: pip install qwen-tts soundfile"
            ) from exc

        dtype = _resolve_torch_dtype(self.dtype_name)
        local_path = _resolve_qwen_local_dir(
            "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        )
        if local_path is None:
            cand = Path(self.model_id)
            if _has_qwen_files(cand):
                local_path = cand
        if local_path is None:
            raise FileNotFoundError(
                "未找到本地 Qwen3-TTS VoiceDesign 模型权重，请点击底部状态栏 TTS 打开「模型管理与下载」通过 ModelScope 下载。"
            )

        self._model = Qwen3TTSModel.from_pretrained(
            str(local_path),
            device_map=self.device,
            dtype=dtype,
            local_files_only=True,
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
        instruct = emotion.qwen3_instruct or voice.description or "清晰自然的中文声音"
        return self.design(
            text=text,
            instruct=instruct,
            output_path=output_path,
            language="Chinese",
            seed=seed,
        )

    def design(
        self,
        text: str,
        instruct: str,
        output_path: Path,
        language: str = "Chinese",
        seed: Optional[int] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        repetition_penalty: Optional[float] = None,
    ) -> Path:
        if not self.is_loaded or self._model is None:
            self.load()

        import soundfile as sf

        self.set_seed(seed)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        gen_kwargs = {
            "text": text,
            "language": language,
            "instruct": instruct,
        }
        if temperature is not None:
            gen_kwargs["temperature"] = float(temperature)
        if top_p is not None:
            gen_kwargs["top_p"] = float(top_p)
        if repetition_penalty is not None:
            gen_kwargs["repetition_penalty"] = float(repetition_penalty)

        try:
            wavs, sr = self._model.generate_voice_design(**gen_kwargs)
        except TypeError:
            wavs, sr = self._model.generate_voice_design(
                text=text,
                language=language,
                instruct=instruct,
            )
        sf.write(str(output_path), wavs[0], sr)
        return output_path
