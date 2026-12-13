#!/usr/bin/env python
# coding: utf-8
"""Bridge between Python FastAPI backend (`studio_server`) and Rust native engine (`trpg_core`).

Automatically uses the compiled Rust `.pyd` extension when available and falls back
gracefully to pure-Python helpers if not yet built.
"""

from __future__ import annotations

import json
import os
import re
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys

from studio_server.log_hub import log_hub

_PREBUILT_RUST = Path(__file__).resolve().parent.parent / "prebuilt_rust"
if _PREBUILT_RUST.is_dir() and str(_PREBUILT_RUST) not in sys.path:
    sys.path.insert(0, str(_PREBUILT_RUST))

try:
    import trpg_core  # type: ignore

    RUST_AVAILABLE = True
    _INFO = trpg_core.engine_info()
    log_hub.emit(
        f"已加载原生 Rust 内核 v{_INFO.get('version', '0.1.0')} (threads={_INFO.get('threads', '?')})",
        level="INFO",
        source="RustCore",
    )
except Exception as exc:  # pragma: no cover - pure-Python fallback path
    trpg_core = None
    RUST_AVAILABLE = False
    _INFO = {"engine": "Python", "version": "fallback", "threads": 1, "reason": str(exc)}
    log_hub.emit(f"未检测到 Rust 扩展模块 trpg_core，当前使用 Python 兜底模式 ({exc})", level="WARN", source="RustCore")


def get_engine_info() -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        info = dict(trpg_core.engine_info())
        info["rust_available"] = True
        return info
    return {**_INFO, "rust_available": False}


def analyze_rgl(
    text: str,
    known_chars: Optional[List[str]] = None,
    known_medias: Optional[List[str]] = None,
    fps: int = 30,
    speech_speed: int = 600,
    pause_frames: int = 30,
) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        raw_json = trpg_core.analyze_rgl(
            text,
            known_chars=known_chars,
            known_medias=known_medias,
            fps=int(fps or 30),
            speech_speed=int(speech_speed or 600),
            pause_frames=int(pause_frames or 30),
        )
        return json.loads(raw_json)

    # Pure-Python fallback
    t0 = time.perf_counter()
    lines = text.splitlines()
    dialogs = sum(1 for l in lines if l.startswith("["))
    pending = sum(1 for l in lines if l.startswith("[") and "{*}" in l)
    comments = sum(1 for l in lines if l.startswith("#"))
    blanks = sum(1 for l in lines if not l.strip())
    cmds = len(lines) - dialogs - comments - blanks
    est_sec = round(dialogs * 2.5, 2)
    return {
        "ok": True,
        "engine": "Python",
        "version": "fallback",
        "compile_ms": round((time.perf_counter() - t0) * 1000, 1),
        "line_count": len(lines),
        "char_count": len(text),
        "non_ws_char_count": len(re.sub(r"\s+", "", text)),
        "dialog_count": dialogs,
        "command_count": max(0, cmds),
        "comment_count": comments,
        "blank_count": blanks,
        "pending_tts_count": pending,
        "estimated_frames": int(est_sec * max(1, fps)),
        "estimated_duration_sec": est_sec,
        "error_count": 0,
        "warning_count": 0,
        "total_diagnostics": 0,
        "diagnostics": [],
        "character_counts": {},
        "referenced_medias": [],
    }


def compile_sparse_timeline(
    text: str,
    fps: int = 30,
    speech_speed: int = 600,
    pause_frames: int = 30,
) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        return json.loads(
            trpg_core.compile_sparse_timeline(
                text,
                fps=int(fps or 30),
                speech_speed=int(speech_speed or 600),
                pause_frames=int(pause_frames or 30),
            )
        )
    a = analyze_rgl(text, fps=fps, speech_speed=speech_speed, pause_frames=pause_frames)
    return {
        "ok": True,
        "engine": "Python",
        "compile_ms": a["compile_ms"],
        "fps": fps,
        "total_frames": a["estimated_frames"],
        "total_duration_sec": a["estimated_duration_sec"],
        "segment_count": 0,
        "segments": [],
    }


def get_storyboard_slice(
    text: str,
    offset: int = 0,
    limit: int = 200,
    query: str = "",
    filter_mode: str = "all",
    fps: int = 30,
) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        return json.loads(
            trpg_core.get_storyboard_slice(
                text,
                offset=max(0, int(offset)),
                limit=max(1, int(limit or 200)),
                query=query or "",
                filter_mode=filter_mode or "all",
                fps=int(fps or 30),
            )
        )
    # Pure-Python fallback
    from core.ScriptParser import RplGenLog
    from studio_server.app import _script_struct_to_rows

    t0 = time.perf_counter()
    log = RplGenLog(string_input=text)
    rows = _script_struct_to_rows(log.struct)
    q = (query or "").strip().lower()
    if filter_mode == "dialogue":
        rows = [r for r in rows if r.get("type") == "dialog"]
    elif filter_mode == "pending_tts":
        rows = [r for r in rows if r.get("type") == "dialog" and r.get("pending_tts")]
    elif filter_mode == "command":
        rows = [r for r in rows if r.get("type") not in ("dialog", "comment", "blank")]
    if q:
        rows = [
            r
            for r in rows
            if q in str(r.get("speaker", "")).lower()
            or q in str(r.get("content", "")).lower()
            or q in str(r.get("target", "")).lower()
        ]
    sliced = rows[offset : offset + limit]
    return {
        "ok": True,
        "engine": "Python",
        "compile_ms": round((time.perf_counter() - t0) * 1000, 1),
        "total_lines": len(text.splitlines()),
        "filtered_count": len(rows),
        "offset": offset,
        "limit": limit,
        "dialog_count": sum(1 for r in rows if r.get("type") == "dialog"),
        "pending_tts_count": sum(1 for r in rows if r.get("pending_tts")),
        "error_count": 0,
        "estimated_duration_sec": 0.0,
        "rows": sliced,
    }


def search_rgl(
    text: str,
    query: str,
    is_regex: bool = False,
    case_sensitive: bool = False,
    limit: int = 500,
) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        return json.loads(
            trpg_core.search_rgl(
                text,
                query=query,
                is_regex=bool(is_regex),
                case_sensitive=bool(case_sensitive),
                limit=int(limit or 500),
            )
        )
    t0 = time.perf_counter()
    flags = 0 if case_sensitive else re.IGNORECASE
    pat = re.compile(query if is_regex else re.escape(query), flags)
    matches = []
    total = 0
    for idx, ln in enumerate(text.splitlines(), 1):
        for m in pat.finditer(ln):
            total += 1
            if len(matches) < limit:
                matches.append({"line": idx, "col": m.start() + 1, "end_col": m.end() + 1, "preview": ln[:120]})
    return {
        "ok": True,
        "engine": "Python",
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        "total_matches": total,
        "truncated": total > len(matches),
        "matches": matches,
    }


def scan_pending_tts(text: str) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        return json.loads(trpg_core.scan_pending_tts(text))
    return {"ok": True, "engine": "Python", "elapsed_ms": 0.0, "total_pending": 0, "items": []}


def probe_audio_durations(paths: List[str]) -> Dict[str, float]:
    if RUST_AVAILABLE and trpg_core is not None:
        return dict(trpg_core.probe_audio_durations(paths))
    out: Dict[str, float] = {}
    for p in paths:
        try:
            if p.lower().endswith(".wav") and os.path.isfile(p):
                with wave.open(p, "rb") as wf:
                    out[p] = round(wf.getnframes() / float(wf.getframerate() or 1), 3)
            else:
                out[p] = 0.0
        except Exception:
            out[p] = 0.0
    return out


def parse_trpg_log(
    raw_text: str,
    add_tts_marker: bool = True,
    split_long_lines: bool = True,
    max_line_chars: int = 65,
    speaker_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    if RUST_AVAILABLE and trpg_core is not None:
        raw_json = trpg_core.parse_trpg_log(
            raw_text,
            add_tts_marker=bool(add_tts_marker),
            split_long=bool(split_long_lines),
            max_line_chars=int(max_line_chars or 65),
            speaker_overrides=speaker_overrides,
        )
        return json.loads(raw_json)

    from trpg_mcp.log_parser import parse_trpg_log as py_parse_log

    return py_parse_log(
        raw_text=raw_text,
        add_tts_marker=add_tts_marker,
        split_long_lines=split_long_lines,
        max_line_chars=max_line_chars,
        speaker_overrides=speaker_overrides,
    )
