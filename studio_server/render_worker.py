#!/usr/bin/env python
# coding: utf-8
"""Headless Pygame Render Worker Subprocess for TRPG-Replay Studio.

Runs completely isolated from pywebview/WinForms/Edge WebView2 using SDL's dummy
video & audio drivers so pygame/SDL2 never touches Win32 UI threads or event loops.

Communicates over stdin/stdout via newline-delimited JSON objects. All stray prints
from replay_app / pygame are redirected to stderr so stdout carries pure JSON.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Dict

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

# Redirect stdout -> stderr before importing pygame / replay_app so stdout stays pure JSON.
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
_REAL_STDOUT = sys.stdout
sys.stdout = sys.stderr

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
BIN_DIR = REPO_ROOT / "bin"
os.environ["PATH"] = f"{BIN_DIR}{os.pathsep}{REPLAY_APP_DIR}{os.pathsep}{os.environ.get('PATH', '')}"

for _p in (str(REPO_ROOT), str(REPLAY_APP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from trpg_mcp import server as mcp_mod  # noqa: E402
import pygame  # noqa: E402
import pygame.freetype  # noqa: E402

os.chdir(REPLAY_APP_DIR)
from core.OutputType import OutputMediaType  # noqa: E402
from core.ProjConfig import Config as RplConfig  # noqa: E402
from core.ScriptParser import RplGenLog  # noqa: E402


def _ensure_pygame_dummy(width: int = 1920, height: int = 1080):
    if not pygame.get_init():
        pygame.init()
    if not pygame.font.get_init():
        pygame.font.init()
    if not pygame.freetype.get_init():
        pygame.freetype.init()
    surf = pygame.display.get_surface()
    if surf is None or surf.get_size() != (int(width), int(height)):
        surf = pygame.display.set_mode((int(width), int(height)))
    return surf


def _handle_preview_object(req: Dict[str, Any]) -> Dict[str, Any]:
    project_path = req["project_path"]
    kind = req["kind"]
    key = req["key"]
    cache_dir = Path(req.get("cache_dir") or (REPO_ROOT / "cache" / "studio_previews"))
    cache_dir.mkdir(parents=True, exist_ok=True)

    with mcp_mod._project_context(project_path) as proj_file:
        data = mcp_mod._load_rgpj(proj_file)
        cfg_dict = data.get("config") or {}
        W, H = int(cfg_dict.get("Width", 1920)), int(cfg_dict.get("Height", 1080))
        _ensure_pygame_dummy(W, H)

        mdf, _ctb = mcp_mod._build_runtime_objects(data)
        RplConfig(dict_input=cfg_dict).execute()
        media_objs = mdf.execute()

        surface = pygame.Surface((W, H), pygame.SRCALPHA)
        surface.fill((28, 28, 30, 255))
        step = 40
        for y in range(0, H, step):
            for x in range(0, W, step):
                if ((x // step) + (y // step)) % 2 == 0:
                    pygame.draw.rect(surface, (36, 36, 39, 255), (x, y, step, step))

        info_text = ""
        if kind == "media":
            sec = (data.get("mediadef") or {}).get(key)
            if not sec:
                return {"ok": False, "status_code": 404, "detail": f"Media '{key}' not found"}
            mtype = sec.get("type", "")
            media_obj = media_objs.get(key)
            if media_obj is None:
                info_text = f"对象 {key} ({mtype}) 无法实例化或为音频对象"
            elif mtype in ("Pos", "FreePos"):
                px, py = media_obj.get()
                pygame.draw.line(surface, (0, 120, 212), (px - 24, py), (px + 24, py), 3)
                pygame.draw.line(surface, (0, 120, 212), (px, py - 24), (px, py + 24), 3)
                pygame.draw.circle(surface, (220, 180, 40), (int(px), int(py)), 10, 3)
                info_text = f"坐标 ({px}, {py})"
            elif mtype in ("PosGrid",):
                for pt in getattr(media_obj, "_grid", []):
                    pygame.draw.circle(surface, (220, 180, 40), (int(pt[0]), int(pt[1])), 8, 2)
                info_text = f"位置网格 {key}"
            elif mtype in ("Text", "StrokeText", "RichText"):
                try:
                    rendered = media_obj.draw("测试文本：风声穿过雨夜的拾遗书店。1234567890")
                    if isinstance(rendered, list):
                        yy = 120
                        for line_surf in rendered:
                            surface.blit(line_surf, (120, yy))
                            yy += line_surf.get_height() + 12
                    elif isinstance(rendered, pygame.Surface):
                        surface.blit(rendered, (120, 120))
                except Exception as exc:
                    info_text = f"字体渲染提示: {exc}"
            elif mtype in ("Bubble", "Balloon", "DynamicBubble", "ChatWindow"):
                try:
                    if hasattr(media_obj, "display"):
                        media_obj.display(surface=surface, text="这是一段用于预览气泡排版与换行的测试对话文本。", header="角色名")
                except Exception as exc:
                    info_text = f"气泡渲染提示: {exc}"
            elif mtype in ("Background", "Animation", "GroupedAnimation"):
                try:
                    if hasattr(media_obj, "display"):
                        media_obj.display(surface=surface)
                    if hasattr(media_obj, "pos") and hasattr(media_obj, "size"):
                        px, py = media_obj.pos.get()
                        sw, sh = media_obj.size
                        pygame.draw.rect(surface, (0, 180, 120), (int(px), int(py), int(sw), int(sh)), 2)
                except Exception as exc:
                    info_text = f"图像渲染提示: {exc}"
            else:
                info_text = f"{key} ({mtype})"

        elif kind == "character":
            sec = (data.get("chartab") or {}).get(key)
            if not sec:
                return {"ok": False, "status_code": 404, "detail": f"Character '{key}' not found"}
            am_name = sec.get("Animation", "NA")
            bb_name = sec.get("Bubble", "NA")
            if am_name and am_name != "NA" and am_name in media_objs:
                try:
                    media_objs[am_name].display(surface=surface)
                except Exception:
                    pass
            if bb_name and bb_name != "NA" and bb_name in media_objs:
                try:
                    media_objs[bb_name].display(
                        surface=surface,
                        text=f"你好，我是 {sec.get('Name', '')}（{sec.get('Subtype', 'default')}）。这是立绘与气泡的组合预览。",
                        header=sec.get("Name", ""),
                    )
                except Exception:
                    pass
            info_text = f"立绘: {am_name} | 气泡: {bb_name}"

        safe_key = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)
        out_path = cache_dir / f"obj_{kind}_{safe_key}.png"
        pygame.image.save(surface, str(out_path))

    return {
        "ok": True,
        "image_path": str(out_path),
        "info": info_text,
    }


def _handle_preview_frame(req: Dict[str, Any]) -> Dict[str, Any]:
    project_path = req["project_path"]
    script_name = req["script_name"]
    line_index = req.get("line_index")
    frame_index = req.get("frame_index")
    output_png = req.get("output_png")

    with mcp_mod._project_context(project_path) as proj_file:
        data = mcp_mod._load_rgpj(proj_file)
        logfile = data.get("logfile", {})
        if script_name not in logfile:
            return {
                "ok": False,
                "error": f"Script '{script_name}' not found. Available: {list(logfile.keys())}",
            }

        pending = mcp_mod._find_pending_tts_lines(logfile[script_name])
        if pending:
            return {
                "ok": False,
                "error": (
                    f"Script has {len(pending)} unsynthesized '{{*}}' dialogue lines (e.g. {pending[:5]}). "
                    "Run synthesize_script first before rendering preview frames."
                ),
            }

        cfg = RplConfig(dict_input=data.get("config", {}))
        screen = _ensure_pygame_dummy(cfg.Width, cfg.Height)
        mediadef, chartab = mcp_mod._build_runtime_objects(data)
        mediadef.execute()
        rgl = RplGenLog(dict_input=logfile[script_name])
        rgl.execute(media_define=mediadef, char_table=chartab, config=cfg)

        tl = rgl.main_timeline
        if tl is None or len(tl) == 0:
            return {"ok": False, "error": "Compiled timeline is empty."}

        total_frames = int(rgl.break_point.max())
        if frame_index is not None:
            valid = tl.index[tl.index <= int(frame_index)]
            target_idx = int(valid[-1]) if len(valid) > 0 else int(tl.index[0])
        elif line_index is not None:
            matches = tl[tl["section"] == int(line_index)]
            if len(matches) > 0:
                target_idx = int(matches.index[-1])
            else:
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

        screen.fill((0, 0, 0, 255))
        renderer = OutputMediaType(rplgenlog=rgl, config=cfg)
        renderer.convert_media_init()
        renderer.render(screen, this_frame)
        pygame.image.save(screen, str(out_path))

        sec_val = this_frame.get("section", "")
        return {
            "ok": True,
            "output_png": str(out_path),
            "image_path": str(out_path),
            "width": int(cfg.Width),
            "height": int(cfg.Height),
            "frame_index": int(target_idx),
            "section": int(sec_val) if str(sec_val).isdigit() else str(sec_val),
            "total_frames": total_frames,
            "fps": int(cfg.frame_rate),
        }


def _handle_export_mp4(req: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_pygame_dummy(1920, 1080)
    res = mcp_mod.export_video(
        project_path=req["project_path"],
        script_name=req["script_name"],
        output_dir=req.get("output_dir"),
        output_name=req.get("output_name"),
    )
    # Re-ensure dummy display in case ExportVideo called pygame.quit()
    _ensure_pygame_dummy(1920, 1080)
    return res


def _dispatch(req: Dict[str, Any]) -> Dict[str, Any]:
    op = req.get("op")
    if op == "ping":
        _ensure_pygame_dummy(64, 64)
        return {"ok": True}
    if op == "preview_object":
        return _handle_preview_object(req)
    if op == "preview_frame":
        return _handle_preview_frame(req)
    if op == "export_mp4":
        return _handle_export_mp4(req)
    return {"ok": False, "error": f"Unknown render op: {op}"}


def main() -> None:
    _ensure_pygame_dummy(1920, 1080)
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = _dispatch(req)
        except Exception as exc:
            resp = {
                "ok": False,
                "error": str(exc),
                "traceback": traceback.format_exc(),
            }
        _REAL_STDOUT.write(json.dumps(resp, ensure_ascii=True) + "\n")
        _REAL_STDOUT.flush()


if __name__ == "__main__":
    main()
