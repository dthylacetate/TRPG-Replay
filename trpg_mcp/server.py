#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay MCP Server.

Exposes headless project management, RGL script parsing/validation,
local voice library inspection/design, and local TTS batch/single-line synthesis
to any MCP-compatible AI Agent (Antigravity, Cursor, Claude Code, etc.).
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from .log_parser import parse_trpg_log  # noqa: E402
except ImportError:
    from log_parser import parse_trpg_log  # noqa: E402

# Prevent pygame and replay_app prints from polluting MCP stdio JSON-RPC stdout
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import requests
try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

# Ensure replay_app is importable and its relative ./assets & ffmpeg paths resolve cleanly
REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
BIN_DIR = REPO_ROOT / "bin"
os.environ["PATH"] = f"{BIN_DIR}{os.pathsep}{REPLAY_APP_DIR}{os.pathsep}{os.environ.get('PATH', '')}"
if str(REPLAY_APP_DIR) not in sys.path:
    sys.path.insert(0, str(REPLAY_APP_DIR))

_ORIG_CWD = os.getcwd()
os.chdir(str(REPLAY_APP_DIR))
with redirect_stdout(sys.stderr):
    from core.FilePaths import Filepath  # noqa: E402
    from core.Medias import MediaObj  # noqa: E402
    from core.OutputType import ExportVideo, ExportXML, OutputMediaType  # noqa: E402
    from core.ProjConfig import Config, preference  # noqa: E402
    from core.ScriptParser import CharTable, MediaDef, RplGenLog  # noqa: E402
    from core.SpeechSynth import SpeechSynthesizer  # noqa: E402
    from core.TTSengines import (  # noqa: E402
        Local_TTS_engine,
        format_voice_display,
        speechrate_to_speed,
        speed_to_speechrate,
    )
os.chdir(_ORIG_CWD)

TTS_SERVER_URL = os.environ.get("TRPG_TTS_URL", "http://127.0.0.1:9880").rstrip("/")
Local_TTS_engine.SERVER_URL = TTS_SERVER_URL

mcp = _MCPServer(
    "trpg-replay",
    instructions=(
        "Local TRPG Replay Studio MCP Server. "
        "Use these tools to inspect/edit .rgpj projects, write and validate RGL scripts, "
        "manage local Chinese voice presets, design new voices, and batch/single-line synthesize TTS audio."
    ),
)


@contextmanager
def _project_context(project_path: str):
    """Switch cwd to replay_app and set Filepath.Mediapath to the .rgpj directory."""
    proj_file = Path(project_path).expanduser().resolve()
    if not proj_file.is_file():
        raise FileNotFoundError(f"Project file not found: {proj_file}")

    old_cwd = os.getcwd()
    old_mediapath = getattr(Filepath, "Mediapath", None)
    try:
        os.chdir(str(REPLAY_APP_DIR))
        Filepath.Mediapath = str(proj_file.parent).replace("\\", "/")
        with redirect_stdout(sys.stderr):
            yield proj_file
    finally:
        os.chdir(old_cwd)
        Filepath.Mediapath = old_mediapath


def _load_rgpj(proj_file: Path) -> Dict[str, Any]:
    with open(proj_file, "r", encoding="utf-8") as fp:
        return json.load(fp)


def _save_rgpj(proj_file: Path, data: Dict[str, Any]) -> None:
    tmp_path = proj_file.with_suffix(".rgpj.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=4)
    tmp_path.replace(proj_file)


def _build_runtime_objects(data: Dict[str, Any]):
    import pygame
    import pygame.freetype

    if not pygame.get_init():
        pygame.init()
    if not pygame.font.get_init():
        pygame.font.init()
    if not pygame.freetype.get_init():
        pygame.freetype.init()
    if not pygame.mixer.get_init():
        try:
            pygame.mixer.init()
        except Exception:
            pass
    mediadef = MediaDef(dict_input=data.get("mediadef", {}))
    chartab = CharTable(dict_input=data.get("chartab", {}))
    return mediadef, chartab


def _normalize_line_index(script_struct: Dict[str, Any], line_index: str | int) -> str:
    key = str(line_index)
    if key in script_struct:
        return key
    raise KeyError(
        f"Line index '{key}' not found in script. Available indices: "
        f"0..{max((int(k) for k in script_struct.keys() if k.isdigit()), default=0)}"
    )


# ---------------------------------------------------------------------------
# Voice Library & TTS Server Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def tts_server_status() -> Dict[str, Any]:
    """Check whether the local dual-engine TTS server (IndexTTS2 / Qwen3-TTS) is running and inspect GPU VRAM status."""
    health = Local_TTS_engine.check_health()
    if health is None:
        return {
            "online": False,
            "server_url": TTS_SERVER_URL,
            "hint": "Local TTS server is offline. Start it via 1_启动本地TTS服务.bat before synthesizing.",
        }
    return {"online": True, "server_url": TTS_SERVER_URL, "health": health}


@mcp.tool()
def unload_tts_models() -> Dict[str, Any]:
    """Unload TTS models from GPU VRAM on the local TTS server to free memory."""
    try:
        resp = requests.post(f"{TTS_SERVER_URL}/unload", timeout=15)
        resp.raise_for_status()
        return {"ok": True, "response": resp.json()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def list_voices() -> Dict[str, Any]:
    """List all available local voices in voices/ (works even when tts_server is offline)."""
    voices = Local_TTS_engine.fetch_voices()
    return {
        "count": len(voices),
        "voices": [
            {
                "id": v.get("id"),
                "name": v.get("name"),
                "description": v.get("description", ""),
                "default_engine": v.get("default_engine", "qwen3"),
                "tags": v.get("tags", []),
                "has_ref_audio": v.get("has_ref_audio", False),
            }
            for v in voices
        ],
    }


@mcp.tool()
def list_emotions(voice_id: Optional[str] = None) -> Dict[str, Any]:
    """List all supported emotion labels for inline script annotations like [角色#惊恐] or [角色#低语,seed=2]."""
    emotions = Local_TTS_engine.fetch_emotions(voice_id)
    return {"count": len(emotions), "emotions": emotions}


@mcp.tool()
def design_voice(
    voice_id: str,
    name: str,
    instruct: str,
    sample_text: str,
    description: str = "",
    default_engine: str = "qwen3",
) -> Dict[str, Any]:
    """Create a brand-new local voice preset using Qwen3-TTS VoiceDesign and save it into voices/<voice_id>/."""
    payload = {
        "voice_id": voice_id,
        "name": name,
        "instruct": instruct,
        "sample_text": sample_text,
        "description": description or instruct,
        "default_engine": default_engine,
    }
    try:
        resp = requests.post(f"{TTS_SERVER_URL}/voice_design", json=payload, timeout=300)
        if resp.status_code != 200:
            return {"ok": False, "status_code": resp.status_code, "detail": resp.text}
        return {"ok": True, "result": resp.json()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Project & Character Inspection / Editing Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def inspect_project(project_path: str) -> Dict[str, Any]:
    """Inspect a .rgpj TRPG-Replay project: config, characters, categorized media assets, and script list."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        cfg = data.get("config", {})
        chartab = data.get("chartab", {})
        mediadef = data.get("mediadef", {})
        logfile = data.get("logfile", {})

        media_by_type: Dict[str, List[str]] = {}
        for mname, mval in mediadef.items():
            if not isinstance(mval, dict):
                continue
            mtype = mval.get("type", "unknown")
            if mtype in ("comment", "blank"):
                continue
            media_by_type.setdefault(mtype, []).append(mname)

        characters = []
        for ckey, cval in chartab.items():
            if not isinstance(cval, dict):
                continue
            characters.append(
                {
                    "key": ckey,
                    "name": cval.get("Name"),
                    "subtype": cval.get("Subtype"),
                    "animation": cval.get("Animation"),
                    "bubble": cval.get("Bubble"),
                    "voice": cval.get("Voice"),
                    "voice_display": format_voice_display(
                        cval.get("Voice", ""), cval.get("SpeechRate", 0)
                    ),
                    "speed": speechrate_to_speed(cval.get("SpeechRate", 0)),
                }
            )

        scripts = [
            {"name": sname, "line_count": len(sval) if isinstance(sval, dict) else 0}
            for sname, sval in logfile.items()
        ]

        return {
            "project_path": str(proj_file),
            "name": cfg.get("Name", proj_file.stem),
            "resolution": f"{cfg.get('Width', 1920)}x{cfg.get('Height', 1080)}",
            "frame_rate": cfg.get("frame_rate", 30),
            "character_count": len(characters),
            "characters": characters,
            "media_by_type": media_by_type,
            "scripts": scripts,
        }


@mcp.tool()
def upsert_character(
    project_path: str,
    name: str,
    subtype: str = "default",
    animation: Optional[str] = None,
    bubble: Optional[str] = None,
    voice_id: Optional[str] = None,
    engine: str = "qwen3",
    default_emotion: str = "neutral",
    speed: float = 1.0,
) -> Dict[str, Any]:
    """Create or update a character (or subtype) in a .rgpj project using human-friendly voice_id & speed multiplier."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        chartab = data.setdefault("chartab", {})
        ckey = f"{name}.{subtype}"
        existing = chartab.get(ckey, {})

        voice_expr = existing.get("Voice", "NA")
        if voice_id is not None:
            vid = voice_id.strip()
            if not vid or vid == "NA":
                voice_expr = "NA"
            elif vid.lower().startswith("local::") or vid.startswith("Beats::"):
                voice_expr = vid
            else:
                emo = (default_emotion or "neutral").strip()
                eng = (engine or "qwen3").strip().lower()
                voice_expr = (
                    f"Local::{eng}:{vid}:{emo}" if emo != "neutral" else f"Local::{eng}:{vid}"
                )

        updated = dict(existing)
        updated["Name"] = name
        updated["Subtype"] = subtype
        updated["Animation"] = animation if animation is not None else existing.get("Animation", "NA")
        updated["Bubble"] = bubble if bubble is not None else existing.get("Bubble", "NA")
        updated["Voice"] = voice_expr
        updated["SpeechRate"] = speed_to_speechrate(speed)
        updated["PitchRate"] = 0

        # Ensure any custom columns present on other characters exist with default 'NA'
        std_cols = {"Name", "Subtype", "Animation", "Bubble", "Voice", "SpeechRate", "PitchRate"}
        custom_cols = set()
        for cval in chartab.values():
            if isinstance(cval, dict):
                custom_cols.update(k for k in cval.keys() if k not in std_cols)
        for col in custom_cols:
            updated.setdefault(col, "NA")

        chartab[ckey] = updated
        _save_rgpj(proj_file, data)
        return {
            "ok": True,
            "character_key": ckey,
            "character": updated,
            "voice_display": format_voice_display(updated["Voice"], updated["SpeechRate"]),
        }


# ---------------------------------------------------------------------------
# RGL Script Read / Write / Validate Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def read_script(project_path: str, script_name: str, with_line_numbers: bool = True) -> Dict[str, Any]:
    """Export a script from a .rgpj project as human-readable RGL text."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }
        rgl = RplGenLog(dict_input=logfile[script_name])
        raw_text = rgl.export()
        lines = raw_text.splitlines()
        if with_line_numbers:
            numbered = "\n".join(f"{idx}: {line}" for idx, line in enumerate(lines))
        else:
            numbered = raw_text
        return {
            "ok": True,
            "script_name": script_name,
            "line_count": len(lines),
            "rgl_text": numbered,
        }


@mcp.tool()
def write_script(
    project_path: str,
    script_name: str,
    rgl_text: str,
    validate_only: bool = False,
) -> Dict[str, Any]:
    """Parse and validate an RGL script string against the project's characters/media, then save it into .rgpj."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        try:
            rgl = RplGenLog(string_input=rgl_text)
        except Exception as exc:
            return {
                "ok": False,
                "stage": "syntax_parse",
                "error": str(exc),
            }

        # Validate against project's MediaDef & CharTable
        validation = _validate_rgl_against_project(data, rgl)
        if not validation["ok"]:
            return {
                "ok": False,
                "stage": "semantic_validate",
                "errors": validation["errors"],
                "warnings": validation["warnings"],
            }

        if not validate_only:
            data.setdefault("logfile", {})[script_name] = rgl.struct
            _save_rgpj(proj_file, data)

        return {
            "ok": True,
            "saved": not validate_only,
            "script_name": script_name,
            "line_count": len(rgl.struct),
            "warnings": validation["warnings"],
        }


@mcp.tool()
def validate_project_script(project_path: str, script_name: str) -> Dict[str, Any]:
    """Validate an existing script inside a .rgpj project (checks syntax, character/media references, and timeline execution)."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }
        rgl = RplGenLog(dict_input=logfile[script_name])
        res = _validate_rgl_against_project(data, rgl)
        res["script_name"] = script_name
        res["line_count"] = len(rgl.struct)
        return res


def _validate_rgl_against_project(data: Dict[str, Any], rgl: RplGenLog) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    chartab_dict = data.get("chartab", {})
    mediadef_dict = data.get("mediadef", {})

    # 1. Static reference checks
    for line_no, sec in rgl.struct.items():
        if not isinstance(sec, dict):
            continue
        stype = sec.get("type")
        if stype == "dialog":
            for _, ch in (sec.get("charactor_set") or {}).items():
                cname = ch.get("name")
                csub = ch.get("subtype") or "default"
                full_key = f"{cname}.{csub}"
                if full_key not in chartab_dict:
                    if f"{cname}.default" in chartab_dict:
                        errors.append(
                            f"Line {line_no}: Character '{cname}' exists, but subtype '{csub}' is not defined."
                        )
                    else:
                        errors.append(
                            f"Line {line_no}: Undefined character '{full_key}'."
                        )
        elif stype == "background":
            bg_obj = sec.get("object")
            if bg_obj and bg_obj not in ("black", "white", "NA") and bg_obj not in mediadef_dict:
                errors.append(f"Line {line_no}: Undefined background media '{bg_obj}'.")
        elif stype == "bgm":
            bgm_obj = sec.get("value")
            if bgm_obj and bgm_obj not in ("stop", "NA") and not str(bgm_obj).startswith("'"):
                if bgm_obj not in mediadef_dict:
                    errors.append(f"Line {line_no}: Undefined BGM media '{bgm_obj}'.")

    # Check if script contains pending {*} TTS markers
    pending_tts_count = 0
    for sec in rgl.struct.values():
        if isinstance(sec, dict) and sec.get("type") == "dialog":
            sset = sec.get("sound_set") or {}
            if "{*}" in sset or (isinstance(sset.get("*"), dict) and not sset["*"].get("sound")):
                pending_tts_count += 1

    # 2. Full timeline execute check if static checks passed and no pending {*} markers
    timeline_frames = None
    if not errors:
        if pending_tts_count > 0:
            warnings.append(
                f"Script has {pending_tts_count} pending {{*}} TTS lines; run synthesize_script before timeline export."
            )
        else:
            try:
                mediadef, chartab = _build_runtime_objects(data)
                mediadef.execute()
                proj_cfg = Config(dict_input=data.get("config", {}))
                tl = rgl.execute(media_define=mediadef, char_table=chartab, config=proj_cfg)
                timeline_frames = len(tl) if tl is not None else None
            except Exception as exc:
                errors.append(f"Timeline execution error: {exc}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "timeline_frames": timeline_frames,
    }


# ---------------------------------------------------------------------------
# Local TTS Synthesis Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def synthesize_script(
    project_path: str,
    script_name: str,
    output_script_name: Optional[str] = None,
    audio_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Batch-synthesize all unvoiced dialogue lines in a project script using the local TTS server (engine-grouped)."""
    health = Local_TTS_engine.check_health()
    if health is None:
        return {
            "ok": False,
            "error": f"Local TTS server at {TTS_SERVER_URL} is offline. Start it first.",
        }

    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        out_dir = Path(audio_dir) if audio_dir else (proj_file.parent / "audio")
        out_dir.mkdir(parents=True, exist_ok=True)

        mediadef, chartab = _build_runtime_objects(data)
        rgl = RplGenLog(dict_input=logfile[script_name])

        try:
            proj_cfg = Config(dict_input=data.get("config", {}))
            out_dir_str = str(out_dir).replace("\\", "/").rstrip("/") + "/"
            synth = SpeechSynthesizer(
                rplgenlog=rgl,
                chartab=chartab,
                mediadef=mediadef,
                output_path=out_dir_str,
                config=proj_cfg,
            )
            flag = synth.execute()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Synthesis exception: {exc}",
                "traceback": traceback.format_exc(),
            }

        target_name = output_script_name or script_name
        data["logfile"][target_name] = synth.rgl.struct
        _save_rgpj(proj_file, data)

        return {
            "ok": flag == 0,
            "synth_flag": flag,
            "output_script_name": target_name,
            "audio_dir": str(out_dir),
            "synthesized_lines": Local_TTS_engine.counter,
        }


@mcp.tool()
def resynthesize_line(
    project_path: str,
    script_name: str,
    line_index: int,
    emotion: Optional[str] = None,
    seed: Optional[int] = None,
    text: Optional[str] = None,
    audio_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Re-synthesize a single dialogue line with a new emotion, seed, or revised text without re-running the whole script."""
    health = Local_TTS_engine.check_health()
    if health is None:
        return {
            "ok": False,
            "error": f"Local TTS server at {TTS_SERVER_URL} is offline. Start it first.",
        }

    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {"ok": False, "error": f"Script '{script_name}' not found."}

        script_struct = logfile[script_name]
        try:
            key = _normalize_line_index(script_struct, line_index)
        except KeyError as exc:
            return {"ok": False, "error": str(exc)}

        sec = script_struct[key]
        if sec.get("type") != "dialog":
            return {"ok": False, "error": f"Line {key} is type '{sec.get('type')}', not 'dialog'."}

        speaker_info = (sec.get("charactor_set") or {}).get("0")
        if not speaker_info:
            return {"ok": False, "error": f"Line {key} has no speaker defined."}

        if emotion is not None:
            speaker_info["emotion"] = emotion if emotion else None
        if seed is not None:
            speaker_info["seed"] = int(seed)
        if text is not None:
            sec["content"] = text

        ckey = f"{speaker_info['name']}.{speaker_info.get('subtype') or 'default'}"
        char_cfg = data.get("chartab", {}).get(ckey)
        if not char_cfg:
            return {"ok": False, "error": f"Character '{ckey}' not found in chartab."}

        voice_spec = char_cfg.get("Voice", "NA")
        if not voice_spec or voice_spec == "NA":
            return {"ok": False, "error": f"Character '{ckey}' has no Voice configured."}

        out_dir = Path(audio_dir) if audio_dir else (proj_file.parent / "audio")
        out_dir.mkdir(parents=True, exist_ok=True)
        seed_suffix = f"_s{speaker_info.get('seed')}" if speaker_info.get("seed") is not None else ""
        emo_suffix = f"_{speaker_info.get('emotion')}" if speaker_info.get("emotion") else ""
        out_wav = out_dir / f"line_{key}{emo_suffix}{seed_suffix}.wav"

        engine = Local_TTS_engine(
            name=ckey,
            voice=voice_spec,
            speech_rate=int(char_cfg.get("SpeechRate", 0)),
            pitch_rate=0,
            aformat="wav",
        )
        clean_text = engine.clean_ts(sec.get("content", ""))
        engine.start(
            text=clean_text,
            ofile=str(out_wav),
            emotion=speaker_info.get("emotion"),
            seed=speaker_info.get("seed"),
        )

        # Measure duration via pydub
        import pydub

        dur_sec = round(len(pydub.AudioSegment.from_wav(str(out_wav))) / 1000.0, 2)
        sec.setdefault("sound_set", {})["*"] = {
            "sound": f"'{str(out_wav).replace(os.sep, '/')}'",
            "time": dur_sec,
        }

        _save_rgpj(proj_file, data)
        return {
            "ok": True,
            "line_index": int(key),
            "character": ckey,
            "emotion": speaker_info.get("emotion"),
            "seed": speaker_info.get("seed"),
            "text": sec.get("content"),
            "audio_path": str(out_wav),
            "duration_sec": dur_sec,
        }


# ---------------------------------------------------------------------------
# Headless Visual Preview & MP4 Export Tools
# ---------------------------------------------------------------------------


def _find_pending_tts_lines(script_struct: Dict[str, Any]) -> List[int]:
    pending = []
    for k, sec in script_struct.items():
        if sec.get("type") == "dialog":
            sset = sec.get("sound_set") or {}
            if "{*}" in sset:
                try:
                    pending.append(int(k))
                except ValueError:
                    pass
    return pending


@mcp.tool()
def render_preview_frame(
    project_path: str,
    script_name: str,
    line_index: Optional[int] = None,
    frame_index: Optional[int] = None,
    output_png: Optional[str] = None,
) -> Dict[str, Any]:
    """Render a single frame from a project script to a PNG file for visual layout/subtitle/sprite inspection.

    Specify either `line_index` (RGL section index; renders the final frame of that section so full text is visible)
    or `frame_index` (absolute timeline frame). If neither is given, renders the first dialogue frame.
    """
    import pygame

    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        pending = _find_pending_tts_lines(logfile[script_name])
        if pending:
            return {
                "ok": False,
                "error": (
                    f"Script has {len(pending)} unsynthesized '{{*}}' dialogue lines (e.g. {pending[:5]}). "
                    "Run synthesize_script first before rendering preview frames."
                ),
            }

        cfg = Config(dict_input=data.get("config", {}))
        mediadef, chartab = _build_runtime_objects(data)
        mediadef.execute()
        rgl = RplGenLog(dict_input=logfile[script_name])
        rgl.execute(media_define=mediadef, char_table=chartab, config=cfg)

        tl = rgl.main_timeline
        if tl is None or len(tl) == 0:
            return {"ok": False, "error": "Compiled timeline is empty."}

        total_frames = int(rgl.break_point.max())
        target_idx = None

        if frame_index is not None:
            valid = tl.index[tl.index <= int(frame_index)]
            target_idx = int(valid[-1]) if len(valid) > 0 else int(tl.index[0])
        elif line_index is not None:
            matches = tl[tl["section"] == int(line_index)]
            if len(matches) > 0:
                target_idx = int(matches.index[-1])
            else:
                # Fallback to nearest frame via break_point
                bp_key = int(line_index)
                if bp_key in rgl.break_point.index:
                    bp_frame = int(rgl.break_point.loc[bp_key])
                    valid = tl.index[tl.index <= bp_frame]
                    target_idx = int(valid[-1]) if len(valid) > 0 else int(tl.index[0])
                else:
                    return {
                        "ok": False,
                        "error": f"line_index {line_index} not found in timeline.",
                    }
        else:
            # Default to the first frame that has a visible bubble, else first frame
            if "Bb" in tl.columns:
                vis = tl[tl["Bb"] != "NA"]
                target_idx = int(vis.index[0]) if len(vis) > 0 else int(tl.index[0])
            else:
                target_idx = int(tl.index[0])

        this_frame = tl.loc[target_idx]
        if output_png:
            out_path = Path(output_png).expanduser().resolve()
        else:
            preview_dir = proj_file.parent / "previews"
            tag = f"line{line_index}" if line_index is not None else f"frame{target_idx}"
            out_path = preview_dir / f"{proj_file.stem}_{tag}.png"
        out_path.parent.mkdir(parents=True, exist_ok=True)

        renderer = OutputMediaType(rplgenlog=rgl, config=cfg)
        pygame.init()
        try:
            screen = pygame.display.set_mode((cfg.Width, cfg.Height), pygame.HIDDEN)
            renderer.convert_media_init()
            renderer.render(screen, this_frame)
            pygame.image.save(screen, str(out_path))
        finally:
            pygame.quit()

        return {
            "ok": True,
            "output_png": str(out_path),
            "width": int(cfg.Width),
            "height": int(cfg.Height),
            "frame_index": int(target_idx),
            "section": int(this_frame["section"]) if str(this_frame.get("section", "")).isdigit() else str(this_frame.get("section")),
            "total_frames": total_frames,
            "fps": int(cfg.frame_rate),
        }


@mcp.tool()
def export_video(
    project_path: str,
    script_name: str,
    output_dir: Optional[str] = None,
    output_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a project script headlessly to an MP4 video with mixed SE, Voice, and BGM audio tracks."""
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        pending = _find_pending_tts_lines(logfile[script_name])
        if pending:
            return {
                "ok": False,
                "error": (
                    f"Script has {len(pending)} unsynthesized '{{*}}' dialogue lines (e.g. {pending[:5]}). "
                    "Run synthesize_script first before exporting video."
                ),
            }

        out_folder = Path(output_dir).expanduser().resolve() if output_dir else (proj_file.parent / "export")
        out_folder.mkdir(parents=True, exist_ok=True)
        out_folder_str = str(out_folder).replace("\\", "/").rstrip("/") + "/"
        key = (output_name or f"{proj_file.stem}_{script_name}").strip()
        # Sanitize filename characters
        for bad in ('/', '\\', ':', '*', '?', '"', '<', '>', '|'):
            key = key.replace(bad, '_')

        try:
            cfg = Config(dict_input=data.get("config", {}))
            mediadef, chartab = _build_runtime_objects(data)
            mediadef.execute()
            rgl = RplGenLog(dict_input=logfile[script_name])
            rgl.execute(media_define=mediadef, char_table=chartab, config=cfg)

            exporter = ExportVideo(
                rplgenlog=rgl,
                config=cfg,
                output_path=out_folder_str,
                key=key,
            )
            flag = exporter.main()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Export failed: {exc}",
                "traceback": traceback.format_exc(),
            }

        mp4_path = Path(f"{out_folder_str}{key}.video.mp4")
        audio_path = Path(f"{out_folder_str}{key}.audio.mp3")
        total_frames = int(rgl.break_point.max())
        duration_sec = round(total_frames / float(cfg.frame_rate), 2) if cfg.frame_rate else 0.0

        return {
            "ok": flag == 0 and mp4_path.is_file() and mp4_path.stat().st_size > 0,
            "export_flag": flag,
            "mp4_path": str(mp4_path),
            "audio_path": str(audio_path) if audio_path.is_file() else None,
            "size_bytes": mp4_path.stat().st_size if mp4_path.is_file() else 0,
            "total_frames": total_frames,
            "fps": int(cfg.frame_rate),
            "duration_sec": duration_sec,
            "resolution": f"{cfg.Width}x{cfg.Height}",
        }


@mcp.tool()
def export_pr_xml(
    project_path: str,
    script_name: str,
    output_dir: Optional[str] = None,
    output_name: Optional[str] = None,
    export_srt: Optional[bool] = None,
    force_split_clip: Optional[bool] = None,
) -> Dict[str, Any]:
    """Export a script as a Premiere Pro XML project (.prproj.xml) with optional SRT subtitles,
    matching the original 回声工坊 ExportXML pipeline.
    """
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        pending = _find_pending_tts_lines(logfile[script_name])
        if pending:
            return {
                "ok": False,
                "error": (
                    f"Script has {len(pending)} unsynthesized '{{*}}' dialogue lines (e.g. {pending[:5]}). "
                    "Run synthesize_script first before exporting Premiere Pro XML."
                ),
            }

        out_folder = Path(output_dir).expanduser().resolve() if output_dir else (proj_file.parent / "export")
        out_folder.mkdir(parents=True, exist_ok=True)
        out_folder_str = str(out_folder).replace("\\", "/").rstrip("/") + "/"
        key = (output_name or f"{proj_file.stem}_{script_name}").strip()
        for bad in ('/', '\\', ':', '*', '?', '"', '<', '>', '|'):
            key = key.replace(bad, '_')

        old_srt = preference.export_srt
        old_split = preference.force_split_clip
        old_export_xml = getattr(MediaObj, "export_xml", False)
        old_media_out = getattr(MediaObj, "output_path", "")
        assets_dir = Path(f"{out_folder_str}{key}")
        assets_dir.mkdir(parents=True, exist_ok=True)
        try:
            if export_srt is not None:
                preference.export_srt = bool(export_srt)
            if force_split_clip is not None:
                preference.force_split_clip = bool(force_split_clip)

            MediaObj.export_xml = True
            MediaObj.output_path = str(assets_dir).replace("\\", "/").rstrip("/") + "/"

            cfg = Config(dict_input=data.get("config", {}))
            cfg.execute()
            mediadef, chartab = _build_runtime_objects(data)
            mediadef.execute()
            rgl = RplGenLog(dict_input=logfile[script_name])
            rgl.execute(media_define=mediadef, char_table=chartab, config=cfg)

            exporter = ExportXML(
                rplgenlog=rgl,
                config=cfg,
                output_path=out_folder_str,
                key=key,
            )
            flag = exporter.main()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Export PR XML failed: {exc}",
                "traceback": traceback.format_exc(),
            }
        finally:
            preference.export_srt = old_srt
            preference.force_split_clip = old_split
            MediaObj.export_xml = old_export_xml
            MediaObj.output_path = old_media_out

        xml_path = Path(f"{out_folder_str}{key}.prproj.xml")
        main_srt = Path(f"{out_folder_str}{key}.main.srt")
        head_srt = Path(f"{out_folder_str}{key}.head.srt")
        total_frames = int(rgl.break_point.max())
        duration_sec = round(total_frames / float(cfg.frame_rate), 2) if cfg.frame_rate else 0.0

        return {
            "ok": flag == 0 and xml_path.is_file() and xml_path.stat().st_size > 0,
            "export_flag": flag,
            "xml_path": str(xml_path),
            "assets_dir": str(assets_dir),
            "main_srt_path": str(main_srt) if main_srt.is_file() else None,
            "head_srt_path": str(head_srt) if head_srt.is_file() else None,
            "size_bytes": xml_path.stat().st_size if xml_path.is_file() else 0,
            "total_frames": total_frames,
            "fps": int(cfg.frame_rate),
            "duration_sec": duration_sec,
            "resolution": f"{cfg.Width}x{cfg.Height}",
        }


# ---------------------------------------------------------------------------
# SealDice / QQ Raw Log Parser & Post-Synthesis Audio QA Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def parse_raw_log(
    raw_text: str,
    add_tts_marker: bool = True,
    split_long_lines: bool = True,
    max_line_chars: int = 65,
    speaker_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Parse raw QQ chat export or SealDice (海豹骰) TRPG logs into clean RGL script text.

    Rules applied automatically:
    - OOC lines wrapped in brackets (), （）, 【】, [] are commented out (`# [OOC] ...`), never deleted.
    - Dice commands (`.ra`, `.rc`, `.sc`, etc.) are commented out (`# [CMD] ...`), never deleted.
    - SealDice bot replies become native `<dice>:(label,max,check,face)` animation lines, while the original
      bot speech is commented out (`# [DICE] ...`) instead of being spoken by TTS.
    - Speaker nicknames are normalized and merged by user ID.
    """
    return parse_trpg_log(
        raw_text=raw_text,
        add_tts_marker=add_tts_marker,
        split_long_lines=split_long_lines,
        max_line_chars=max_line_chars,
        speaker_overrides=speaker_overrides,
    )


def _analyze_wav_file(wav_path: Path, text: str) -> Dict[str, Any]:
    import re
    import wave
    import numpy as np

    clean_chars = re.sub(r"[\s，。！？、；：“”‘’（）()\[\]【】…—,.!?;:\"'`~]+", "", text or "")
    char_count = len(clean_chars)

    if not wav_path.is_file() or wav_path.stat().st_size < 128:
        return {
            "exists": False,
            "duration_sec": 0.0,
            "char_count": char_count,
            "chars_per_sec": 0.0,
            "peak_amp": 0.0,
            "trailing_silence_sec": 0.0,
            "clip_ratio": 0.0,
            "issues": ["missing_or_empty"],
        }

    with wave.open(str(wav_path), "rb") as wf:
        nframes = wf.getnframes()
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        raw = wf.readframes(nframes)

    duration = round(nframes / float(sr), 3) if sr > 0 else 0.0
    if sampwidth == 2:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0

    if nch > 1 and len(samples) >= nch:
        samples = samples.reshape(-1, nch).mean(axis=1)

    abs_s = np.abs(samples) if len(samples) > 0 else np.zeros(1, dtype=np.float32)
    peak_amp = round(float(abs_s.max()), 4)
    clip_ratio = round(float((abs_s >= 0.995).mean()), 5)

    # Trailing silence (amplitude < 0.015)
    nz = np.where(abs_s >= 0.015)[0]
    if len(nz) == 0:
        trailing_silence = duration
    else:
        trailing_silence = round((len(abs_s) - 1 - int(nz[-1])) / float(sr), 3) if sr > 0 else 0.0

    cps = round(char_count / duration, 2) if duration > 0 else 0.0

    issues: List[str] = []
    if duration < 0.15:
        issues.append("missing_or_empty")
    if peak_amp < 0.03:
        issues.append("near_silent")
    if char_count >= 6 and cps > 9.5:
        issues.append("too_fast_or_truncated")
    if char_count >= 2 and duration > 4.0 and cps < 1.2:
        issues.append("too_slow_or_hallucination")
    if trailing_silence > 2.0:
        issues.append("long_trailing_silence")
    if clip_ratio > 0.015:
        issues.append("clipping")

    return {
        "exists": True,
        "duration_sec": duration,
        "char_count": char_count,
        "chars_per_sec": cps,
        "peak_amp": peak_amp,
        "trailing_silence_sec": trailing_silence,
        "clip_ratio": clip_ratio,
        "issues": issues,
    }


@mcp.tool()
def audit_script_audio(
    project_path: str,
    script_name: str,
    auto_reroll: bool = False,
    max_retries: int = 2,
    audio_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Audit all synthesized dialogue audio files in a script for defects (truncation, hallucination,
    long trailing silence, near-silence, clipping), and optionally auto-reroll defective lines with new seeds.
    """
    with _project_context(project_path) as proj_file:
        data = _load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        script_struct = logfile[script_name]
        checked = 0
        flagged: List[Dict[str, Any]] = []

        for k, sec in script_struct.items():
            if sec.get("type") != "dialog":
                continue
            sset = sec.get("sound_set") or {}
            star = sset.get("*")
            if not star or not isinstance(star, dict):
                continue
            sound_ref = str(star.get("sound", "")).strip().strip("'\"")
            if not sound_ref:
                continue

            if sound_ref.startswith("@/"):
                wav_path = proj_file.parent / sound_ref[2:].lstrip("/\\")
            elif sound_ref.startswith("/") and not Path(sound_ref).is_file():
                wav_path = proj_file.parent / sound_ref.lstrip("/\\")
            else:
                try:
                    wav_path = Path(Filepath(sound_ref).exact())
                except Exception:
                    wav_path = Path(sound_ref)

            metrics = _analyze_wav_file(wav_path, sec.get("content", ""))
            checked += 1
            if metrics["issues"]:
                flagged.append(
                    {
                        "line_index": int(k) if str(k).isdigit() else k,
                        "text": sec.get("content", ""),
                        "audio_path": str(wav_path),
                        **metrics,
                    }
                )

    rerolled: List[Dict[str, Any]] = []
    if auto_reroll and flagged:
        health = Local_TTS_engine.check_health()
        if health is None:
            return {
                "ok": False,
                "error": f"Detected {len(flagged)} defective lines, but TTS server at {TTS_SERVER_URL} is offline.",
                "checked": checked,
                "flagged": flagged,
            }
        import random

        for item in flagged:
            lidx = item["line_index"]
            if not isinstance(lidx, int):
                continue
            fixed = False
            last_res = None
            for attempt in range(max(1, int(max_retries))):
                new_seed = random.randint(100, 99999)
                res = resynthesize_line(
                    project_path=project_path,
                    script_name=script_name,
                    line_index=lidx,
                    seed=new_seed,
                    audio_dir=audio_dir,
                )
                last_res = res
                if res.get("ok"):
                    recheck = _analyze_wav_file(Path(res["audio_path"]), item["text"])
                    if not recheck["issues"]:
                        fixed = True
                        rerolled.append(
                            {
                                "line_index": lidx,
                                "fixed": True,
                                "attempt": attempt + 1,
                                "new_seed": new_seed,
                                "new_duration_sec": res.get("duration_sec"),
                            }
                        )
                        break
            if not fixed:
                rerolled.append(
                    {
                        "line_index": lidx,
                        "fixed": False,
                        "attempts": max(1, int(max_retries)),
                        "last_result": last_res,
                    }
                )

    return {
        "ok": True,
        "checked_lines": checked,
        "flagged_count": len(flagged),
        "flagged": flagged,
        "auto_reroll": auto_reroll,
        "rerolled": rerolled,
    }


@mcp.tool()
def check_script_polish(project_path: str, script_name: str) -> Dict[str, Any]:
    """Run the official rplgen-polish structural & punctuation checker against a script in .rgpj.

    Args:
        project_path: Absolute path to the .rgpj project file.
        script_name: Target script name inside `logfile`.
    """
    proj_file = Path(project_path).expanduser().resolve()
    if not proj_file.is_file():
        return {"ok": False, "error": f"Project file not found: {proj_file}"}

    data = _load_rgpj(proj_file)
    logfile = data.get("logfile", {})
    if script_name not in logfile:
        return {
            "ok": False,
            "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
        }

    with _project_context(str(proj_file)):
        rgl = RplGenLog(dict_input=logfile[script_name])
        rgl_text = rgl.export()

    checker_path = REPO_ROOT / "skills" / "rplgen-polish" / "scripts" / "check_polish.py"
    if not checker_path.is_file():
        return {"ok": False, "error": f"Polish checker not found: {checker_path}"}

    import importlib.util

    spec = importlib.util.spec_from_file_location("rplgen_check_polish", str(checker_path))
    if spec is None or spec.loader is None:
        return {"ok": False, "error": "Failed to load check_polish module spec"}
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    issues: List[tuple[int, str, str]] = []
    prev_role = None
    consecutive: List[int] = []
    for i, line in enumerate(rgl_text.splitlines(), 1):
        role = mod.check_line(i, line, issues)
        if role and role == prev_role:
            consecutive.append(i)
        prev_role = role if role else None
    if consecutive and "method_protocol" not in rgl_text:
        issues.append(
            (
                consecutive[0],
                "HINT",
                f"存在同角色连续对话行（如第 {consecutive[0]} 行起），建议剧本开头加 <set:method_protocol>:charactor 或 identical 避免切换效果闪烁",
            )
        )

    order = {"ERROR": 0, "WARN": 1, "HINT": 2}
    formatted = [
        {"line": ln, "level": lvl, "message": msg}
        for ln, lvl, msg in sorted(issues, key=lambda x: (order.get(x[1], 9), x[0]))
    ]
    n_err = sum(1 for x in formatted if x["level"] == "ERROR")
    n_warn = sum(1 for x in formatted if x["level"] == "WARN")
    n_hint = sum(1 for x in formatted if x["level"] == "HINT")
    return {
        "ok": n_err == 0,
        "script_name": script_name,
        "line_count": len(rgl_text.splitlines()),
        "error_count": n_err,
        "warn_count": n_warn,
        "hint_count": n_hint,
        "issues": formatted,
    }


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
