#!/usr/bin/env python
# coding: utf-8
# 本地离线语音服务类定义（仅保留 Local_TTS_engine 与 Beats_engine）

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
import pydub
import requests
import yaml

from .Regexs import RE_label
from .Exceptions import SynthesisError, WarningPrint

# 仅保留 Beats 节奏音所需的内置表（若不存在则安全兜底）
try:
    _raw_voice_lib = pd.read_csv('./assets/voice_volume.tsv', sep='\t').set_index('Voice')
    voice_lib = _raw_voice_lib[_raw_voice_lib['service'] == 'Beats'].copy()
except Exception:
    voice_lib = pd.DataFrame(columns=['service', 'primary_lang', 'description_zh', 'description_en', 'avaliable_volume'])


def speechrate_to_speed(value: int) -> float:
    """Convert legacy SpeechRate (-500..500) to human speed multiplier (0.5x..2.0x)."""
    try:
        v = float(value)
    except Exception:
        return 1.0
    if v == 0:
        return 1.0
    if v > 0:
        return round(min(2.0, 1.0 + v / 500.0), 2)
    return round(max(0.5, 1.0 + v / 1000.0), 2)


def speed_to_speechrate(speed: float) -> int:
    """Convert human speed multiplier (0.5x..2.0x) back to legacy SpeechRate int (-500..500)."""
    s = max(0.5, min(2.0, float(speed)))
    if abs(s - 1.0) < 0.005:
        return 0
    if s > 1.0:
        return int(round((s - 1.0) * 500))
    return int(round((s - 1.0) * 1000))


def format_voice_display(voice: str, speech_rate: int = 0) -> str:
    """Format character voice spec into a concise human-readable label."""
    v = str(voice or '').strip()
    if not v or v == 'NA':
        return '无'
    speed = speechrate_to_speed(speech_rate)
    speed_tag = f" · {speed:.2g}x" if abs(speed - 1.0) >= 0.02 else ''
    if v.startswith('Beats::'):
        return f"节奏音:{v[7:]}"
    try:
        eng, vid, emo = parse_local_voice_spec(v, default_engine=Local_TTS_engine.DEFAULT_ENGINE)
        emo_tag = f"#{emo}" if emo and emo != 'neutral' else ''
        return f"{vid}{emo_tag} [{eng}]{speed_tag}"
    except Exception:
        return f"{v}{speed_tag}"


def _scan_local_voices_dir() -> List[Dict]:
    """Scan local voices/ directory directly so VoiceChooser works even when tts_server is offline."""
    candidates = [
        Path(__file__).resolve().parents[2] / 'voices',
        Path.cwd() / 'voices',
        Path.cwd().parent / 'voices',
    ]
    voices_dir = None
    for c in candidates:
        if c.is_dir():
            voices_dir = c
            break
    if voices_dir is None:
        return []

    results: List[Dict] = []
    for entry in sorted(voices_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith('_') or entry.name.startswith('.'):
            continue
        meta_path = entry / 'meta.yaml'
        meta = {}
        if meta_path.is_file():
            try:
                with open(meta_path, 'r', encoding='utf-8') as f:
                    meta = yaml.safe_load(f) or {}
            except Exception:
                meta = {}
        ref_audio_name = meta.get('ref_audio', 'ref.wav')
        ref_path = entry / ref_audio_name
        results.append({
            'id': entry.name,
            'name': meta.get('name', entry.name),
            'description': meta.get('description', ''),
            'default_engine': meta.get('default_engine', 'qwen3'),
            'tags': meta.get('tags', []),
            'has_ref_audio': ref_path.is_file(),
            'ref_audio': str(ref_path) if ref_path.is_file() else '',
        })
    return results


def parse_local_voice_spec(
    voice_str: str,
    default_engine: str = 'indextts2',
) -> Tuple[str, str, str]:
    """Parse a LocalTTS voice specification into (engine, voice_id, emotion).

    Supported formats:
      - 'Local::indextts2:uncle_detective:panic' -> ('indextts2', 'uncle_detective', 'panic')
      - 'Local::indextts2:uncle_detective'       -> ('indextts2', 'uncle_detective', 'neutral')
      - 'Local::uncle_detective#panic'           -> (default_engine, 'uncle_detective', 'panic')
      - 'Local::uncle_detective'                 -> (default_engine, 'uncle_detective', 'neutral')
      - 'uncle_detective#panic'                  -> (default_engine, 'uncle_detective', 'panic')
      - 'uncle_detective'                        -> (default_engine, 'uncle_detective', 'neutral')
    """
    raw = str(voice_str).strip()
    if raw.lower().startswith('local::'):
        raw = raw[7:].strip()

    engine = default_engine
    emotion = 'neutral'

    # Handle optional #emotion suffix first
    if '#' in raw:
        raw, emo_part = raw.split('#', 1)
        if emo_part.strip():
            emotion = emo_part.strip()

    # Handle colon-separated engine:voice[:emotion]
    parts = [p.strip() for p in raw.split(':') if p.strip()]
    if len(parts) == 1:
        voice_id = parts[0]
    elif len(parts) == 2:
        if parts[0].lower() in ('indextts2', 'qwen3'):
            engine, voice_id = parts[0].lower(), parts[1]
        else:
            voice_id, emotion = parts[0], parts[1]
    elif len(parts) >= 3:
        engine, voice_id, emotion = parts[0].lower(), parts[1], parts[2]
    else:
        raise ValueError(f"Invalid LocalTTS voice spec: '{voice_str}'")

    return engine, voice_id, emotion


class TTS_engine:
    counter = 0
    masked_symbol = []

    def __init__(self, name='unnamed', voice='', speech_rate=0, pitch_rate=0, aformat='wav', balance: float = None):
        self.ID = name
        self.voice = voice
        self.aformat = aformat
        self.balance = 0 if balance is None else balance

    def start(self, text, ofile):
        pass

    def linear_mapping(self, value):
        if value == 0:
            return 1.0
        elif value > 0:
            return 1.0 + value / 500.0
        else:
            return 1.0 + value / 1000.0

    def print_success(self, text, ofile):
        self.__class__.counter += 1
        print_text = (text[0:10] + '...') if len(text) >= 10 else text
        print("[{0}({1})]: {2} -> '{3}'".format(self.ID, self.voice, print_text, ofile))

    def clean_ts(self, text):
        text = RE_label.sub('', text).replace('^', '').replace('#', '')
        for symbol in self.masked_symbol:
            text = text.replace(symbol, '')
        return text

    def volume_balance(self, ifile):
        if not self.balance:
            return
        audio_original = pydub.AudioSegment.from_wav(file=ifile)
        audio_balanced = audio_original + self.balance
        audio_balanced.export(ifile, format="wav")

    def silence_slicer(self, ifile):
        """Trim leading and trailing silence and apply optional volume balance."""
        try:
            input_au = pydub.AudioSegment.from_wav(ifile)
            input_au_array = np.abs(np.asarray(input_au.get_array_of_samples()))
            windows = max(1, input_au.frame_rate // 10)
            n_windows = int(input_au.frame_count() // windows + 1)
            is_silence = np.zeros(n_windows, dtype=bool)
            threshold = 20
            for i in range(n_windows):
                seg = input_au_array[i * windows : (i + 1) * windows]
                if len(seg) > 0 and seg.mean() > threshold:
                    is_silence[i] = True
            nonzero = np.where(is_silence)[0]
            if len(nonzero) == 0:
                return -1
            first_idx, last_idx = int(nonzero[0]), int(nonzero[-1])
            sliced = input_au.get_sample_slice(
                start_sample=first_idx * windows,
                end_sample=(last_idx + 1) * windows,
            )
            if self.balance:
                sliced = sliced + self.balance
            sliced.export(ifile, format='wav')
            return sliced.frame_count()
        except Exception as E:
            print(WarningPrint('BadClip', ifile, E))
            return -1


class Local_TTS_engine(TTS_engine):
    """HTTP client for the local dual-engine TTS server (IndexTTS2 / Qwen3-TTS)."""

    SERVER_URL = 'http://127.0.0.1:9880'
    DEFAULT_ENGINE = 'indextts2'
    TIMEOUT = 300

    def __init__(
        self,
        name: str = 'unnamed',
        voice: str = '',
        speech_rate: int = 0,
        pitch_rate: int = 0,
        aformat: str = 'wav',
        balance: float = None,
    ):
        super().__init__(
            name=name,
            voice=voice,
            speech_rate=speech_rate,
            pitch_rate=pitch_rate,
            aformat=aformat,
            balance=0 if balance is None else balance,
        )
        self.engine, self.voice_id, self.default_emotion = parse_local_voice_spec(
            voice, default_engine=Local_TTS_engine.DEFAULT_ENGINE
        )
        self.voice = f"{self.engine}:{self.voice_id}:{self.default_emotion}"
        self.speech_rate = int(speech_rate)
        self.speed = round(max(0.5, min(2.0, self.linear_mapping(self.speech_rate))), 3)

    def start(
        self,
        text: str,
        ofile: str,
        emotion: Optional[str] = None,
        seed: Optional[int] = None,
    ):
        emo = emotion or self.default_emotion or 'neutral'
        payload = {
            'text': text,
            'voice': self.voice_id,
            'engine': self.engine,
            'emotion': emo,
            'speed': self.speed,
            'seed': seed,
            'use_cache': True,
        }
        url = f"{Local_TTS_engine.SERVER_URL.rstrip('/')}/tts"
        print(
            f"[LocalTTS] -> POST {url} | 角色={self.ID} | 引擎={self.engine} | 音色={self.voice_id} | "
            f"情绪={emo} | 语速={self.speed}x | seed={seed} | 文本={text[:40]}"
        )
        try:
            resp = requests.post(url, json=payload, timeout=Local_TTS_engine.TIMEOUT)
        except requests.exceptions.ConnectionError as exc:
            raise RuntimeError(
                f"无法连接本地 TTS 服务 ({url})，请先启动 tts_server！"
            ) from exc

        if resp.status_code != 200:
            try:
                detail = resp.json().get('detail', resp.text)
            except Exception:
                detail = resp.text
            detail_str = str(detail)[:300]
            print(
                f"[LocalTTS ERROR] HTTP {resp.status_code} | 角色={self.ID} | 引擎={self.engine} | "
                f"音色={self.voice_id} | 情绪={emo} | 详情={detail_str}"
            )
            raise RuntimeError(
                f"LocalTTS HTTP {resp.status_code} (引擎={self.engine}, 音色={self.voice_id}, 情绪={emo}): {detail_str}"
            )

        os.makedirs(os.path.dirname(os.path.abspath(ofile)), exist_ok=True)
        with open(ofile, 'wb') as fp:
            fp.write(resp.content)

        if os.path.getsize(ofile) <= 128:
            raise RuntimeError(f"LocalTTS returned empty audio for: {text[:20]}")

        self.silence_slicer(ofile)
        cache_hit = resp.headers.get("X-Cache-Hit") == "1"
        dur_hdr = resp.headers.get("X-Duration", "?")
        cache_tag = " [cache]" if cache_hit else ""
        print(
            f"[LocalTTS OK] 角色={self.ID} | 引擎={self.engine} | 音色={self.voice_id} | 情绪={emo} | "
            f"时长={dur_hdr}s{cache_tag} -> {os.path.basename(ofile)}"
        )
        self.print_success(text=f"[{emo}]{cache_tag} {text}", ofile=ofile)

    @classmethod
    def check_health(cls) -> Optional[Dict]:
        try:
            resp = requests.get(f"{cls.SERVER_URL.rstrip('/')}/health", timeout=3)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return None

    @classmethod
    def fetch_voices(cls) -> List[Dict]:
        local_map = {v['id']: v for v in _scan_local_voices_dir()}
        try:
            resp = requests.get(f"{cls.SERVER_URL.rstrip('/')}/voices", timeout=3)
            if resp.status_code == 200:
                server_voices = resp.json().get('voices', [])
                for v in server_voices:
                    vid = v.get('id')
                    if vid in local_map and not v.get('ref_audio'):
                        v['ref_audio'] = local_map[vid].get('ref_audio', '')
                if server_voices:
                    return server_voices
        except Exception:
            pass
        return list(local_map.values())

    @classmethod
    def fetch_emotions(cls, voice_id: Optional[str] = None) -> List[Dict]:
        try:
            params = {'voice': voice_id} if voice_id else None
            resp = requests.get(
                f"{cls.SERVER_URL.rstrip('/')}/emotions", params=params, timeout=5
            )
            if resp.status_code == 200:
                return resp.json().get('emotions', [])
        except Exception:
            pass
        return [
            {'key': 'neutral', 'label': '平静'},
            {'key': 'happy', 'label': '开心'},
            {'key': 'angry', 'label': '愤怒'},
            {'key': 'sad', 'label': '悲伤'},
            {'key': 'panic', 'label': '惊恐'},
            {'key': 'whisper', 'label': '低语'},
            {'key': 'sarcastic', 'label': '吐槽'},
            {'key': 'serious', 'label': '严肃'},
        ]


# 节奏音（保留，无需云端依赖）
class Beats_engine(TTS_engine):
    voice_list = {
        'dadada': './assets/beats/da.wav',
        'dududu': './assets/beats/dang.wav',
        'kakaka': './assets/beats/ka.wav',
        'zizizi': './assets/beats/zi.wav',
    }

    def __init__(self, name='unnamed', voice='dadada', aformat='wav', frame_rate: int = 30, medias: dict = None, balance: float = None) -> None:
        self.ID = name
        self.voice = voice
        self.aformat = aformat
        self.frame_rate: int = frame_rate
        self.time_unit: float = 0.0
        if voice in self.voice_list:
            self.unit: pydub.AudioSegment = pydub.AudioSegment.from_file(self.voice_list[self.voice])
        elif voice.startswith('SE-'):
            if voice[3:] in medias.get_type('audio'):
                self.unit: pydub.AudioSegment = medias.instance_execute(medias.struct[voice[3:]]).recode()
            else:
                raise SynthesisError('BeatsNoSE', voice[3:])

    def tx_method_specify(self, tx_method: dict) -> None:
        if tx_method['method'] != 'w2w' or tx_method['method_dur'] == 0:
            self.time_unit = 0
        else:
            self.time_unit: float = tx_method['method_dur'] / self.frame_rate

    def start(self, text: str, ofile: str):
        self.ofile = ofile
        this_Track = pydub.AudioSegment.silent(
            duration=int(len(text) * self.time_unit * 1000 + 1),
            frame_rate=48000,
        )
        if self.time_unit != 0:
            for idx, word in enumerate(text):
                if word.isalnum():
                    this_Track = this_Track.overlay(
                        seg=self.unit,
                        position=int(idx * self.time_unit * 1000),
                    )
        self.print_success(text=text, ofile=ofile)
        this_Track.export(ofile, format='wav')
