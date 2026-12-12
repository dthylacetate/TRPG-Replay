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
    from core.ProjConfig import Config  # noqa: E402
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
            elif vid.startswith("Local::") or vid.startswith("Beats::"):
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


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
