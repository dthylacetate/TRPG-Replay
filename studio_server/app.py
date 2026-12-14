#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay Studio IDE Backend (FastAPI).

Unified local backend that drives the VS Code-style Desktop IDE (`studio_web/`)
with full parity to the original 回声工坊 GUI (MediaDef, CharTable, RplGenLog,
Project Config, Global Preferences, Import/Export, Live Object/Frame Preview)
plus Local Dual-Engine TTS, SealDice Log Parser, Audio QA, and AI Copilot.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
STUDIO_WEB_DIR = REPO_ROOT / "studio_web"
VOICES_DIR = REPO_ROOT / "voices"
TUTORIAL_DIR = REPO_ROOT / "tutorial_project"
SAMPLE_DIR = REPO_ROOT / "sample_project"
CACHE_DIR = REPO_ROOT / "cache" / "studio_previews"
TEMPLATES_DIR = REPO_ROOT / "templates"
INTEL_DIR = REPLAY_APP_DIR / "intel"

for _p in (str(REPO_ROOT), str(REPLAY_APP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import requests
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from studio_server.log_hub import log_hub  # noqa: E402
from studio_server import rust_bridge  # noqa: E402
from studio_server.render_client import render_client  # noqa: E402
from studio_server.model_manager import inspect_models, model_download_mgr  # noqa: E402
from studio_server.tts_manager import tts_manager  # noqa: E402

log_hub.install_stdio_capture()
log_hub.emit("TRPG-Replay Studio 后端已启动", level="INFO", source="Studio")

UI_PREFS_PATH = Path(__file__).resolve().parent / "ui_prefs.json"


def _load_ui_prefs() -> Dict[str, Any]:
    defaults = {"ui_theme": "light"}
    if UI_PREFS_PATH.is_file():
        try:
            raw = json.loads(UI_PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                defaults.update(raw)
        except Exception:
            pass
    if defaults.get("ui_theme") not in ("light", "dark-hc", "dark-modern"):
        defaults["ui_theme"] = "light"
    return defaults


def _save_ui_prefs(patch: Dict[str, Any]) -> Dict[str, Any]:
    cur = _load_ui_prefs()
    for k, v in patch.items():
        if v is not None:
            cur[k] = v
    if cur.get("ui_theme") not in ("light", "dark-hc", "dark-modern"):
        cur["ui_theme"] = "light"
    try:
        UI_PREFS_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return cur

from trpg_mcp import server as mcp_mod  # noqa: E402
from studio_server.agent_runner import (  # noqa: E402
    load_agent_config,
    run_agent_chat,
    save_agent_config,
)
from studio_server.manual_data import (  # noqa: E402
    COMMAND_CATEGORIES,
    OFFICIAL_MANUAL_URL,
    OPERATION_GUIDES,
    RGL_COMMANDS,
)

# Import original replay_app core modules for full parity
from core.ProjConfig import Config as RplConfig, preference as rpl_preference  # noqa: E402
from core.ScriptParser import CharTable, MediaDef, RplGenLog  # noqa: E402
from core.GUI_TableStruct_ZH import (  # noqa: E402
    EditTableStruct,
    NewElement,
    True_False,
    alignments,
    charactor_columns,
    chatalign,
    fill_mode,
    fit_axis,
    formulas,
    label_colors,
    left_right,
    projection,
    vertical_alignments,
)

app = FastAPI(title="TRPG-Replay Studio IDE Backend", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _global_exception_handler(request: Request, exc: Exception):
    tb = traceback.format_exc()
    log_hub.emit(f"请求异常 [{request.method} {request.url.path}]: {exc}\n{tb}", level="ERROR", source="Backend")
    return JSONResponse(status_code=500, content={"ok": False, "detail": str(exc)})


@app.get("/api/logs")
def api_get_logs(since: int = Query(0), limit: int = Query(500)) -> Dict[str, Any]:
    res = log_hub.get_entries(since_seq=since, limit=limit)
    return {"ok": True, **res}


@app.post("/api/logs/clear")
def api_clear_logs() -> Dict[str, Any]:
    seq = log_hub.clear()
    return {"ok": True, "latest_seq": seq}

# Media category -> concrete class types (matches original MDFCollapsing)
MEDIA_CATEGORIES: Dict[str, Dict[str, Any]] = {
    "Pos": {
        "label": "位置 (Pos)",
        "types": ["Pos", "FreePos", "PosGrid", "BezierCurve"],
        "defaults": {
            "Pos": {"type": "Pos", "pos": [0, 0]},
            "FreePos": {"type": "FreePos", "pos": [0, 0]},
            "PosGrid": {"type": "PosGrid", "pos": [0, 0], "end": [1920, 1080], "x_step": 3, "y_step": 2},
            "BezierCurve": {
                "type": "BezierCurve",
                "pos": [0, 0],
                "control_left": [[0, 0]],
                "control_right": [[0, 0]],
                "anchor": [[960, 540]],
                "frame_point": [30],
                "speed_formula": ["linear"],
            },
        },
    },
    "Text": {
        "label": "字体 (Text)",
        "types": ["Text", "StrokeText", "RichText", "HPLabel"],
        "defaults": {
            "Text": {
                "type": "Text",
                "fontfile": "./assets/SourceHanSansCN-Regular.otf",
                "fontsize": 40,
                "color": [255, 255, 255, 255],
                "line_limit": 20,
                "label_color": "Lavender",
            },
            "StrokeText": {
                "type": "StrokeText",
                "fontfile": "./assets/SourceHanSansCN-Regular.otf",
                "fontsize": 40,
                "color": [255, 255, 255, 255],
                "line_limit": 20,
                "edge_color": [0, 0, 0, 255],
                "edge_width": 2,
                "projection": "C",
                "label_color": "Lavender",
            },
            "RichText": {
                "type": "RichText",
                "fontfile": "./assets/SourceHanSansCN-Regular.otf",
                "fontsize": 40,
                "color": [255, 255, 255, 255],
                "line_limit": 20,
                "scale": 1.0,
                "sub_key": ["Key1"],
                "sub_icon": ["None"],
                "label_color": "Lavender",
            },
            "HPLabel": {
                "type": "HPLabel",
                "fontfile": "./assets/SourceHanSansCN-Regular.otf",
                "fontsize": 40,
                "color": [255, 255, 255, 255],
                "fg_path": "#66ccff",
                "bg_path": "#777777",
                "align": "left",
                "width": 0,
                "repeat": 2,
                "label_color": "Lavender",
            },
        },
    },
    "Bubble": {
        "label": "气泡 (Bubble)",
        "types": ["Bubble", "Balloon", "DynamicBubble", "ChatWindow"],
        "defaults": {
            "Bubble": {
                "type": "Bubble",
                "filepath": None,
                "Main_Text": "$Text()",
                "Header_Text": None,
                "pos": [0, 0],
                "mt_pos": [100, 820],
                "mt_rotate": 0,
                "ht_pos": [100, 760],
                "ht_rotate": 0,
                "ht_target": "Name",
                "align": "left",
                "vertical_align": "top",
                "head_align": "left",
                "line_distance": 1.5,
                "line_num_est": 4,
                "scale": 1.0,
                "label_color": "Iris",
            },
            "Balloon": {
                "type": "Balloon",
                "filepath": None,
                "Main_Text": "$Text()",
                "Header_Text": [None],
                "pos": [0, 0],
                "mt_pos": [100, 820],
                "mt_rotate": 0,
                "ht_pos": [[100, 760]],
                "ht_rotate": [0],
                "ht_target": ["Name"],
                "align": "left",
                "vertical_align": "top",
                "head_align": ["left"],
                "line_distance": 1.5,
                "line_num_est": 4,
                "scale": 1.0,
                "label_color": "Iris",
            },
            "DynamicBubble": {
                "type": "DynamicBubble",
                "filepath": None,
                "Main_Text": "$Text()",
                "Header_Text": None,
                "pos": [0, 0],
                "mt_pos": [100, 820],
                "mt_end": [600, 960],
                "ht_pos": [100, 760],
                "ht_target": "Name",
                "fill_mode": "stretch",
                "fit_axis": "free",
                "line_distance": 1.5,
                "scale": 1.0,
                "label_color": "Iris",
            },
            "ChatWindow": {
                "type": "ChatWindow",
                "filepath": None,
                "pos": [0, 0],
                "scale": 1.0,
                "sub_key": ["Key1"],
                "sub_Bubble": ["$Bubble()"],
                "sub_Anime": [None],
                "sub_align": ["left"],
                "sub_pos": [0, 0],
                "sub_end": [800, 800],
                "am_left": [0, 0],
                "am_right": [600, 0],
                "sub_distance": 50,
                "label_color": "Iris",
            },
        },
    },
    "Animation": {
        "label": "立绘 (Animation)",
        "types": ["Animation", "Sprite", "GroupedAnimation", "BuiltInAnimation"],
        "defaults": {
            "Animation": {
                "type": "Animation",
                "filepath": None,
                "pos": [0, 0],
                "scale": 1.0,
                "tick": 1,
                "loop": True,
                "label_color": "Caribbean",
            },
            "Sprite": {
                "type": "Sprite",
                "filepath": None,
                "eyepath": None,
                "mouthpath": None,
                "pos": [0, 0],
                "scale": 1.0,
                "tick": 1,
                "blink_mean": 4.0,
                "blink_std": 1.0,
                "label_color": "Caribbean",
            },
        },
    },
    "Background": {
        "label": "背景 (Background)",
        "types": ["Background"],
        "defaults": {
            "Background": {
                "type": "Background",
                "filepath": "black",
                "pos": [0, 0],
                "scale": 1.0,
                "label_color": "Violet",
            },
        },
    },
    "Audio": {
        "label": "音频 (Audio)",
        "types": ["Audio", "BGM"],
        "defaults": {
            "Audio": {
                "type": "Audio",
                "filepath": "",
                "volume": 100,
                "label_color": "Forest",
            },
            "BGM": {
                "type": "BGM",
                "filepath": "",
                "volume": 100,
                "loop": True,
                "label_color": "Forest",
            },
        },
    },
}


# ---------------------------------------------------------------------------
# Request Models
# ---------------------------------------------------------------------------


class NewProjectReq(BaseModel):
    project_path: str
    name: str = "新跑团工程"
    width: int = 1920
    height: int = 1080
    frame_rate: int = 30
    use_template: bool = True


class SaveAsReq(BaseModel):
    project_path: str
    target_path: str


class UpdateConfigReq(BaseModel):
    project_path: str
    config: Dict[str, Any]


class ImportFilesReq(BaseModel):
    project_path: str
    file_paths: List[str]
    import_mode: str = "add"  # "add" or "replace"
    target_type: Optional[str] = None  # Explicit MediaDef class: Bubble/Animation/Background/Text/StrokeText/Audio/BGM


class ImportTemplateReq(BaseModel):
    project_path: str
    template_id: str
    import_mode: str = "add"


class ExportPrXmlReq(BaseModel):
    project_path: str
    script_name: str
    output_dir: Optional[str] = None
    output_name: Optional[str] = None
    export_srt: Optional[bool] = None
    force_split_clip: Optional[bool] = None


class ExportFilesReq(BaseModel):
    project_path: str
    target_dir: str


class ExportBundleReq(BaseModel):
    project_path: str
    target_path: str
    export_format: str = "zip"  # "zip" or "folder"
    include_builtin_assets: bool = False
    include_text_scripts: bool = False


class SaveScriptReq(BaseModel):
    project_path: str
    script_name: str
    rgl_text: str


class NewScriptReq(BaseModel):
    project_path: str
    script_name: str
    rgl_text: Optional[str] = None


class DeleteScriptReq(BaseModel):
    project_path: str
    script_name: str


class RenameScriptReq(BaseModel):
    project_path: str
    old_name: str
    new_name: str


class AsteriskMarksReq(BaseModel):
    project_path: str
    script_name: str
    action: str = "add"  # "add" | "remove_pending" | "remove_all"
    only_voiced: bool = True
    rgl_text: Optional[str] = None


class UpsertCharReq(BaseModel):
    project_path: str
    name: str
    subtype: str = "default"
    animation: Optional[str] = None
    bubble: Optional[str] = None
    voice_id: Optional[str] = None
    engine: Optional[str] = None
    emotion: Optional[str] = None
    speed: Optional[float] = None
    voice_raw: Optional[str] = None
    speech_rate: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None


class DeleteCharReq(BaseModel):
    project_path: str
    name: str
    subtype: Optional[str] = None  # None = delete entire character


class RenameCharReq(BaseModel):
    project_path: str
    old_name: str
    new_name: str
    old_subtype: Optional[str] = None
    new_subtype: Optional[str] = None


class UpsertMediaReq(BaseModel):
    project_path: str
    media_name: str
    data: Dict[str, Any]


class DeleteMediaReq(BaseModel):
    project_path: str
    media_name: str


class RenameMediaReq(BaseModel):
    project_path: str
    old_name: str
    new_name: str


class PreviewObjectReq(BaseModel):
    project_path: str
    kind: str  # "media" or "character"
    key: str


class ParseLogReq(BaseModel):
    raw_text: str
    add_tts_marker: bool = True
    split_long_lines: bool = True
    max_line_chars: int = 65


class AnalyzeRglReq(BaseModel):
    rgl_text: str
    project_path: Optional[str] = None
    fps: int = 30


class StoryboardSliceReq(BaseModel):
    rgl_text: str
    offset: int = 0
    limit: int = 200
    query: str = ""
    filter_mode: str = "all"
    fps: int = 30


class SearchRglReq(BaseModel):
    rgl_text: str
    query: str
    is_regex: bool = False
    case_sensitive: bool = False
    limit: int = 500


class ReadLogFileReq(BaseModel):
    file_path: str


class SynthesizeScriptReq(BaseModel):
    project_path: str
    script_name: str
    output_script_name: Optional[str] = None
    audio_dir: Optional[str] = None


class ResynthLineReq(BaseModel):
    project_path: str
    script_name: str
    line_index: int
    emotion: Optional[str] = None
    seed: Optional[int] = None
    text: Optional[str] = None
    audio_dir: Optional[str] = None


class AuditAudioReq(BaseModel):
    project_path: str
    script_name: str
    auto_reroll: bool = False
    max_retries: int = 2


class PreviewFrameReq(BaseModel):
    project_path: str
    script_name: str
    line_index: Optional[int] = None
    frame_index: Optional[int] = None


class PlayPreviewReq(BaseModel):
    project_path: str
    script_name: str


class ExportVideoReq(BaseModel):
    project_path: str
    script_name: str
    output_dir: Optional[str] = None
    output_name: Optional[str] = None


class VoiceDesignProxyReq(BaseModel):
    voice_id: str
    name: str = ""
    description: str
    sample_text: str
    language: str = "Chinese"
    default_engine: str = "qwen3"
    gender: str = "neutral"
    tags: List[str] = Field(default_factory=lambda: ["designed"])
    seed: Optional[int] = 42
    temperature: Optional[float] = 0.9
    top_p: Optional[float] = 1.0
    repetition_penalty: Optional[float] = 1.05
    save_to_library: bool = True


class ImportVoiceReq(BaseModel):
    voice_id: str
    name: str = ""
    wav_path: str
    default_engine: str = "qwen3"
    gender: str = "neutral"
    description: str = ""
    ref_text: str = ""
    tags: List[str] = Field(default_factory=lambda: ["imported"])


class ModelDownloadReq(BaseModel):
    models: List[str]
    source: str = "modelscope"


class TtsStartReq(BaseModel):
    restart: bool = False
    warmup: bool = True


class TtsWarmupReq(BaseModel):
    engine: Optional[str] = None


class PreferencesUpdateReq(BaseModel):
    values: Dict[str, Any]


class AgentConfigReq(BaseModel):
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None
    temperature: Optional[float] = None


class AgentChatReq(BaseModel):
    messages: List[Dict[str, Any]]
    project_path: Optional[str] = None
    script_name: Optional[str] = None
    selected_lines: Optional[List[int]] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_file_mtime_ns(p: Path) -> int:
    try:
        return int(p.stat().st_mtime_ns)
    except Exception:
        return 0


def _load_rgpj(project_path: str) -> tuple[Path, Dict[str, Any]]:
    proj_file = Path(project_path).expanduser().resolve()
    if not proj_file.is_file():
        raise HTTPException(status_code=404, detail=f"Project not found: {proj_file}")
    return proj_file, json.loads(proj_file.read_text(encoding="utf-8"))


def _save_rgpj(proj_file: Path, data: Dict[str, Any]) -> None:
    proj_file.parent.mkdir(parents=True, exist_ok=True)
    proj_file.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8")


RECENT_PROJECTS_PATH = REPO_ROOT / "cache" / "recent_projects.json"


def _record_recent_project(name: str, path: str) -> None:
    try:
        recent_file = RECENT_PROJECTS_PATH
        recent_file.parent.mkdir(parents=True, exist_ok=True)
        items: List[Dict[str, Any]] = []
        if recent_file.is_file():
            raw = json.loads(recent_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = raw
        items = [x for x in items if isinstance(x, dict) and str(x.get("path", "")).lower() != path.lower()]
        items.insert(0, {"name": name, "path": path, "time": time.time()})
        recent_file.write_text(json.dumps(items[:15], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _resolve_media_path(project_path: str, ref: str) -> Path:
    proj_file = Path(project_path).expanduser().resolve()
    ref_clean = ref.strip().strip("'\"")
    if ref_clean.startswith("@/"):
        cand = (proj_file.parent / ref_clean[2:].lstrip("/\\")).resolve()
    elif ref_clean.startswith("./assets/") or ref_clean.startswith("./toy/"):
        cand = (REPLAY_APP_DIR / ref_clean[2:]).resolve()
    else:
        cand = Path(ref_clean).expanduser().resolve()
        if not cand.is_file() and ref_clean.startswith("/"):
            cand = (proj_file.parent / ref_clean.lstrip("/\\")).resolve()
    return cand


def _script_struct_to_rows(script_struct: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    ordered_keys = sorted(script_struct.keys(), key=lambda x: int(x) if str(x).isdigit() else 999999)
    for k in ordered_keys:
        sec = script_struct[k]
        stype = sec.get("type", "blank")
        row: Dict[str, Any] = {
            "index": int(k) if str(k).isdigit() else k,
            "type": stype,
        }
        if stype == "dialog":
            c0 = (sec.get("charactor_set") or {}).get("0") or {}
            sset = sec.get("sound_set") or {}
            star = sset.get("*")
            pending_tts = "{*}" in sset
            audio_ref = ""
            duration = None
            if isinstance(star, dict):
                audio_ref = str(star.get("sound", "")).strip().strip("'\"")
                duration = star.get("time")
            row.update(
                {
                    "speaker": c0.get("name", ""),
                    "subtype": c0.get("subtype", "default"),
                    "emotion": c0.get("emotion") or "neutral",
                    "seed": c0.get("seed"),
                    "content": sec.get("content", ""),
                    "pending_tts": pending_tts,
                    "audio_ref": audio_ref,
                    "duration": duration,
                }
            )
        elif stype == "comment":
            row["content"] = sec.get("content", "")
        elif stype == "background":
            row["target"] = sec.get("object", "")
        elif stype == "music":
            row["target"] = sec.get("value", "")
        elif stype == "dice":
            row["dice_set"] = sec.get("dice_set", {})
        elif stype == "wait":
            row["time"] = sec.get("time", 0)
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Schema & Preferences Endpoints (Full Parity with original GUI)
# ---------------------------------------------------------------------------


def _clean_enum_options(mapping: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Convert original GUI_TableStruct_ZH {'中文': "'val'"} maps into clean {label, value} lists."""
    opts: List[Dict[str, Any]] = []
    for k, v in mapping.items():
        clean_v: Any = v
        if isinstance(v, str) and len(v) >= 2 and v[0] == "'" and v[-1] == "'":
            clean_v = v[1:-1]
        opts.append({"label": str(k), "value": clean_v})
    return opts


def _resolve_field_widget(mtype: str, valuekey: str, vtype: str) -> Dict[str, Any]:
    """Match original GUI_ElementEdit.MediaEdit.update_media_element_prop() widget definitions."""
    # Enum dropdowns (select)
    if valuekey == "label_color":
        return {"kind": "select", "enum": "label_colors"}
    if valuekey == "align":
        return {"kind": "select", "enum": "left_right" if mtype == "HPLabel" else "alignments"}
    if valuekey == "head_align":
        return {"kind": "select", "enum": "alignments"}
    if valuekey == "vertical_align":
        return {"kind": "select", "enum": "vertical_alignments"}
    if valuekey == "projection":
        return {"kind": "select", "enum": "projection"}
    if valuekey == "fill_mode":
        return {"kind": "select", "enum": "fill_mode"}
    if valuekey == "fit_axis":
        return {"kind": "select", "enum": "fit_axis"}
    if valuekey == "sub_align":
        return {"kind": "select", "enum": "chatalign"}
    if valuekey == "speed_formula":
        return {"kind": "select", "enum": "formulas"}
    if valuekey == "ht_target":
        return {"kind": "select", "enum": "charactor_columns", "include_custom_cols": True}
    if valuekey == "loop" or vtype == "bool":
        return {"kind": "select", "enum": "true_false", "is_bool": True}

    # Media object references (dropdown with $ prefix handling)
    if valuekey == "Main_Text":
        return {"kind": "media_ref", "ref_type": "text", "presets": ["Text()"]}
    if valuekey == "Header_Text":
        return {"kind": "media_ref", "ref_type": "text", "presets": ["None", "Text()"]}
    if valuekey == "sub_Bubble":
        return {"kind": "media_ref", "ref_type": "subbubble", "presets": ["Bubble()"]}
    if valuekey == "sub_Anime":
        return {"kind": "media_ref", "ref_type": "anime", "presets": ["None"]}

    # Position combobox (either existing Pos/FreePos/PosGrid/BezierCurve or manual [x, y])
    if valuekey == "pos" and mtype in ("Bubble", "Balloon", "DynamicBubble", "ChatWindow", "Animation", "Sprite", "Background", "BezierCurve"):
        return {"kind": "pos_combo", "allow_bezier": mtype != "BezierCurve"}
    if valuekey == "anchor" and mtype == "BezierCurve":
        return {"kind": "pos_combo", "allow_bezier": False}

    # Color pickers
    if valuekey in ("color", "edge_color"):
        return {"kind": "color"}

    # File pickers
    if valuekey == "fontfile":
        return {"kind": "file", "file_kind": "font"}
    if valuekey in ("filepath", "eyepath", "mouthpath", "fg_path", "bg_path", "sub_icon"):
        if mtype in ("Audio", "BGM"):
            return {"kind": "file", "file_kind": "audio"}
        return {"kind": "file", "file_kind": "image"}

    # Numeric spinboxes with exact original min/max/step
    num_ranges: Dict[tuple, tuple] = {
        ("PosGrid", "x_step"): (1, 100, 1),
        ("PosGrid", "y_step"): (1, 100, 1),
        ("BezierCurve", "frame_point"): (0, 3000, 5),
        ("Text", "fontsize"): (0, 300, 5),
        ("StrokeText", "fontsize"): (0, 300, 5),
        ("RichText", "fontsize"): (0, 300, 5),
        ("HPLabel", "fontsize"): (0, 300, 5),
        ("Text", "line_limit"): (0, 100, 1),
        ("StrokeText", "line_limit"): (0, 100, 1),
        ("RichText", "line_limit"): (0, 100, 1),
        ("HPLabel", "width"): (0, 1000, 50),
        ("HPLabel", "repeat"): (0, 100, 1),
        ("StrokeText", "edge_width"): (0, 30, 1),
        ("RichText", "scale"): (0.1, 3.0, 0.1),
        ("Bubble", "line_distance"): (0.8, 3.0, 0.1),
        ("Balloon", "line_distance"): (0.8, 3.0, 0.1),
        ("DynamicBubble", "line_distance"): (0.8, 3.0, 0.1),
        ("Bubble", "mt_rotate"): (-180, 180, 1),
        ("Balloon", "mt_rotate"): (-180, 180, 1),
        ("Bubble", "ht_rotate"): (-180, 180, 1),
        ("Balloon", "ht_rotate"): (-180, 180, 1),
        ("Bubble", "line_num_est"): (1, 10, 1),
        ("Balloon", "line_num_est"): (1, 10, 1),
        ("ChatWindow", "sub_distance"): (0, 1000, 10),
        ("Animation", "tick"): (1, 30, 1),
        ("Sprite", "tick"): (1, 30, 1),
        ("Sprite", "blink_mean"): (0.5, 10.0, 0.1),
        ("Sprite", "blink_std"): (0.0, 3.0, 0.1),
        ("Audio", "volume"): (0, 100, 10),
        ("BGM", "volume"): (0, 100, 10),
    }
    if valuekey == "scale" and mtype in ("Bubble", "Balloon", "DynamicBubble", "ChatWindow", "Animation", "Sprite", "Background"):
        return {"kind": "number", "min": 0.1, "max": 3.0, "step": 0.05}
    if (mtype, valuekey) in num_ranges:
        mn, mx, st = num_ranges[(mtype, valuekey)]
        return {"kind": "number", "min": mn, "max": mx, "step": st}
    if vtype in ("int", "float"):
        return {"kind": "number", "step": 1 if vtype == "int" else 0.1}

    return {"kind": "text"}


@app.get("/api/schema")
def api_get_schema() -> Dict[str, Any]:
    """Export original GUI_TableStruct_ZH schema, NewElement Chinese metadata, and exact widget rules."""
    media_schemas: Dict[str, Any] = {}
    mdf_struct = EditTableStruct.get("MediaDef", {})
    for key, val in mdf_struct.items():
        if key.endswith(".args") or not isinstance(val, dict):
            continue
        sections = []
        for sep_name, sep_def in val.items():
            if not isinstance(sep_def, dict):
                continue
            fields = []
            for fkey, fdef in (sep_def.get("Content") or {}).items():
                if not isinstance(fdef, dict):
                    continue
                vkey = fdef.get("valuekey", fkey)
                vtype = fdef.get("vtype", "str")
                fields.append(
                    {
                        "key": fkey,
                        "valuekey": vkey,
                        "label": str(fdef.get("ktext", fkey)).rstrip("：:"),
                        "tooltip": fdef.get("tooltip") or "",
                        "vitem": fdef.get("vitem", "entry"),
                        "ditem": fdef.get("ditem", "label"),
                        "dtext": fdef.get("dtext", ""),
                        "vtype": vtype,
                        "default": fdef.get("default"),
                        "widget": _resolve_field_widget(key, vkey, vtype),
                    }
                )
            sections.append(
                {
                    "id": sep_name,
                    "title": sep_def.get("Text", sep_name),
                    "command": sep_def.get("Command"),
                    "fields": fields,
                }
            )
        media_schemas[key] = sections

    # Export original NewElement Chinese names & hover tooltips per category
    new_elements: Dict[str, List[Dict[str, str]]] = {}
    type_labels: Dict[str, str] = {}
    for cat_key in MEDIA_CATEGORIES:
        cat_items: List[Dict[str, str]] = []
        raw_cat = NewElement.get(cat_key, {})
        for sub_type, meta in raw_cat.items():
            label = str(meta.get("text", sub_type))
            tooltip = str(meta.get("tooltip", ""))
            type_labels[sub_type] = label
            cat_items.append(
                {
                    "type": sub_type,
                    "label": label,
                    "tooltip": tooltip,
                }
            )
        new_elements[cat_key] = cat_items

    return {
        "ok": True,
        "categories": MEDIA_CATEGORIES,
        "new_elements": new_elements,
        "type_labels": type_labels,
        "media_schemas": media_schemas,
        "enums": {
            "label_colors": _clean_enum_options(label_colors),
            "alignments": _clean_enum_options(alignments),
            "vertical_alignments": _clean_enum_options(vertical_alignments),
            "chatalign": _clean_enum_options(chatalign),
            "projection": _clean_enum_options(projection),
            "fill_mode": _clean_enum_options(fill_mode),
            "fit_axis": _clean_enum_options(fit_axis),
            "left_right": _clean_enum_options(left_right),
            "formulas": _clean_enum_options(formulas),
            "charactor_columns": _clean_enum_options(charactor_columns),
            "true_false": _clean_enum_options(True_False),
        },
    }


@app.get("/api/manual")
def api_get_manual() -> Dict[str, Any]:
    """Return built-in operation guides and verified RGL command reference."""
    return {
        "ok": True,
        "official_url": OFFICIAL_MANUAL_URL,
        "categories": COMMAND_CATEGORIES,
        "guides": OPERATION_GUIDES,
        "commands": RGL_COMMANDS,
    }


@app.get("/api/preferences")
def api_get_preferences() -> Dict[str, Any]:
    vals = dict(rpl_preference.get_struct())
    ui_prefs = _load_ui_prefs()
    vals["ui_theme"] = ui_prefs.get("ui_theme", "light")
    return {
        "ok": True,
        "file": str(rpl_preference.file),
        "values": vals,
        "ui_theme": vals["ui_theme"],
        "defaults": {
            **{rpl_preference.keyword[k]: v for k, v in rpl_preference.default.items()},
            "ui_theme": "light",
        },
    }


@app.post("/api/preferences")
def api_save_preferences(req: PreferencesUpdateReq) -> Dict[str, Any]:
    incoming = dict(req.values or {})
    ui_theme = incoming.pop("ui_theme", None)
    if ui_theme is not None:
        _save_ui_prefs({"ui_theme": str(ui_theme)})

    if incoming:
        current = rpl_preference.get_struct()
        current.update(incoming)
        rpl_preference.set_struct(dict_input=current)
        rpl_preference.execute()
        try:
            rpl_preference.dump_json()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to save preference.json: {exc}")
        # Sync MCP module URL if updated
        mcp_mod.TTS_SERVER_URL = str(rpl_preference.local_tts_url).strip() or "http://127.0.0.1:9880"

    vals = dict(rpl_preference.get_struct())
    ui_prefs = _load_ui_prefs()
    vals["ui_theme"] = ui_prefs.get("ui_theme", "light")
    return {"ok": True, "values": vals, "ui_theme": vals["ui_theme"]}


# ---------------------------------------------------------------------------
# Project Management Endpoints (New / Open / Save / Save As / Config / Import / Export)
# ---------------------------------------------------------------------------


@app.get("/api/projects")
def api_list_projects() -> Dict[str, Any]:
    found: List[Dict[str, Any]] = []
    seen = set()

    # 1) Installation-local recent projects from cache/recent_projects.json
    recent_file = RECENT_PROJECTS_PATH
    if recent_file.is_file():
        try:
            raw = json.loads(recent_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    p = Path(item.get("path", "")).expanduser()
                    if p.is_file():
                        rp = str(p.resolve())
                        if rp not in seen:
                            seen.add(rp)
                            found.append({"name": item.get("name") or p.stem, "filename": p.name, "path": rp, "recent": True})
        except Exception:
            pass

    # 2) Workspace scan (tutorial project prioritized cleanly when no recent history exists)
    workspace_items: List[Dict[str, Any]] = []
    for root in (TUTORIAL_DIR, SAMPLE_DIR, REPO_ROOT):
        if not root.is_dir():
            continue
        pattern = "*.rgpj" if root == REPO_ROOT else "**/*.rgpj"
        for p in sorted(root.glob(pattern)):
            rp = str(p.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            title = p.stem
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                title = (d.get("config") or {}).get("Name") or p.stem
            except Exception:
                pass
            workspace_items.append({"name": title, "filename": p.name, "path": rp, "recent": False})

    workspace_items.sort(
        key=lambda x: (
            0 if "雾港钟楼" in x["filename"] else (1 if "坏消息" in x["filename"] else (2 if "rainy_bookstore" in x["filename"] else 3)),
            x["filename"],
        )
    )
    found.extend(workspace_items)
    return {"ok": True, "projects": found}


@app.get("/api/project/mtime")
def api_project_mtime(path: str = Query(...)) -> Dict[str, Any]:
    proj_file = Path(path).expanduser().resolve()
    if not proj_file.is_file():
        raise HTTPException(status_code=404, detail=f"Project not found: {proj_file}")
    st = proj_file.stat()
    return {"ok": True, "mtime_ns": int(st.st_mtime_ns), "size": int(st.st_size)}


@app.get("/api/project")
def api_get_project(path: str = Query(...)) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(path)
    logfile = data.get("logfile", {})
    cfg = data.get("config", {})
    _record_recent_project(cfg.get("Name") or proj_file.stem, str(proj_file))

    scripts: Dict[str, Any] = {}
    chartab = data.get("chartab", {})
    mediadef = data.get("mediadef", {})
    known_chars = sorted({str(k).split(".", 1)[0] for k in chartab.keys()})
    known_medias = sorted(str(k) for k in mediadef.keys())
    proj_fps = int((cfg or {}).get("frame_rate") or 30)

    with mcp_mod._project_context(str(proj_file)):
        for sname, sstruct in logfile.items():
            rgl = mcp_mod.RplGenLog(dict_input=sstruct)
            rgl_text = rgl.export()
            analysis = rust_bridge.analyze_rgl(
                rgl_text,
                known_chars=known_chars,
                known_medias=known_medias,
                fps=proj_fps,
            )
            # For ultra-large million-char scripts, keep initial rows bounded and let Storyboard fetch paginated slices
            total_items = len(sstruct) if isinstance(sstruct, dict) else 0
            if total_items <= 800:
                rows = _script_struct_to_rows(sstruct)
                rows_truncated = False
            else:
                sl = rust_bridge.get_storyboard_slice(rgl_text, offset=0, limit=300, query="", filter_mode="all", fps=proj_fps)
                rows = sl.get("rows", [])
                rows_truncated = True
            scripts[sname] = {
                "rgl_text": rgl_text,
                "rows": rows,
                "rows_truncated": rows_truncated,
                "analysis": analysis,
            }

    custom_cols: List[str] = []
    try:
        ct = CharTable(dict_input=chartab)
        custom_cols = list(ct.customize_col)
    except Exception:
        pass

    return {
        "ok": True,
        "project_path": str(proj_file),
        "project_mtime": _get_file_mtime_ns(proj_file),
        "config": cfg,
        "chartab": chartab,
        "custom_columns": custom_cols,
        "mediadef": data.get("mediadef", {}),
        "scripts": scripts,
    }


@app.post("/api/project/new")
def api_new_project(req: NewProjectReq) -> Dict[str, Any]:
    target = Path(req.project_path).expanduser().resolve()
    if target.suffix.lower() != ".rgpj":
        target = target.with_suffix(".rgpj")

    cfg = RplConfig()
    cfg.Name = req.name.strip() or target.stem
    cfg.Width = int(req.width)
    cfg.Height = int(req.height)
    cfg.frame_rate = int(req.frame_rate)

    if req.use_template:
        mediadef = {
            "默认黑底": {"type": "Background", "filepath": "black", "pos": [0, 0], "scale": 1.0, "label_color": "Violet"},
            "黑体": {"type": "Text", "fontfile": "./assets/SourceHanSansCN-Regular.otf", "fontsize": 40, "color": [255, 255, 255, 255], "line_limit": 26, "label_color": "Lavender"},
            "人名黑体": {"type": "Text", "fontfile": "./assets/SourceHanSansCN-Heavy.otf", "fontsize": 44, "color": [255, 224, 130, 255], "line_limit": 16, "label_color": "Lavender"},
            "默认气泡": {
                "type": "Bubble",
                "filepath": None,
                "Main_Text": "黑体",
                "Header_Text": "人名黑体",
                "pos": [0, 0],
                "mt_pos": [120, 820],
                "ht_pos": [120, 755],
                "ht_target": "Name",
                "align": "left",
                "line_distance": 1.5,
                "scale": 1.0,
                "label_color": "Iris",
            },
        }
        chartab = {
            "KP.default": {
                "Name": "KP",
                "Subtype": "default",
                "Animation": "NA",
                "Bubble": "默认气泡",
                "Voice": "NA",
                "SpeechRate": 0,
                "PitchRate": 0,
            }
        }
        init_rgl = "# 新建剧本\n<background>:默认黑底\n[KP]:欢迎使用 TRPG-Replay Studio！{*}\n"
    else:
        mediadef = {}
        chartab = {}
        init_rgl = "# 空白剧本\n"

    rgl = RplGenLog(string_input=init_rgl)

    proj_data = {
        "config": cfg.get_struct(),
        "mediadef": mediadef,
        "chartab": chartab,
        "logfile": {"剧本1": rgl.struct},
    }
    _save_rgpj(target, proj_data)
    _record_recent_project(cfg.Name, str(target))
    return {"ok": True, "project_path": str(target), "name": cfg.Name}


@app.post("/api/project/save_as")
def api_save_as(req: SaveAsReq) -> Dict[str, Any]:
    src, data = _load_rgpj(req.project_path)
    dst = Path(req.target_path).expanduser().resolve()
    if dst.suffix.lower() != ".rgpj":
        dst = dst.with_suffix(".rgpj")
    _save_rgpj(dst, data)
    _record_recent_project((data.get("config") or {}).get("Name") or dst.stem, str(dst))
    return {"ok": True, "project_path": str(dst)}


@app.post("/api/project/config")
def api_update_config(req: UpdateConfigReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    cfg = data.get("config") or {}
    cfg.update(req.config or {})
    # Normalize types
    if "Width" in cfg:
        cfg["Width"] = int(cfg["Width"])
    if "Height" in cfg:
        cfg["Height"] = int(cfg["Height"])
    if "frame_rate" in cfg:
        cfg["frame_rate"] = int(cfg["frame_rate"])
    if isinstance(cfg.get("Zorder"), str):
        cfg["Zorder"] = [x.strip() for x in cfg["Zorder"].split(",") if x.strip()]
    data["config"] = cfg
    _save_rgpj(proj_file, data)
    return {"ok": True, "config": cfg, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/import_files")
def api_import_files(req: ImportFilesReq) -> Dict[str, Any]:
    """Import original RplGen scripts (.rgl/.tsv/.txt) OR raw media assets (images/audio/fonts)."""
    proj_file, data = _load_rgpj(req.project_path)
    mediadef = data.setdefault("mediadef", {})
    chartab = data.setdefault("chartab", {})
    logfile = data.setdefault("logfile", {})
    summary: List[str] = []

    img_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
    aud_exts = {".wav", ".mp3", ".ogg", ".flac"}
    font_exts = {".ttf", ".otf", ".ttc"}

    with mcp_mod._project_context(str(proj_file)):
        for raw_p in req.file_paths:
            src = Path(raw_p).expanduser().resolve()
            if not src.is_file():
                summary.append(f"跳过不存在的文件: {raw_p}")
                continue
            ext = src.suffix.lower()

            # Case 1: Image / Audio / Font -> copy to project media/ and register MediaDef
            if ext in img_exts | aud_exts | font_exts:
                media_dir = proj_file.parent / "media"
                media_dir.mkdir(parents=True, exist_ok=True)
                dst = media_dir / src.name
                if src != dst:
                    shutil.copy2(src, dst)
                rel_ref = f"@/media/{src.name}"
                base_name = src.stem
                key = base_name
                if req.import_mode == "add":
                    while key in mediadef:
                        key += "_new"
                if ext in img_exts:
                    mtype = req.target_type if req.target_type in ("Background", "Animation", "Bubble", "Balloon", "DynamicBubble", "ChatWindow") else None
                    if not mtype:
                        mtype = "Animation"
                        try:
                            from PIL import Image
                            with Image.open(dst) as im:
                                w, h = im.size
                                if w >= 1000 and w / max(h, 1) >= 1.5:
                                    mtype = "Background"
                        except Exception:
                            pass
                    if mtype == "Background":
                        mediadef[key] = {"type": "Background", "filepath": rel_ref, "pos": [0, 0], "scale": 1.0, "label_color": "Violet"}
                    elif mtype in ("Bubble", "Balloon", "DynamicBubble", "ChatWindow"):
                        mediadef[key] = {
                            "type": mtype,
                            "filepath": rel_ref,
                            "Main_Text": "None",
                            "Header_Text": "None",
                            "pos": [0, 0],
                            "mt_pos": [100, 820],
                            "ht_pos": [100, 760],
                            "ht_target": "Name",
                            "align": "left",
                            "line_distance": 1.5,
                            "scale": 1.0,
                            "label_color": "Iris",
                        }
                    else:
                        mediadef[key] = {"type": "Animation", "filepath": rel_ref, "pos": [0, 0], "scale": 1.0, "tick": 1, "loop": True, "label_color": "Caribbean"}
                    summary.append(f"导入图片素材 → {mtype} [{key}] ({rel_ref})")
                elif ext in aud_exts:
                    atype = req.target_type if req.target_type in ("Audio", "BGM") else "Audio"
                    if atype == "BGM":
                        mediadef[key] = {"type": "BGM", "filepath": rel_ref, "volume": 100, "loop": True, "label_color": "Forest"}
                    else:
                        mediadef[key] = {"type": "Audio", "filepath": rel_ref, "volume": 100, "label_color": "Forest"}
                    summary.append(f"导入音频素材 → {atype} [{key}] ({rel_ref})")
                else:
                    ttype = req.target_type if req.target_type in ("Text", "StrokeText") else "Text"
                    if ttype == "StrokeText":
                        mediadef[key] = {"type": "StrokeText", "fontfile": rel_ref, "fontsize": 40, "color": [255, 255, 255, 255], "line_limit": 20, "edge_color": [0, 0, 0, 255], "edge_width": 2, "projection": "C", "label_color": "Lavender"}
                    else:
                        mediadef[key] = {"type": "Text", "fontfile": rel_ref, "fontsize": 40, "color": [255, 255, 255, 255], "line_limit": 20, "label_color": "Lavender"}
                    summary.append(f"导入字体素材 → {ttype} [{key}] ({rel_ref})")
                continue

            # Case 2: RplGen script files (.rgl / .tsv / .txt / .csv)
            parsed_scores = {}
            for kind, cls in (("mediadef", MediaDef), ("chartab", CharTable), ("rplgenlog", RplGenLog)):
                try:
                    obj = cls(file_input=str(src))
                    parsed_scores[kind] = obj
                except Exception:
                    parsed_scores[kind] = cls()

            # Prefer explicit extension hint first
            if ext == ".rgl":
                best_kind = "rplgenlog"
            elif ext in (".tsv", ".csv"):
                best_kind = "chartab"
            else:
                best_kind = max(parsed_scores, key=lambda k: len(parsed_scores[k].struct))

            best_obj = parsed_scores[best_kind]
            if best_kind == "mediadef":
                cnt = 0
                for k, v in best_obj.struct.items():
                    if isinstance(v, dict) and v.get("type") in ("comment", "blank"):
                        continue
                    k_new = k
                    if req.import_mode == "add":
                        while k_new in mediadef:
                            k_new += "_new"
                    mediadef[k_new] = v
                    cnt += 1
                summary.append(f"导入媒体定义 [{src.name}]: {cnt} 个媒体对象")
            elif best_kind == "chartab":
                cnt = 0
                for k, v in best_obj.struct.items():
                    k_new = k
                    if req.import_mode == "add":
                        while k_new in chartab:
                            k_new += "_new"
                    chartab[k_new] = v
                    cnt += 1
                summary.append(f"导入角色表 [{src.name}]: {cnt} 条角色配置")
            else:
                sname = src.stem
                while sname in logfile:
                    sname += "_new"
                logfile[sname] = best_obj.struct
                summary.append(f"导入剧本文件 [{sname}]: {len(best_obj.struct)} 行")

    _save_rgpj(proj_file, data)
    return {"ok": True, "summary": summary, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/export_files")
def api_export_files(req: ExportFilesReq) -> Dict[str, Any]:
    """Export MediaObject.txt, CharactorTable.tsv, and all .rgl scripts (original GUI parity)."""
    proj_file, data = _load_rgpj(req.project_path)
    out_dir = Path(req.target_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    exported: List[str] = []

    with mcp_mod._project_context(str(proj_file)):
        mdf = MediaDef(dict_input=data.get("mediadef", {}))
        mdf_path = out_dir / "MediaObject.txt"
        mdf_path.write_text(mdf.export(), encoding="utf-8")
        exported.append(str(mdf_path))

        ctb = CharTable(dict_input=data.get("chartab", {}))
        ctb_path = out_dir / "CharactorTable.tsv"
        ctb_df = ctb.export()
        ctb_df.to_csv(ctb_path, sep="\t", index=False, encoding="utf-8")
        exported.append(str(ctb_path))

        for sname, sstruct in (data.get("logfile") or {}).items():
            rgl = RplGenLog(dict_input=sstruct)
            safe_name = "".join(c if c not in '\\/:*?"<>|' else "_" for c in sname)
            rgl_path = out_dir / f"{safe_name}.rgl"
            rgl_path.write_text(rgl.export(), encoding="utf-8")
            exported.append(str(rgl_path))

    return {"ok": True, "target_dir": str(out_dir), "files": exported}


@app.post("/api/project/export_bundle")
def api_export_bundle(req: ExportBundleReq) -> Dict[str, Any]:
    """Export a complete portable project bundle (.zip or folder) containing .rgpj and all referenced assets."""
    from studio_server.project_exporter import export_project_bundle

    t0 = time.time()
    log_hub.emit(
        f"开始完整打包导出工程（格式={req.export_format}）：{req.project_path}",
        level="INFO",
        source="ExportBundle",
    )
    try:
        res = export_project_bundle(
            project_path=req.project_path,
            target_path=req.target_path,
            export_format=req.export_format,
            include_builtin_assets=req.include_builtin_assets,
            include_text_scripts=req.include_text_scripts,
        )
    except ValueError as exc:
        log_hub.emit(f"完整工程导出校验失败：{exc}", level="WARN", source="ExportBundle")
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        log_hub.emit(f"完整工程导出失败：{exc}", level="ERROR", source="ExportBundle")
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        log_hub.emit(f"完整工程导出异常：{exc}\n{traceback.format_exc()}", level="ERROR", source="ExportBundle")
        raise HTTPException(status_code=500, detail=f"完整工程导出失败: {exc}")

    elapsed = time.time() - t0
    log_hub.emit(
        f"完整工程打包完成（耗时 {elapsed:.2f}s）：{res.get('output_path')} | 复制素材 {res.get('copied_count', 0)} 个 | 缺失 {res.get('missing_count', 0)} 个",
        level="WARN" if res.get("missing_count") else "INFO",
        source="ExportBundle",
    )
    for mf in (res.get("missing_files") or [])[:15]:
        log_hub.emit(
            f"  · 未找到引用素材：{mf.get('source')}（位于 {mf.get('context')}）",
            level="WARN",
            source="ExportBundle",
        )
    return res


# ---------------------------------------------------------------------------
# MediaDef CRUD Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/project/media/upsert")
def api_upsert_media(req: UpsertMediaReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    mediadef = data.setdefault("mediadef", {})
    mediadef[req.media_name] = req.data
    _save_rgpj(proj_file, data)
    return {"ok": True, "media_name": req.media_name, "data": req.data, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/media/delete")
def api_delete_media(req: DeleteMediaReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    mediadef = data.get("mediadef", {})
    if req.media_name not in mediadef:
        raise HTTPException(status_code=404, detail=f"Media '{req.media_name}' not found")
    mediadef.pop(req.media_name)
    _save_rgpj(proj_file, data)
    return {"ok": True, "deleted": req.media_name, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/media/rename")
def api_rename_media(req: RenameMediaReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    mediadef = data.get("mediadef", {})
    if req.old_name not in mediadef:
        raise HTTPException(status_code=404, detail=f"Media '{req.old_name}' not found")
    if req.new_name in mediadef and req.new_name != req.old_name:
        raise HTTPException(status_code=400, detail=f"Media '{req.new_name}' already exists")
    mediadef[req.new_name] = mediadef.pop(req.old_name)
    _save_rgpj(proj_file, data)
    return {"ok": True, "old_name": req.old_name, "new_name": req.new_name, "project_mtime": _get_file_mtime_ns(proj_file)}


# ---------------------------------------------------------------------------
# CharTable CRUD Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/project/character")
def api_upsert_character(req: UpsertCharReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    chartab = data.setdefault("chartab", {})
    key = f"{req.name}.{req.subtype}"
    entry = dict(chartab.get(key) or {
        "Name": req.name,
        "Subtype": req.subtype,
        "Animation": "NA",
        "Bubble": "NA",
        "Voice": "NA",
        "SpeechRate": 0,
        "PitchRate": 0,
    })
    entry["Name"] = req.name
    entry["Subtype"] = req.subtype
    if req.animation is not None:
        entry["Animation"] = req.animation
    if req.bubble is not None:
        entry["Bubble"] = req.bubble

    if req.voice_raw is not None:
        entry["Voice"] = req.voice_raw
    elif req.voice_id is not None:
        if req.voice_id in ("", "NA"):
            entry["Voice"] = "NA"
        else:
            eng = req.engine or "indextts2"
            emo = req.emotion or "neutral"
            entry["Voice"] = f"Local::{eng}:{req.voice_id}:{emo}"

    if req.speech_rate is not None:
        entry["SpeechRate"] = int(req.speech_rate)
    elif req.speed is not None:
        entry["SpeechRate"] = int(round((float(req.speed) - 1.0) * 500))
    entry["PitchRate"] = 0

    if req.custom_fields:
        for ck, cv in req.custom_fields.items():
            entry[ck] = cv

    chartab[key] = entry
    _save_rgpj(proj_file, data)
    return {"ok": True, "key": key, "entry": entry, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/character/delete")
def api_delete_character(req: DeleteCharReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    chartab = data.get("chartab", {})
    removed = []
    if req.subtype:
        key = f"{req.name}.{req.subtype}"
        if key in chartab:
            chartab.pop(key)
            removed.append(key)
    else:
        for k in list(chartab.keys()):
            if k.startswith(f"{req.name}."):
                chartab.pop(k)
                removed.append(k)
    _save_rgpj(proj_file, data)
    return {"ok": True, "removed": removed, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/character/rename")
def api_rename_character(req: RenameCharReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    chartab = data.get("chartab", {})
    if req.old_subtype and req.new_subtype:
        old_k = f"{req.old_name}.{req.old_subtype}"
        new_k = f"{req.new_name}.{req.new_subtype}"
        if old_k not in chartab:
            raise HTTPException(status_code=404, detail=f"Subtype '{old_k}' not found")
        if new_k in chartab and new_k != old_k:
            raise HTTPException(status_code=400, detail=f"Subtype '{new_k}' already exists")
        sec = chartab.pop(old_k)
        sec["Name"] = req.new_name
        sec["Subtype"] = req.new_subtype
        chartab[new_k] = sec
    else:
        for k in list(chartab.keys()):
            if k.startswith(f"{req.old_name}."):
                sub = k.split(".", 1)[1]
                sec = chartab.pop(k)
                sec["Name"] = req.new_name
                chartab[f"{req.new_name}.{sub}"] = sec
    _save_rgpj(proj_file, data)
    return {"ok": True, "project_mtime": _get_file_mtime_ns(proj_file)}


# ---------------------------------------------------------------------------
# Script CRUD Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/project/script")
def api_save_script(req: SaveScriptReq) -> Dict[str, Any]:
    res = mcp_mod.write_script(
        project_path=req.project_path,
        script_name=req.script_name,
        rgl_text=req.rgl_text,
    )
    if res.get("ok"):
        proj_p = Path(req.project_path).expanduser().resolve()
        proj_data = json.loads(proj_p.read_text(encoding="utf-8"))
        chartab = proj_data.get("chartab", {})
        mediadef = proj_data.get("mediadef", {})
        fps = int((proj_data.get("config") or {}).get("frame_rate") or 30)
        known_chars = sorted({str(k).split(".", 1)[0] for k in chartab.keys()})
        known_medias = sorted(str(k) for k in mediadef.keys())
        res["analysis"] = rust_bridge.analyze_rgl(req.rgl_text, known_chars=known_chars, known_medias=known_medias, fps=fps)
        res["project_mtime"] = _get_file_mtime_ns(proj_p)
        sstruct = proj_data.get("logfile", {}).get(req.script_name, {})
        if len(sstruct) <= 800:
            res["rows"] = _script_struct_to_rows(sstruct)
            res["rows_truncated"] = False
        else:
            sl = rust_bridge.get_storyboard_slice(req.rgl_text, offset=0, limit=300, query="", filter_mode="all", fps=fps)
            res["rows"] = sl.get("rows", [])
            res["rows_truncated"] = True
    return res


@app.post("/api/project/script/new")
def api_new_script(req: NewScriptReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    logfile = data.setdefault("logfile", {})
    if req.script_name in logfile:
        raise HTTPException(status_code=400, detail=f"Script '{req.script_name}' already exists")
    rgl_text = req.rgl_text if req.rgl_text is not None else f"# {req.script_name}\n"
    with mcp_mod._project_context(str(proj_file)):
        rgl = RplGenLog(string_input=rgl_text)
    logfile[req.script_name] = rgl.struct
    _save_rgpj(proj_file, data)
    return {"ok": True, "script_name": req.script_name, "rows": _script_struct_to_rows(rgl.struct), "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/script/delete")
def api_delete_script(req: DeleteScriptReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    logfile = data.get("logfile", {})
    if req.script_name not in logfile:
        raise HTTPException(status_code=404, detail=f"Script '{req.script_name}' not found")
    logfile.pop(req.script_name)
    _save_rgpj(proj_file, data)
    return {"ok": True, "deleted": req.script_name, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/script/rename")
def api_rename_script(req: RenameScriptReq) -> Dict[str, Any]:
    proj_file, data = _load_rgpj(req.project_path)
    logfile = data.get("logfile", {})
    if req.old_name not in logfile:
        raise HTTPException(status_code=404, detail=f"Script '{req.old_name}' not found")
    if req.new_name in logfile and req.new_name != req.old_name:
        raise HTTPException(status_code=400, detail=f"Script '{req.new_name}' already exists")
    logfile[req.new_name] = logfile.pop(req.old_name)
    _save_rgpj(proj_file, data)
    return {"ok": True, "old_name": req.old_name, "new_name": req.new_name, "project_mtime": _get_file_mtime_ns(proj_file)}


@app.post("/api/project/script/asterisk_marks")
def api_script_asterisk_marks(req: AsteriskMarksReq) -> Dict[str, Any]:
    """Add {*} pending TTS markers to dialogue lines, or remove {*} / * markers (parity with original GUI_CodeView)."""
    proj_file, data = _load_rgpj(req.project_path)
    logfile = data.get("logfile") or {}
    if req.script_name not in logfile:
        raise HTTPException(status_code=404, detail=f"Script '{req.script_name}' not found")

    action = (req.action or "add").strip().lower()
    if action not in ("add", "remove_pending", "remove_all"):
        raise HTTPException(status_code=400, detail=f"Unsupported action: {req.action}")

    chartab = data.get("chartab") or {}
    mediadef = data.get("mediadef") or {}
    fps = int((data.get("config") or {}).get("frame_rate") or 30)

    add_count = 0
    already_marked_count = 0
    skipped_no_voice_count = 0
    removed_pending = 0
    removed_voice = 0
    missing_lines: List[int] = []

    with mcp_mod._project_context(str(proj_file)):
        try:
            if req.rgl_text is not None:
                rgl = RplGenLog(string_input=req.rgl_text)
            else:
                rgl = RplGenLog(dict_input=logfile[req.script_name])
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"剧本解析失败: {exc}")

        for idx, sec in rgl.struct.items():
            if not isinstance(sec, dict) or sec.get("type") != "dialog":
                continue
            sset = sec.setdefault("sound_set", {})
            if action == "add":
                if "{*}" in sset or "*" in sset:
                    already_marked_count += 1
                    continue
                c0 = (sec.get("charactor_set") or {}).get("0") or {}
                cname = str(c0.get("name", "")).strip()
                csub = str(c0.get("subtype", "default")).strip() or "default"
                main_key = f"{cname}.{csub}"
                if main_key not in chartab:
                    if str(idx).isdigit():
                        missing_lines.append(int(idx) + 1)
                    if not req.only_voiced:
                        sset["{*}"] = {"sound": None, "time": None}
                        add_count += 1
                else:
                    voice_val = str((chartab[main_key] or {}).get("Voice", "NA") or "NA").strip()
                    if (not req.only_voiced) or (voice_val.upper() != "NA" and voice_val != ""):
                        sset["{*}"] = {"sound": None, "time": None}
                        add_count += 1
                    else:
                        skipped_no_voice_count += 1
            else:
                if "{*}" in sset:
                    sset.pop("{*}", None)
                    removed_pending += 1
                if action == "remove_all" and "*" in sset:
                    sset.pop("*", None)
                    removed_voice += 1

        exported_text = rgl.export()
        # Re-parse exported text to ensure line indices and struct stay completely consistent
        rgl_clean = RplGenLog(string_input=exported_text)
        sstruct = rgl_clean.struct

    logfile[req.script_name] = sstruct
    data["logfile"] = logfile
    _save_rgpj(proj_file, data)

    known_chars = sorted({str(k).split(".", 1)[0] for k in chartab.keys()})
    known_medias = sorted(str(k) for k in mediadef.keys())
    analysis = rust_bridge.analyze_rgl(exported_text, known_chars=known_chars, known_medias=known_medias, fps=fps)
    if len(sstruct) <= 800:
        rows = _script_struct_to_rows(sstruct)
        rows_truncated = False
    else:
        sl = rust_bridge.get_storyboard_slice(exported_text, offset=0, limit=300, query="", filter_mode="all", fps=fps)
        rows = sl.get("rows", [])
        rows_truncated = True

    if action == "add":
        log_hub.emit(
            f"剧本「{req.script_name}」一键添加 {{*}}：新增 {add_count} 句，已有 {already_marked_count} 句，跳过无音色 {skipped_no_voice_count} 句，未定义角色 {len(missing_lines)} 行",
            level="INFO",
            source="ScriptTools",
        )
    else:
        log_hub.emit(
            f"剧本「{req.script_name}」移除星标：移除待合成 {{*}} {removed_pending} 句，已合成语音星标 {removed_voice} 句",
            level="INFO",
            source="ScriptTools",
        )

    return {
        "ok": True,
        "action": action,
        "add_count": add_count,
        "already_marked_count": already_marked_count,
        "skipped_no_voice_count": skipped_no_voice_count,
        "removed_pending": removed_pending,
        "removed_voice": removed_voice,
        "missing_lines": missing_lines,
        "rgl_text": exported_text,
        "rows": rows,
        "rows_truncated": rows_truncated,
        "analysis": analysis,
        "project_mtime": _get_file_mtime_ns(proj_file),
    }


# ---------------------------------------------------------------------------
# Live Single-Object Preview (MediaDef & CharTable Canvas, parity with original GUI)
# ---------------------------------------------------------------------------


@app.post("/api/preview/object")
def api_preview_object(req: PreviewObjectReq) -> Dict[str, Any]:
    """Render a single MediaDef object or CharTable subtype onto a 1080p canvas via isolated worker."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    res = render_client.request(
        {
            "op": "preview_object",
            "project_path": req.project_path,
            "kind": req.kind,
            "key": req.key,
            "cache_dir": str(CACHE_DIR),
        },
        timeout=30.0,
    )
    if not res.get("ok"):
        status = int(res.get("status_code") or 500)
        detail = res.get("detail") or res.get("error") or "Object preview failed"
        raise HTTPException(status_code=status, detail=detail)
    return {
        "ok": True,
        "image_path": res["image_path"],
        "info": res.get("info", ""),
        "ts": int(time.time() * 1000),
    }


# ---------------------------------------------------------------------------
# Media & Local File Serving
# ---------------------------------------------------------------------------


@app.get("/api/media")
def api_get_media(project_path: str = Query(...), ref: str = Query(...)):
    target = _resolve_media_path(project_path, ref)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Media file not found: {ref}")
    return FileResponse(str(target))


@app.get("/api/file")
def api_get_local_file(path: str = Query(...)):
    target = Path(path).expanduser().resolve()
    try:
        target.relative_to(REPO_ROOT.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access outside repository root is forbidden")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(target))


# ---------------------------------------------------------------------------
# Voice Library, TTS & Audio QA Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/tts/status")
def api_tts_status() -> Dict[str, Any]:
    raw = dict(mcp_mod.tts_server_status() or {})
    is_online = bool(raw.get("online", False))
    health = raw.get("health") or {}
    gpu = health.get("gpu") or {}
    vram_mb = gpu.get("vram_allocated_mb")
    vram_gb = round(float(vram_mb) / 1024.0, 2) if vram_mb is not None else None
    return {
        **raw,
        "ok": True,
        "online": is_online,
        "server_online": is_online,
        "loaded_engine": health.get("active_engine"),
        "installed_engines": health.get("installed_engines") or [],
        "engine_runtimes": health.get("engine_runtimes") or {},
        "vram_allocated_gb": vram_gb,
        "managed": tts_manager.get_state(),
    }


@app.post("/api/tts/start")
def api_tts_start(req: Optional[TtsStartReq] = None) -> Dict[str, Any]:
    restart = bool(req.restart) if req else False
    warmup = bool(req.warmup) if req else True
    if restart:
        tts_manager.restart(auto_warmup=warmup)
    else:
        tts_manager.ensure_started_async(auto_warmup=warmup)
    return {"ok": True, "managed": tts_manager.get_state()}


@app.get("/api/models/status")
def api_models_status() -> Dict[str, Any]:
    health = tts_manager.ping_health(timeout=0.5)
    runtimes = (health or {}).get("engine_runtimes")
    return {
        "ok": True,
        **inspect_models(engine_runtimes=runtimes),
        "active_engine": (health or {}).get("active_engine"),
        "tts_managed": tts_manager.get_state(),
        "download": model_download_mgr.get_download_state(),
    }


@app.post("/api/tts/warmup")
def api_tts_warmup(req: Optional[TtsWarmupReq] = None) -> Dict[str, Any]:
    """Manually load a local TTS model into GPU VRAM."""
    health = tts_manager.ping_health(timeout=0.8)
    if health is None:
        if not tts_manager.ensure_started(auto_warmup=False):
            st = tts_manager.get_state()
            raise HTTPException(status_code=503, detail=st.get("last_error") or "本地 TTS 服务未就绪")
        health = tts_manager.ping_health(timeout=1.5) or {}

    runtimes = health.get("engine_runtimes") or {}
    models_info = inspect_models(engine_runtimes=runtimes if runtimes else None)
    by_id = {m["id"]: m for m in models_info.get("models") or []}

    target = (req.engine or "").strip().lower() if (req and req.engine) else ""
    if not target:
        for cand, mid in (("qwen3", "qwen3_base"), ("indextts2", "indextts2"), ("qwen3_design", "qwen3_design")):
            if (by_id.get(mid) or {}).get("status") == "ready":
                target = cand
                break
    if not target:
        target = "qwen3"

    log_hub.emit(f"正在手动载入本地 TTS 引擎「{target}」到显存...", level="INFO", source="LocalTTS")
    try:
        resp = requests.post(f"{mcp_mod.TTS_SERVER_URL}/warmup", params={"engine": target}, timeout=180)
    except Exception as exc:
        log_hub.emit(f"手动载入 TTS 模型失败: {exc}", level="ERROR", source="LocalTTS")
        raise HTTPException(status_code=503, detail=f"连接本地 TTS 服务失败: {exc}")

    if resp.status_code != 200:
        detail = resp.text[:400]
        try:
            detail = resp.json().get("detail") or detail
        except Exception:
            pass
        log_hub.emit(f"手动载入「{target}」失败: {detail}", level="ERROR", source="LocalTTS")
        raise HTTPException(status_code=resp.status_code, detail=detail)

    data = resp.json()
    log_hub.emit(f"已成功载入本地 TTS 引擎「{data.get('active_engine') or target}」", level="INFO", source="LocalTTS")
    return {"ok": True, **data}


@app.post("/api/models/download")
def api_models_download(req: ModelDownloadReq) -> Dict[str, Any]:
    return model_download_mgr.start_download(req.models, req.source)


@app.post("/api/models/cancel")
def api_models_cancel() -> Dict[str, Any]:
    return model_download_mgr.cancel_download()


@app.post("/api/tts/unload")
def api_tts_unload() -> Dict[str, Any]:
    return mcp_mod.unload_tts_models()


def _ensure_unique_voice_id(base_id: str) -> str:
    """Return a non-colliding voice folder ID under VOICES_DIR."""
    clean = (base_id or "custom_voice").strip() or "custom_voice"
    if not (VOICES_DIR / clean).exists():
        return clean
    idx = 2
    while (VOICES_DIR / f"{clean[:42]}_{idx}").exists():
        idx += 1
    return f"{clean[:42]}_{idx}"


@app.get("/api/voices")
def api_list_voices() -> Dict[str, Any]:
    res = dict(mcp_mod.list_voices() or {})
    voices = []
    for item in res.get("voices") or []:
        v = dict(item)
        vid = v.get("id") or v.get("voice_id") or ""
        v["id"] = vid
        v["voice_id"] = vid
        voices.append(v)
    res["voices"] = voices
    return res


@app.get("/api/emotions")
def api_list_emotions(voice_id: Optional[str] = None) -> Dict[str, Any]:
    return mcp_mod.list_emotions(voice_id=voice_id)


@app.get("/api/voices/{voice_id}/ref")
def api_voice_ref_audio(voice_id: str):
    wav = (VOICES_DIR / voice_id / "ref.wav").resolve()
    if not wav.is_file():
        raise HTTPException(status_code=404, detail=f"ref.wav not found for voice '{voice_id}'")
    return FileResponse(str(wav), media_type="audio/wav")


@app.post("/api/voices/design")
def api_design_voice(req: VoiceDesignProxyReq):
    url = f"{mcp_mod.TTS_SERVER_URL}/voice_design"
    payload = req.model_dump()
    final_id = payload.get("voice_id") or "custom_voice"
    if req.save_to_library:
        final_id = _ensure_unique_voice_id(final_id)
        payload["voice_id"] = final_id
    try:
        resp = requests.post(url, json=payload, timeout=240)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Local TTS server offline: {exc}")
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
    if req.save_to_library:
        res_json = resp.json()
        if isinstance(res_json, dict) and not res_json.get("voice_id"):
            res_json["voice_id"] = final_id
        return res_json
    return Response(content=resp.content, media_type="audio/wav")


@app.post("/api/voices/import")
def api_import_voice(req: ImportVoiceReq) -> Dict[str, Any]:
    """Import a local reference audio (.wav/.mp3/.ogg/.flac) as a reusable character voice."""
    import re
    import yaml

    vid = (req.voice_id or "").strip()
    if not re.match(r"^[A-Za-z0-9_-]{2,48}$", vid):
        raise HTTPException(status_code=400, detail="音色 ID 只能包含英文字母、数字、下划线或连字符（2~48位）")
    vid = _ensure_unique_voice_id(vid)

    src = Path((req.wav_path or "").strip().strip('"')).expanduser().resolve()
    if not src.is_file():
        raise HTTPException(status_code=404, detail=f"找不到音频文件: {src}")

    vdir = VOICES_DIR / vid
    vdir.mkdir(parents=True, exist_ok=True)
    dest_wav = vdir / "ref.wav"

    if src.suffix.lower() == ".wav":
        shutil.copy2(src, dest_wav)
    else:
        ffmpeg_bin = REPO_ROOT / "bin" / "ffmpeg.exe"
        ffmpeg_exe = str(ffmpeg_bin) if ffmpeg_bin.is_file() else (shutil.which("ffmpeg") or "ffmpeg")
        res = subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(src), "-ac", "1", "-ar", "24000", str(dest_wav)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0 or not dest_wav.is_file():
            raise HTTPException(status_code=500, detail=f"音频转码失败 ({src.suffix}): {res.stderr[-300:]}")

    eng = (req.default_engine or "qwen3").strip().lower()
    if eng not in ("qwen3", "indextts2"):
        eng = "qwen3"

    meta = {
        "id": vid,
        "name": (req.name or "").strip() or vid,
        "description": (req.description or "").strip() or f"由本地音频 {src.name} 导入的音色",
        "default_engine": eng,
        "gender": (req.gender or "neutral").strip() or "neutral",
        "tags": [t.strip() for t in (req.tags or []) if str(t).strip()] or ["imported"],
        "ref_audio": "ref.wav",
        "ref_text": (req.ref_text or "").strip(),
    }
    meta_path = vdir / "meta.yaml"
    meta_path.write_text(yaml.safe_dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8")
    log_hub.emit(f"已导入本地音色 {vid} ({meta['name']}, 默认引擎={eng})", level="INFO", source="VoiceLib")
    return {"ok": True, "voice_id": vid, "voice": meta}


@app.post("/api/tts/synthesize_script")
def api_synthesize_script(req: SynthesizeScriptReq) -> Dict[str, Any]:
    t0 = time.time()
    log_hub.emit(f"开始批量语音合成：剧本「{req.script_name}」", level="INFO", source="LocalTTS")
    try:
        res = mcp_mod.synthesize_script(**req.model_dump())
    except Exception as exc:
        log_hub.emit(f"批量语音合成异常：{exc}\n{traceback.format_exc()}", level="ERROR", source="LocalTTS")
        raise
    elapsed = time.time() - t0
    if isinstance(res, dict) and res.get("ok"):
        log_hub.emit(
            f"批量语音合成完成：剧本「{req.script_name}」，本次处理 {res.get('synthesized_lines', 0)} 句，耗时 {elapsed:.2f}s",
            level="INFO",
            source="LocalTTS",
        )
    else:
        if isinstance(res, dict):
            errs = res.get("errors") or []
            first_err = errs[0] if isinstance(errs, list) and errs else None
            err = res.get("error") or res.get("detail") or res.get("message") or first_err or str(res)
        else:
            err = str(res)
        log_hub.emit(f"批量语音合成失败（{elapsed:.2f}s）：{err}", level="ERROR", source="LocalTTS")
    return res


@app.post("/api/tts/resynthesize_line")
def api_resynthesize_line(req: ResynthLineReq) -> Dict[str, Any]:
    log_hub.emit(
        f"单句重抽语音：剧本「{req.script_name}」第 {req.line_index} 行 | emotion={req.emotion} | seed={req.seed}",
        level="INFO",
        source="LocalTTS",
    )
    try:
        res = mcp_mod.resynthesize_line(**req.model_dump())
    except Exception as exc:
        log_hub.emit(f"单句重抽失败：{exc}\n{traceback.format_exc()}", level="ERROR", source="LocalTTS")
        raise
    if isinstance(res, dict) and res.get("ok"):
        log_hub.emit(
            f"单句重抽完成：第 {req.line_index} 行 | 时长={res.get('duration', '?')}s | 文件={res.get('audio_ref', '')}",
            level="INFO",
            source="LocalTTS",
        )
    else:
        err = res.get("error") if isinstance(res, dict) else str(res)
        log_hub.emit(f"单句重抽失败：{err}", level="ERROR", source="LocalTTS")
    return res


@app.post("/api/tts/audit")
def api_audit_audio(req: AuditAudioReq) -> Dict[str, Any]:
    log_hub.emit(f"开始音频质量巡检 (QA)：剧本「{req.script_name}」", level="INFO", source="AudioQA")
    res = mcp_mod.audit_script_audio(**req.model_dump())
    if isinstance(res, dict):
        issues = res.get("issues") or []
        lvl = "WARN" if issues else "INFO"
        log_hub.emit(
            f"音频质检完成：已检 {res.get('checked_lines', 0)} 句，发现异常 {len(issues)} 处",
            level=lvl,
            source="AudioQA",
        )
        for iss in issues[:20]:
            log_hub.emit(
                f"  · 第 {iss.get('line_index')} 行 [{iss.get('speaker', '')}]：{iss.get('reason', '')} ({iss.get('audio_ref', '')})",
                level="WARN",
                source="AudioQA",
            )
    return res


# ---------------------------------------------------------------------------
# Log Parser, Visual Preview & MP4 Export Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/log/read_file")
def api_read_log_file(req: ReadLogFileReq) -> Dict[str, Any]:
    p = Path(req.file_path).expanduser().resolve()
    if not p.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {p}")
    for enc in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return {"ok": True, "filename": p.name, "text": p.read_text(encoding=enc)}
        except UnicodeDecodeError:
            continue
    return {"ok": True, "filename": p.name, "text": p.read_text(encoding="utf-8", errors="replace")}


# ---------------------------------------------------------------------------
# Rust Native Engine Endpoints (RGL Compile/Analyze, Sparse Timeline, Search)
# ---------------------------------------------------------------------------


@app.get("/api/engine/info")
def api_engine_info() -> Dict[str, Any]:
    return {"ok": True, **rust_bridge.get_engine_info()}


@app.post("/api/rgl/analyze")
def api_rgl_analyze(req: AnalyzeRglReq) -> Dict[str, Any]:
    known_chars: Optional[List[str]] = None
    known_medias: Optional[List[str]] = None
    fps = int(req.fps or 30)
    if req.project_path:
        try:
            _, data = _load_rgpj(req.project_path)
            known_chars = sorted({str(k).split(".", 1)[0] for k in (data.get("chartab") or {}).keys()})
            known_medias = sorted(str(k) for k in (data.get("mediadef") or {}).keys())
            fps = int((data.get("config") or {}).get("frame_rate") or fps)
        except Exception:
            pass
    return rust_bridge.analyze_rgl(req.rgl_text, known_chars=known_chars, known_medias=known_medias, fps=fps)


@app.post("/api/rgl/storyboard_slice")
def api_rgl_storyboard_slice(req: StoryboardSliceReq) -> Dict[str, Any]:
    return rust_bridge.get_storyboard_slice(
        req.rgl_text,
        offset=req.offset,
        limit=req.limit,
        query=req.query,
        filter_mode=req.filter_mode,
        fps=req.fps,
    )


@app.post("/api/rgl/search")
def api_rgl_search(req: SearchRglReq) -> Dict[str, Any]:
    return rust_bridge.search_rgl(
        req.rgl_text,
        query=req.query,
        is_regex=req.is_regex,
        case_sensitive=req.case_sensitive,
        limit=req.limit,
    )


@app.post("/api/log/parse")
def api_parse_log(req: ParseLogReq) -> Dict[str, Any]:
    res = rust_bridge.parse_trpg_log(
        raw_text=req.raw_text,
        add_tts_marker=req.add_tts_marker,
        split_long_lines=req.split_long_lines,
        max_line_chars=req.max_line_chars,
    )
    cnt = res.get("counts") or {}
    log_hub.emit(
        f"[{res.get('engine', 'Rust')}] 日志解析完成：台词 {cnt.get('dialogue_lines', 0)} 句，骰子动画 {cnt.get('dice_animations', 0)} 个 ({res.get('elapsed_ms', 0)}ms)",
        level="INFO",
        source="LogParser",
    )
    return res


_preview_proc: Optional[subprocess.Popen] = None


@app.post("/api/preview/frame")
def api_preview_frame(req: PreviewFrameReq) -> Dict[str, Any]:
    res = render_client.request(
        {
            "op": "preview_frame",
            "project_path": req.project_path,
            "script_name": req.script_name,
            "line_index": req.line_index,
            "frame_index": req.frame_index,
        },
        timeout=45.0,
    )
    if isinstance(res, dict) and res.get("ok") and not res.get("image_path"):
        res["image_path"] = res.get("output_png") or res.get("output_path")
    return res


@app.post("/api/preview/play")
def api_preview_play(req: PlayPreviewReq) -> Dict[str, Any]:
    """Launch the original 回声工坊 PreviewDisplay pygame real-time player window."""
    global _preview_proc
    proj_file, data = _load_rgpj(req.project_path)
    logfile = data.get("logfile") or {}
    if req.script_name not in logfile:
        raise HTTPException(status_code=404, detail=f"找不到剧本: {req.script_name}")

    # Pre-check unsynthesized {*} lines so the user gets an immediate actionable message
    sstruct = logfile[req.script_name] or {}
    pending_lines = [
        int(k) + 1 if str(k).isdigit() else k
        for k, sec in sstruct.items()
        if isinstance(sec, dict) and sec.get("type") == "dialog" and "{*}" in (sec.get("sound_set") or {})
    ]
    if pending_lines:
        sample = ", ".join(str(x) for x in pending_lines[:6])
        return {
            "ok": False,
            "error": f"当前剧本存在 {len(pending_lines)} 行待合成语音 {{*}}（如第 {sample} 行），请先点击「一键合成」后再播放预览。",
        }

    # Stop any previous preview window cleanly
    if _preview_proc is not None and _preview_proc.poll() is None:
        try:
            _preview_proc.terminate()
            _preview_proc.wait(timeout=2)
        except Exception:
            try:
                _preview_proc.kill()
            except Exception:
                pass
        _preview_proc = None

    runner = Path(__file__).resolve().parent / "run_preview_player.py"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.Popen(
            [sys.executable, str(runner), "--project", str(proj_file), "--script", req.script_name],
            cwd=str(REPLAY_APP_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"无法启动播放预览窗口: {exc}")

    # Wait briefly to catch immediate script/asset load errors
    time.sleep(0.4)
    if proc.poll() is not None and proc.returncode != 0:
        err_text = (proc.stderr.read() if proc.stderr else "").strip() or (proc.stdout.read() if proc.stdout else "").strip()
        if err_text:
            for ln in err_text.splitlines():
                log_hub.emit(ln, level="ERROR", source="Preview")
        last_line = err_text.splitlines()[-1] if err_text else f"退出码 {proc.returncode}"
        return {"ok": False, "error": f"播放预览启动失败: {last_line}"}

    log_hub.emit(f"已启动原版实时播放预览窗口 (PID={proc.pid}, 剧本={req.script_name})", level="INFO", source="Preview")
    log_hub.tail_subprocess(proc, source="Preview")
    _preview_proc = proc
    return {
        "ok": True,
        "pid": proc.pid,
        "script_name": req.script_name,
        "message": "已启动原版实时播放预览窗口（空格暂停/继续，拖动进度条跳转，关闭窗口结束）",
    }


@app.post("/api/preview/stop")
def api_preview_stop() -> Dict[str, Any]:
    global _preview_proc
    if _preview_proc is not None and _preview_proc.poll() is None:
        try:
            _preview_proc.terminate()
            _preview_proc.wait(timeout=2)
        except Exception:
            try:
                _preview_proc.kill()
            except Exception:
                pass
    _preview_proc = None
    return {"ok": True}


@app.post("/api/export/mp4")
def api_export_mp4(req: ExportVideoReq) -> Dict[str, Any]:
    t0 = time.time()
    log_hub.emit(f"开始导出 1080p MP4 视频：剧本「{req.script_name}」", level="INFO", source="Export")
    try:
        res = render_client.request(
            {"op": "export_mp4", **req.model_dump()},
            timeout=900.0,
        )
    except Exception as exc:
        log_hub.emit(f"导出 MP4 异常：{exc}\n{traceback.format_exc()}", level="ERROR", source="Export")
        raise
    elapsed = time.time() - t0
    if isinstance(res, dict) and res.get("ok"):
        log_hub.emit(
            f"导出 MP4 成功（耗时 {elapsed:.2f}s）：{res.get('mp4_path') or res.get('output_path')}",
            level="INFO",
            source="Export",
        )
    else:
        err = res.get("error") if isinstance(res, dict) else str(res)
        log_hub.emit(f"导出 MP4 失败（{elapsed:.2f}s）：{err}", level="ERROR", source="Export")
    return res


@app.post("/api/export/pr_xml")
def api_export_pr_xml(req: ExportPrXmlReq) -> Dict[str, Any]:
    t0 = time.time()
    log_hub.emit(f"开始导出 Premiere Pro 工程 (.prproj.xml)：剧本「{req.script_name}」", level="INFO", source="PR-XML")
    try:
        res = mcp_mod.export_pr_xml(**req.model_dump())
    except Exception as exc:
        log_hub.emit(f"导出 PR 工程异常：{exc}\n{traceback.format_exc()}", level="ERROR", source="PR-XML")
        raise
    elapsed = time.time() - t0
    if isinstance(res, dict) and res.get("ok"):
        log_hub.emit(
            f"导出 PR 工程成功（耗时 {elapsed:.2f}s）：{res.get('xml_path')}（PNG 素材 {res.get('asset_count', 0)} 张）",
            level="INFO",
            source="PR-XML",
        )
    else:
        err = res.get("error") if isinstance(res, dict) else str(res)
        log_hub.emit(f"导出 PR 工程失败（{elapsed:.2f}s）：{err}", level="ERROR", source="PR-XML")
    return res


# ---------------------------------------------------------------------------
# Preset Template Library Endpoints (1:1 Parity with ImportIntelTemplate)
# ---------------------------------------------------------------------------


def _scan_templates() -> Dict[str, Dict[str, Any]]:
    """Scan local preset templates (`templates/`) and built-in templates (`replay_app/intel/`)."""
    result: Dict[str, Dict[str, Any]] = {}
    roots = [("preset", TEMPLATES_DIR), ("builtin", INTEL_DIR)]
    for source, root in roots:
        if not root.is_dir():
            continue
        for sub in sorted(root.iterdir()):
            if not sub.is_dir():
                continue
            rgint = sub / "main.rgint"
            if not rgint.is_file():
                continue
            try:
                tpl = json.loads(rgint.read_text(encoding="utf-8"))
                meta = tpl.get("meta") or {}
                static_media = (tpl.get("media") or {}).get("static") or {}
                tid = f"{source}__{sub.name}"
                cover_raw = str(meta.get("cover", "")).strip()
                cover_path = None
                if cover_raw:
                    cand = Path(cover_raw.replace("@", str(sub))).resolve()
                    if cand.is_file():
                        cover_path = str(cand)
                if not cover_path:
                    for cname in ("cover.jpg", "cover.png", "封面.png", "预览图.png"):
                        c = sub / cname
                        if c.is_file():
                            cover_path = str(c)
                            break
                type_counts: Dict[str, int] = {}
                for mv in static_media.values():
                    if isinstance(mv, dict):
                        mt = mv.get("type", "Other")
                        type_counts[mt] = type_counts.get(mt, 0) + 1
                result[tid] = {
                    "id": tid,
                    "folder_name": sub.name,
                    "source": source,
                    "dir": str(sub),
                    "name": meta.get("name") or sub.name,
                    "describe": meta.get("describe") or "",
                    "author": meta.get("author") or "",
                    "licence": meta.get("licence") or "",
                    "cover_path": cover_path,
                    "media_count": len(static_media),
                    "type_counts": type_counts,
                }
            except Exception:
                continue
    return result


@app.get("/api/templates")
def api_list_templates() -> Dict[str, Any]:
    templates = _scan_templates()
    items = []
    for tid, info in templates.items():
        items.append(
            {
                "id": tid,
                "name": info["name"],
                "describe": info["describe"],
                "author": info["author"],
                "licence": info["licence"],
                "source": info["source"],
                "media_count": info["media_count"],
                "type_counts": info["type_counts"],
                "has_cover": bool(info["cover_path"]),
                "cover_url": f"/api/templates/{tid}/cover" if info["cover_path"] else None,
            }
        )
    return {"ok": True, "templates": items}


@app.get("/api/templates/{template_id}/cover")
def api_template_cover(template_id: str):
    templates = _scan_templates()
    info = templates.get(template_id)
    if not info or not info.get("cover_path"):
        raise HTTPException(status_code=404, detail="Template cover not found")
    return FileResponse(info["cover_path"])


@app.post("/api/project/import_template")
def api_import_template(req: ImportTemplateReq) -> Dict[str, Any]:
    """Import a preset .rgint template into a project, copying its media/ and relinking @/ paths."""
    import copy

    proj_file, data = _load_rgpj(req.project_path)
    templates = _scan_templates()
    info = templates.get(req.template_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Template '{req.template_id}' not found")

    tpl_dir = Path(info["dir"])
    rgint_path = tpl_dir / "main.rgint"
    tpl_json = json.loads(rgint_path.read_text(encoding="utf-8"))
    tplt_name = info["name"]
    safe_tplt_dir = "".join(c if c not in '\\/:*?"<>|' else "_" for c in tplt_name).strip() or info["folder_name"]

    # 1. Copy template media/ folder into <project_dir>/<template_name>/ (exact parity with ImportIntelTemplate)
    src_media_dir = tpl_dir / "media"
    dst_media_dir = proj_file.parent / safe_tplt_dir
    if src_media_dir.is_dir():
        if dst_media_dir.exists():
            shutil.rmtree(dst_media_dir)
        shutil.copytree(src_media_dir, dst_media_dir)

    # 2. Deep-copy static media defs and relink '@/media/' -> '@/<safe_tplt_dir>/'
    relative_dst = f"@/{safe_tplt_dir}/"
    template_media = copy.deepcopy((tpl_json.get("media") or {}).get("static") or {})
    type_path_kw = getattr(MediaDef, "type_path_keyword", {})

    for _mkey, this_media in template_media.items():
        if not isinstance(this_media, dict):
            continue
        mtype = this_media.get("type", "")
        path_args = type_path_kw.get(mtype, ["filepath", "fontfile"])
        for arg in path_args:
            if arg not in this_media:
                continue
            val = this_media[arg]
            if isinstance(val, str) and val.startswith("@/media/"):
                this_media[arg] = relative_dst + val[8:]
            elif isinstance(val, list):
                this_media[arg] = [
                    (relative_dst + item[8:]) if (isinstance(item, str) and item.startswith("@/media/")) else item
                    for item in val
                ]

    # 3. Merge into project mediadef respecting import_mode ('add' or 'replace')
    mediadef = data.setdefault("mediadef", {})
    count_add = 0
    count_rep = 0
    for keyword, mdata in template_media.items():
        k_new = keyword
        if req.import_mode == "add":
            while k_new in mediadef:
                k_new += "_new"
            count_add += 1
        else:
            if k_new in mediadef:
                count_rep += 1
            else:
                count_add += 1
        mediadef[k_new] = mdata

    _save_rgpj(proj_file, data)
    return {
        "ok": True,
        "template_name": tplt_name,
        "copied_dir": str(dst_media_dir),
        "added": count_add,
        "replaced": count_rep,
        "project_mtime": _get_file_mtime_ns(proj_file),
        "message": f"已从模板「{tplt_name}」导入 {count_add} 个媒体对象" + (f"（更新 {count_rep} 个）" if count_rep else ""),
    }


# ---------------------------------------------------------------------------
# Built-in AI Director Agent Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/agent/config")
def api_get_agent_config() -> Dict[str, Any]:
    cfg = load_agent_config()
    masked = dict(cfg)
    if masked.get("api_key"):
        k = masked["api_key"]
        masked["api_key_masked"] = (k[:4] + "****" + k[-4:]) if len(k) > 8 else "****"
        masked["has_api_key"] = True
    else:
        masked["api_key_masked"] = ""
        masked["has_api_key"] = False
    masked.pop("api_key", None)
    return {"ok": True, "config": masked}


@app.post("/api/agent/config")
def api_save_agent_config(req: AgentConfigReq) -> Dict[str, Any]:
    payload = req.model_dump(exclude_none=True)
    if payload.get("api_key") == "":
        payload.pop("api_key", None)
    save_agent_config(payload)
    return api_get_agent_config()


@app.post("/api/agent/chat")
def api_agent_chat(req: AgentChatReq) -> Dict[str, Any]:
    last_user = next((m.get("content", "") for m in reversed(req.messages or []) if m.get("role") == "user"), "")
    log_hub.emit(f"收到 Agent 指令：{str(last_user)[:80]}", level="INFO", source="Agent")
    res = run_agent_chat(
        mcp_mod=mcp_mod,
        messages=req.messages,
        project_path=req.project_path,
        script_name=req.script_name,
        selected_lines=req.selected_lines,
    )
    if isinstance(res, dict):
        for tc in (res.get("tool_trace") or res.get("tool_calls") or []):
            tc_args = tc.get("args") if "args" in tc else (tc.get("arguments") or {})
            log_hub.emit(
                f"Agent 调用工具 -> {tc.get('tool')}({json.dumps(tc_args, ensure_ascii=False)[:140]})",
                level="INFO" if tc.get("ok", True) else "WARN",
                source="Agent",
            )
        if not res.get("ok"):
            log_hub.emit(f"Agent 执行失败：{res.get('error')}", level="ERROR", source="Agent")
    return res


# ---------------------------------------------------------------------------
# Static Frontend Hosting
# ---------------------------------------------------------------------------

if STUDIO_WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STUDIO_WEB_DIR)), name="static")


@app.get("/")
def serve_index():
    index_file = STUDIO_WEB_DIR / "index.html"
    if not index_file.is_file():
        return {"ok": True, "message": "TRPG-Replay Studio Backend is running."}
    return FileResponse(str(index_file))


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("TRPG_STUDIO_PORT", "9890"))
    uvicorn.run(app, host="127.0.0.1", port=port)
