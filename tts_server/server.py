#!/usr/bin/env python
# coding: utf-8
"""FastAPI Local Dual-Engine TTS Server for TRPG-Replay."""

from collections import defaultdict
import hashlib
import shutil
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .config import CACHE_DIR, DEFAULT_ENGINE, HOST, PORT, VOICES_DIR
from .engine_manager import EngineManager
from .voice_library import VoiceLibrary

app = FastAPI(title="TRPG-Replay Local TTS Server", version="1.0.0")

voice_lib = VoiceLibrary(VOICES_DIR)
engine_mgr = EngineManager()
CACHE_DIR.mkdir(parents=True, exist_ok=True)


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Dialogue text to synthesize")
    voice: str = Field(..., min_length=1, description="Voice ID in voices/")
    engine: Optional[str] = Field(
        default=None, description="Engine: indextts2 or qwen3 (defaults to voice meta)"
    )
    emotion: Optional[str] = Field(
        default="neutral", description="Emotion key or Chinese alias (e.g. panic / 惊恐)"
    )
    speed: float = Field(default=1.0, ge=0.5, le=2.0, description="Playback speed multiplier")
    seed: Optional[int] = Field(default=None, description="Optional seed for deterministic re-roll")
    use_cache: bool = Field(default=True, description="Reuse cached wav if identical request")


class BatchTTSItem(TTSRequest):
    output_path: str = Field(..., description="Target .wav path to write on local disk")
    id: Optional[str] = Field(default=None, description="Optional line identifier")


class BatchTTSRequest(BaseModel):
    items: List[BatchTTSItem]


class VoiceDesignRequest(BaseModel):
    voice_id: str = Field(..., min_length=1, description="Folder ID to save in voices/")
    name: str = Field(default="", description="Display name")
    description: str = Field(..., min_length=1, description="Natural language voice description")
    sample_text: str = Field(
        default="你好，欢迎来到阿卡姆镇。今晚的雨下得很大，我们最好先找个地方落脚。",
        description="Sample Chinese text to generate the reference wav",
    )
    language: str = Field(default="Chinese", description="Target language: Chinese / English / Japanese")
    default_engine: str = Field(default=DEFAULT_ENGINE)
    gender: str = Field(default="unknown")
    tags: List[str] = Field(default_factory=lambda: ["designed"])
    seed: Optional[int] = Field(default=None)
    temperature: Optional[float] = Field(default=None, ge=0.1, le=2.0)
    top_p: Optional[float] = Field(default=None, ge=0.1, le=1.0)
    repetition_penalty: Optional[float] = Field(default=None, ge=1.0, le=1.5)
    save_to_library: bool = Field(default=True)


def _compute_cache_key(
    engine: str,
    voice_id: str,
    ref_mtime: float,
    emotion_key: str,
    speed: float,
    seed: Optional[int],
    text: str,
) -> str:
    payload = f"{engine}|{voice_id}|{ref_mtime:.3f}|{emotion_key}|{speed:.3f}|{seed}|{text}"
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def _wav_duration_sec(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return round(frames / float(rate), 3) if rate > 0 else 0.0
    except Exception:
        return 0.0


def _resolve_engine_with_fallback(requested_engine: str) -> Tuple[str, Optional[str]]:
    """Use requested engine if its runtime is available; else fall back to another installed engine."""
    req_eng = (requested_engine or DEFAULT_ENGINE).lower().strip()
    if engine_mgr.is_runtime_available(req_eng):
        return req_eng, None

    for alt in ("qwen3", "indextts2"):
        if alt != req_eng and engine_mgr.is_runtime_available(alt):
            print(
                f"[LocalTTS WARN] 请求引擎 '{req_eng}' 推理依赖未安装，已自动回退到 '{alt}'。",
                flush=True,
            )
            return alt, req_eng

    return req_eng, None


def _synthesize_one(req: TTSRequest) -> Dict[str, Any]:
    try:
        voice_info = voice_lib.get_voice(req.voice)
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    requested_engine = (req.engine or voice_info.default_engine or DEFAULT_ENGINE).lower().strip()
    engine_name, fallback_from = _resolve_engine_with_fallback(requested_engine)
    emotion = voice_lib.resolve_emotion(voice_info.id, req.emotion)

    ref_mtime = voice_info.ref_audio.stat().st_mtime if voice_info.ref_audio.is_file() else 0.0
    cache_key = _compute_cache_key(
        engine=engine_name,
        voice_id=voice_info.id,
        ref_mtime=ref_mtime,
        emotion_key=emotion.key,
        speed=req.speed,
        seed=req.seed,
        text=req.text,
    )
    cached_wav = CACHE_DIR / f"{cache_key}.wav"

    if req.use_cache and cached_wav.is_file() and cached_wav.stat().st_size > 128:
        return {
            "wav_path": cached_wav,
            "cache_hit": True,
            "engine": engine_name,
            "fallback_from": fallback_from,
            "emotion": emotion.key,
            "duration": _wav_duration_sec(cached_wav),
        }

    with engine_mgr.lock:
        try:
            engine = engine_mgr.get_engine(engine_name)
            engine.synthesize(
                text=req.text,
                voice=voice_info,
                emotion=emotion,
                output_path=cached_wav,
                speed=req.speed,
                seed=req.seed,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"[{engine_name}] {exc}")

    return {
        "wav_path": cached_wav,
        "cache_hit": False,
        "engine": engine_name,
        "fallback_from": fallback_from,
        "emotion": emotion.key,
        "duration": _wav_duration_sec(cached_wav),
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    status = engine_mgr.get_status()
    status["voices_count"] = len(voice_lib.list_voices())
    status["voices_dir"] = str(VOICES_DIR)
    status["cache_dir"] = str(CACHE_DIR)
    return status


@app.get("/voices")
def list_voices() -> Dict[str, Any]:
    return {"voices": voice_lib.list_voices()}


@app.get("/emotions")
def list_emotions(voice: Optional[str] = None) -> Dict[str, Any]:
    return {"emotions": voice_lib.list_emotions(voice_id=voice)}


@app.post("/tts")
def synthesize_tts(req: TTSRequest):
    res = _synthesize_one(req)
    headers = {
        "X-Cache-Hit": "1" if res["cache_hit"] else "0",
        "X-Engine-Used": res["engine"],
        "X-Emotion-Used": res["emotion"],
        "X-Duration": str(res["duration"]),
    }
    if res.get("fallback_from"):
        headers["X-Engine-Fallback"] = f"{res['fallback_from']}->{res['engine']}"
    return FileResponse(
        path=str(res["wav_path"]),
        media_type="audio/wav",
        filename=res["wav_path"].name,
        headers=headers,
    )


@app.post("/tts/batch")
def synthesize_batch(req: BatchTTSRequest) -> Dict[str, Any]:
    """Engine-grouped batch synthesis: minimizes VRAM swaps on 10GB GPUs."""
    # Group items by resolved engine so we switch VRAM at most once per engine
    grouped: Dict[str, List[BatchTTSItem]] = defaultdict(list)
    for item in req.items:
        try:
            v_info = voice_lib.get_voice(item.voice)
            raw_eng = (item.engine or v_info.default_engine or DEFAULT_ENGINE).lower().strip()
        except Exception:
            raw_eng = (item.engine or DEFAULT_ENGINE).lower().strip()
        eng, _ = _resolve_engine_with_fallback(raw_eng)
        grouped[eng].append(item)

    # Prefer currently loaded engine first to avoid an unnecessary initial swap
    engine_order = list(grouped.keys())
    if engine_mgr.active_engine in engine_order:
        engine_order.remove(engine_mgr.active_engine)
        engine_order.insert(0, engine_mgr.active_engine)

    results = []
    for eng in engine_order:
        for item in grouped[eng]:
            try:
                res = _synthesize_one(item)
                dest = Path(item.output_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(res["wav_path"], dest)
                results.append(
                    {
                        "id": item.id,
                        "ok": True,
                        "output_path": str(dest),
                        "engine": res["engine"],
                        "emotion": res["emotion"],
                        "cache_hit": res["cache_hit"],
                        "duration": res["duration"],
                    }
                )
            except HTTPException as exc:
                results.append(
                    {
                        "id": item.id,
                        "ok": False,
                        "output_path": item.output_path,
                        "error": exc.detail,
                    }
                )

    return {"total": len(req.items), "results": results}


@app.post("/voice_design")
def design_voice(req: VoiceDesignRequest):
    """Use Qwen3-TTS VoiceDesign to invent a new voice and save to voices/<voice_id>/."""
    tmp_wav = CACHE_DIR / f"design_{req.voice_id}.wav"
    with engine_mgr.lock:
        try:
            engine = engine_mgr.get_engine("qwen3_design")
            engine.design(
                text=req.sample_text,
                instruct=req.description,
                output_path=tmp_wav,
                language=req.language or "Chinese",
                seed=req.seed,
                temperature=req.temperature,
                top_p=req.top_p,
                repetition_penalty=req.repetition_penalty,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"[qwen3_design] {exc}")

    if req.save_to_library:
        info = voice_lib.save_designed_voice(
            voice_id=req.voice_id,
            wav_path=tmp_wav,
            name=req.name or req.voice_id,
            description=req.description,
            ref_text=req.sample_text,
            default_engine=req.default_engine,
            gender=req.gender,
            tags=req.tags,
        )
        return {"saved": True, "voice": info.to_dict()}

    return FileResponse(path=str(tmp_wav), media_type="audio/wav", filename=f"{req.voice_id}.wav")


@app.post("/unload")
def unload_models() -> Dict[str, Any]:
    engine_mgr.unload_all()
    return {"ok": True, "status": engine_mgr.get_status()}


@app.post("/warmup")
def warmup_engine(engine: Optional[str] = None) -> Dict[str, Any]:
    eng = (engine or DEFAULT_ENGINE or "qwen3").lower().strip()
    if eng not in ("indextts2", "qwen3", "qwen3_design"):
        eng = "qwen3"
    with engine_mgr.lock:
        try:
            engine_mgr.get_engine(eng)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"[{eng}] warmup failed: {exc}")
    return {"ok": True, "active_engine": engine_mgr.active_engine, "status": engine_mgr.get_status()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)
