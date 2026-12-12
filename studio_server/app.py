#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay Studio Web IDE Backend (FastAPI).

Unified local backend that drives the modern three-pane Web IDE (`studio_web/`)
while reusing `replay_app/core`, `trpg_mcp/server.py`, and `tts_server`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_WEB_DIR = REPO_ROOT / "studio_web"
VOICES_DIR = REPO_ROOT / "voices"
SAMPLE_DIR = REPO_ROOT / "sample_project"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from trpg_mcp import server as mcp_mod  # noqa: E402
from studio_server.agent_runner import (  # noqa: E402
    load_agent_config,
    run_agent_chat,
    save_agent_config,
)

app = FastAPI(title="TRPG-Replay Studio IDE Backend", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request Models
# ---------------------------------------------------------------------------


class SaveScriptReq(BaseModel):
    project_path: str
    script_name: str
    rgl_text: str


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


class ParseLogReq(BaseModel):
    raw_text: str
    add_tts_marker: bool = True
    split_long_lines: bool = True
    max_line_chars: int = 65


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
# Helper: resolve safe media paths
# ---------------------------------------------------------------------------


def _resolve_media_path(project_path: str, ref: str) -> Path:
    proj_file = Path(project_path).expanduser().resolve()
    ref_clean = ref.strip().strip("'\"")
    if ref_clean.startswith("@/"):
        cand = (proj_file.parent / ref_clean[2:].lstrip("/\\")).resolve()
    elif ref_clean.startswith("./assets/"):
        cand = (REPO_ROOT / "replay_app" / ref_clean[2:]).resolve()
    else:
        cand = Path(ref_clean).expanduser().resolve()
        if not cand.is_file() and ref_clean.startswith("/"):
            cand = (proj_file.parent / ref_clean.lstrip("/\\")).resolve()
    return cand


def _script_struct_to_rows(script_struct: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Convert RplGenLog struct dict into a frontend-friendly ordered row list."""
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
# Project & Media Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/projects")
def api_list_projects() -> Dict[str, Any]:
    found: List[Dict[str, Any]] = []
    search_roots = [SAMPLE_DIR, REPO_ROOT]
    seen = set()
    for root in search_roots:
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
            found.append({"name": title, "filename": p.name, "path": rp})
    # Put rainy_bookstore_demo first if present
    found.sort(key=lambda x: (0 if "rainy_bookstore" in x["filename"] else 1, x["filename"]))
    return {"ok": True, "projects": found}


@app.get("/api/project")
def api_get_project(path: str = Query(...)) -> Dict[str, Any]:
    proj_file = Path(path).expanduser().resolve()
    if not proj_file.is_file():
        raise HTTPException(status_code=404, detail=f"Project not found: {proj_file}")
    data = json.loads(proj_file.read_text(encoding="utf-8"))
    logfile = data.get("logfile", {})

    scripts: Dict[str, Any] = {}
    with mcp_mod._project_context(str(proj_file)):
        for sname, sstruct in logfile.items():
            rgl = mcp_mod.RplGenLog(dict_input=sstruct)
            scripts[sname] = {
                "rgl_text": rgl.export(),
                "rows": _script_struct_to_rows(sstruct),
            }

    return {
        "ok": True,
        "project_path": str(proj_file),
        "config": data.get("config", {}),
        "chartab": data.get("chartab", {}),
        "mediadef": data.get("mediadef", {}),
        "scripts": scripts,
    }


@app.post("/api/project/script")
def api_save_script(req: SaveScriptReq) -> Dict[str, Any]:
    res = mcp_mod.write_script(
        project_path=req.project_path,
        script_name=req.script_name,
        rgl_text=req.rgl_text,
    )
    if res.get("ok"):
        proj_data = json.loads(Path(req.project_path).read_text(encoding="utf-8"))
        sstruct = proj_data.get("logfile", {}).get(req.script_name, {})
        res["rows"] = _script_struct_to_rows(sstruct)
    return res


@app.post("/api/project/character")
def api_upsert_character(req: UpsertCharReq) -> Dict[str, Any]:
    return mcp_mod.upsert_character(**req.model_dump())


@app.get("/api/media")
def api_get_media(project_path: str = Query(...), ref: str = Query(...)):
    target = _resolve_media_path(project_path, ref)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Media file not found: {ref}")
    return FileResponse(str(target))


@app.get("/api/file")
def api_get_local_file(path: str = Query(...)):
    target = Path(path).expanduser().resolve()
    # Restrict to files inside the repository root for safety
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
    return mcp_mod.tts_server_status()


@app.post("/api/tts/unload")
def api_tts_unload() -> Dict[str, Any]:
    return mcp_mod.unload_tts_models()


@app.get("/api/voices")
def api_list_voices() -> Dict[str, Any]:
    return mcp_mod.list_voices()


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
    try:
        resp = requests.post(url, json=req.model_dump(), timeout=240)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Local TTS server offline: {exc}")
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
    if req.save_to_library:
        return resp.json()
    return Response(content=resp.content, media_type="audio/wav")


@app.post("/api/tts/synthesize_script")
def api_synthesize_script(req: SynthesizeScriptReq) -> Dict[str, Any]:
    return mcp_mod.synthesize_script(**req.model_dump())


@app.post("/api/tts/resynthesize_line")
def api_resynthesize_line(req: ResynthLineReq) -> Dict[str, Any]:
    return mcp_mod.resynthesize_line(**req.model_dump())


@app.post("/api/tts/audit")
def api_audit_audio(req: AuditAudioReq) -> Dict[str, Any]:
    return mcp_mod.audit_script_audio(**req.model_dump())


# ---------------------------------------------------------------------------
# Log Parser, Visual Preview & MP4 Export Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/log/parse")
def api_parse_log(req: ParseLogReq) -> Dict[str, Any]:
    return mcp_mod.parse_raw_log(**req.model_dump())


@app.post("/api/preview/frame")
def api_preview_frame(req: PreviewFrameReq) -> Dict[str, Any]:
    return mcp_mod.render_preview_frame(**req.model_dump())


@app.post("/api/export/mp4")
def api_export_mp4(req: ExportVideoReq) -> Dict[str, Any]:
    return mcp_mod.export_video(**req.model_dump())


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
    # Do not wipe saved api_key if user left field blank
    if payload.get("api_key") == "":
        payload.pop("api_key", None)
    save_agent_config(payload)
    return api_get_agent_config()


@app.post("/api/agent/chat")
def api_agent_chat(req: AgentChatReq) -> Dict[str, Any]:
    return run_agent_chat(
        mcp_mod=mcp_mod,
        messages=req.messages,
        project_path=req.project_path,
        script_name=req.script_name,
        selected_lines=req.selected_lines,
    )


# ---------------------------------------------------------------------------
# Static Frontend Hosting
# ---------------------------------------------------------------------------

if STUDIO_WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STUDIO_WEB_DIR)), name="static")


@app.get("/")
def serve_index():
    index_file = STUDIO_WEB_DIR / "index.html"
    if not index_file.is_file():
        return {"ok": True, "message": "TRPG-Replay Studio Backend is running. studio_web/index.html not found yet."}
    return FileResponse(str(index_file))


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("TRPG_STUDIO_PORT", "9890"))
    uvicorn.run(app, host="127.0.0.1", port=port)
