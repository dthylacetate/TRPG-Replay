#!/usr/bin/env python
# coding: utf-8
"""Voice library & global/per-character emotion resolver."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
import shutil
import yaml

from .config import VOICES_DIR, DEFAULT_ENGINE


@dataclass
class VoiceInfo:
    id: str
    name: str
    description: str
    default_engine: str
    gender: str
    tags: List[str]
    ref_audio: Path
    ref_text: str
    has_ref_audio: bool
    custom_emotions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "default_engine": self.default_engine,
            "gender": self.gender,
            "tags": self.tags,
            "ref_audio": str(self.ref_audio),
            "ref_text": self.ref_text,
            "has_ref_audio": self.has_ref_audio,
            "custom_emotions": self.custom_emotions,
        }


@dataclass
class ResolvedEmotion:
    key: str
    label: str
    indextts2_emo_audio: Optional[Path] = None
    indextts2_emo_alpha: float = 0.0
    indextts2_emo_text: str = ""
    indextts2_emo_vector: Optional[List[float]] = None
    qwen3_instruct: str = ""


class VoiceLibrary:
    def __init__(self, voices_dir: Path = VOICES_DIR):
        self.voices_dir = Path(voices_dir)
        self.global_emo_dir = self.voices_dir / "_emotions_global"
        self._voices: Dict[str, VoiceInfo] = {}
        self._global_emotions: Dict[str, Dict[str, Any]] = {}
        self._alias_map: Dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        self._voices.clear()
        self._global_emotions.clear()
        self._alias_map.clear()

        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self.global_emo_dir.mkdir(parents=True, exist_ok=True)

        # 1. Load global emotions
        emo_yaml = self.global_emo_dir / "emotions.yaml"
        if emo_yaml.is_file():
            data = yaml.safe_load(emo_yaml.read_text(encoding="utf-8")) or {}
            for key, cfg in data.items():
                self._global_emotions[key] = cfg or {}
                self._alias_map[key.lower()] = key
                label = (cfg or {}).get("label", "")
                if label:
                    self._alias_map[label.lower()] = key
                for alias in (cfg or {}).get("aliases", []) or []:
                    self._alias_map[str(alias).lower()] = key

        # 2. Scan voice directories
        for item in sorted(self.voices_dir.iterdir()):
            if not item.is_dir() or item.name.startswith("_") or item.name.startswith("."):
                continue
            voice_id = item.name
            meta_file = item / "meta.yaml"
            meta: Dict[str, Any] = {}
            if meta_file.is_file():
                meta = yaml.safe_load(meta_file.read_text(encoding="utf-8")) or {}

            ref_name = meta.get("ref_audio", "ref.wav")
            ref_path = item / ref_name
            if not ref_path.is_file():
                # Fallback: pick first wav in folder if ref.wav doesn't exist
                wavs = sorted(item.glob("*.wav"))
                if wavs:
                    ref_path = wavs[0]

            ref_text = str(meta.get("ref_text", "") or "").strip()
            ref_txt_file = item / "ref_text.txt"
            if not ref_text and ref_txt_file.is_file():
                ref_text = ref_txt_file.read_text(encoding="utf-8").strip()

            custom_emos: List[str] = []
            emo_subdir = item / "emotions"
            if emo_subdir.is_dir():
                custom_emos = [p.stem for p in sorted(emo_subdir.glob("*.wav"))]

            self._voices[voice_id] = VoiceInfo(
                id=voice_id,
                name=str(meta.get("name", voice_id)),
                description=str(meta.get("description", "")),
                default_engine=str(meta.get("default_engine", DEFAULT_ENGINE)),
                gender=str(meta.get("gender", "unknown")),
                tags=list(meta.get("tags", []) or []),
                ref_audio=ref_path,
                ref_text=ref_text,
                has_ref_audio=ref_path.is_file(),
                custom_emotions=custom_emos,
            )

    def list_voices(self) -> List[Dict[str, Any]]:
        self.reload()
        return [v.to_dict() for v in self._voices.values()]

    def get_voice(self, voice_id: str) -> VoiceInfo:
        if voice_id not in self._voices:
            self.reload()
        if voice_id not in self._voices:
            raise KeyError(f"Voice '{voice_id}' not found in {self.voices_dir}")
        voice = self._voices[voice_id]
        if not voice.has_ref_audio:
            raise FileNotFoundError(
                f"Voice '{voice_id}' has no reference audio at {voice.ref_audio}. "
                f"Place a 5-15s ref.wav there or generate one via /voice_design."
            )
        return voice

    def list_emotions(self, voice_id: Optional[str] = None) -> List[Dict[str, Any]]:
        self.reload()
        result = []
        custom_set = set()
        if voice_id and voice_id in self._voices:
            custom_set = set(self._voices[voice_id].custom_emotions)

        for key, cfg in self._global_emotions.items():
            result.append(
                {
                    "key": key,
                    "label": cfg.get("label", key),
                    "aliases": cfg.get("aliases", []),
                    "has_custom_override": key in custom_set,
                }
            )
        # Also include any voice-specific emotions not in global list
        for custom_key in sorted(custom_set):
            if custom_key not in self._global_emotions:
                result.append(
                    {
                        "key": custom_key,
                        "label": custom_key,
                        "aliases": [],
                        "has_custom_override": True,
                    }
                )
        return result

    def normalize_emotion_key(self, emotion: Optional[str]) -> str:
        if not emotion:
            return "neutral"
        raw = str(emotion).strip()
        if not raw:
            return "neutral"
        return self._alias_map.get(raw.lower(), raw)

    def resolve_emotion(self, voice_id: str, emotion: Optional[str]) -> ResolvedEmotion:
        key = self.normalize_emotion_key(emotion)
        global_cfg = self._global_emotions.get(key, {})

        # Load per-voice emotion overrides if present
        voice_dir = self.voices_dir / voice_id
        per_voice_cfg: Dict[str, Any] = {}
        per_voice_yaml = voice_dir / "emotions.yaml"
        if per_voice_yaml.is_file():
            all_custom = yaml.safe_load(per_voice_yaml.read_text(encoding="utf-8")) or {}
            per_voice_cfg = all_custom.get(key, {}) or {}

        idx_cfg = {**(global_cfg.get("indextts2") or {}), **(per_voice_cfg.get("indextts2") or {})}
        qwen_cfg = {**(global_cfg.get("qwen3") or {}), **(per_voice_cfg.get("qwen3") or {})}

        # Resolve emotion reference audio (per-voice emotions/<key>.wav > config > global)
        emo_audio_path: Optional[Path] = None
        custom_wav = voice_dir / "emotions" / f"{key}.wav"
        if custom_wav.is_file():
            emo_audio_path = custom_wav
        elif idx_cfg.get("emo_audio"):
            candidate = self.voices_dir / str(idx_cfg["emo_audio"])
            if candidate.is_file():
                emo_audio_path = candidate

        emo_alpha = float(idx_cfg.get("emo_alpha", 0.0 if key == "neutral" else 0.7))
        emo_text = str(idx_cfg.get("emo_text", "") or "")
        emo_vector = idx_cfg.get("emo_vector", None)
        qwen_instruct = str(qwen_cfg.get("instruct", "") or "")

        # If user passed a free-form Chinese emotion not in yaml, pass it as text/instruct directly!
        if key not in self._global_emotions and not per_voice_cfg and key != "neutral":
            if not emo_text:
                emo_text = f"用{key}的语气说话"
            if not qwen_instruct:
                qwen_instruct = f"用{key}的语气说话"

        return ResolvedEmotion(
            key=key,
            label=str(global_cfg.get("label", key)),
            indextts2_emo_audio=emo_audio_path,
            indextts2_emo_alpha=emo_alpha,
            indextts2_emo_text=emo_text,
            indextts2_emo_vector=emo_vector,
            qwen3_instruct=qwen_instruct,
        )

    def save_designed_voice(
        self,
        voice_id: str,
        wav_path: Path,
        name: str,
        description: str,
        ref_text: str,
        default_engine: str = DEFAULT_ENGINE,
        gender: str = "unknown",
        tags: Optional[List[str]] = None,
    ) -> VoiceInfo:
        target_dir = self.voices_dir / voice_id
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_wav = target_dir / "ref.wav"
        shutil.copy2(wav_path, dest_wav)

        meta = {
            "id": voice_id,
            "name": name or voice_id,
            "description": description,
            "default_engine": default_engine,
            "gender": gender,
            "tags": tags or ["designed"],
            "ref_audio": "ref.wav",
            "ref_text": ref_text,
        }
        (target_dir / "meta.yaml").write_text(
            yaml.safe_dump(meta, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        self.reload()
        return self._voices[voice_id]
