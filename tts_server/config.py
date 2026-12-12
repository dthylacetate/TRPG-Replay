#!/usr/bin/env python
# coding: utf-8
"""Local TTS Server configuration."""

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
TTS_SERVER_DIR = Path(__file__).resolve().parent

HOST = os.environ.get("TRPG_TTS_HOST", "127.0.0.1")
PORT = int(os.environ.get("TRPG_TTS_PORT", "9880"))

VOICES_DIR = Path(os.environ.get("TRPG_VOICES_DIR", str(ROOT_DIR / "voices")))
MODELS_DIR = Path(os.environ.get("TRPG_MODELS_DIR", str(ROOT_DIR / "models")))
CACHE_DIR = Path(os.environ.get("TRPG_TTS_CACHE_DIR", str(ROOT_DIR / "cache" / "tts")))

DEFAULT_ENGINE = os.environ.get("TRPG_DEFAULT_ENGINE", "indextts2")

# IndexTTS2 model directory (contains config.yaml + checkpoints)
INDEXTTS2_MODEL_DIR = Path(
    os.environ.get("INDEXTTS2_MODEL_DIR", str(MODELS_DIR / "IndexTTS-2"))
)
INDEXTTS2_USE_FP16 = os.environ.get("INDEXTTS2_USE_FP16", "1") == "1"

# Qwen3-TTS model IDs or local paths (HuggingFace IDs work out of the box if not downloaded locally)
QWEN3_BASE_MODEL = os.environ.get(
    "QWEN3_BASE_MODEL",
    str(MODELS_DIR / "Qwen3-TTS-12Hz-1.7B-Base")
    if (MODELS_DIR / "Qwen3-TTS-12Hz-1.7B-Base").exists()
    else "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
)
QWEN3_DESIGN_MODEL = os.environ.get(
    "QWEN3_DESIGN_MODEL",
    str(MODELS_DIR / "Qwen3-TTS-12Hz-1.7B-VoiceDesign")
    if (MODELS_DIR / "Qwen3-TTS-12Hz-1.7B-VoiceDesign").exists()
    else "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
)
QWEN3_DTYPE = os.environ.get("QWEN3_DTYPE", "bfloat16")
QWEN3_DEVICE = os.environ.get("QWEN3_DEVICE", "cuda:0")
