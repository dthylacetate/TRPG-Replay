#!/usr/bin/env python
# coding: utf-8
"""Complete Portable Project Bundle Exporter for TRPG-Replay Studio.

Packages a `.rgpj` project together with all referenced assets (backgrounds,
sprites, bubbles, fonts, BGM, sound effects, synthesized TTS audio, and cover
image) into a self-contained folder or `.zip` archive so recipients can open
and render/preview it immediately without broken `@/` or absolute file paths.
"""

from __future__ import annotations

import copy
import glob as glob_mod
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"

# Keep consistent with replay_app/core/ScriptParser.py MediaDef.type_path_keyword
TYPE_PATH_KEYWORDS: Dict[str, List[str]] = {
    "Pos": [],
    "FreePos": [],
    "PosGrid": [],
    "BezierCurve": [],
    "Text": ["fontfile"],
    "StrokeText": ["fontfile"],
    "RichText": ["fontfile", "sub_icon"],
    "HPLabel": ["fontfile", "fg_path", "bg_path"],
    "Bubble": ["filepath"],
    "Balloon": ["filepath"],
    "DynamicBubble": ["filepath"],
    "ChatWindow": ["filepath"],
    "Background": ["filepath"],
    "Animation": ["filepath"],
    "Sprite": ["filepath", "eyepath", "mouthpath"],
    "Audio": ["filepath"],
    "BGM": ["filepath"],
}

SUBDIR_BY_MEDIA_TYPE: Dict[str, str] = {
    "Text": "fonts",
    "StrokeText": "fonts",
    "RichText": "fonts",
    "HPLabel": "ui",
    "Bubble": "ui",
    "Balloon": "ui",
    "DynamicBubble": "ui",
    "ChatWindow": "ui",
    "Background": "bg",
    "Animation": "sprites",
    "Sprite": "sprites",
    "Audio": "audio",
    "BGM": "audio",
}

SENTINEL_WORDS = {
    "",
    "none",
    "na",
    "stop",
    "black",
    "white",
    "red",
    "green",
    "blue",
    "yellow",
    "cyan",
    "magenta",
    "gray",
    "grey",
    "transparent",
}

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


def _safe_filename(name: str, fallback: str = "project") -> str:
    cleaned = "".join(c if c not in '\\/:*?"<>|' else "_" for c in (name or "").strip()).strip(". ")
    return cleaned or fallback


def _is_color_or_sentinel(raw: str) -> bool:
    s = (raw or "").strip().strip("'\"").lower()
    if s in SENTINEL_WORDS:
        return True
    if _HEX_COLOR_RE.match(s):
        return True
    return False


def _unwrap_quotes(raw: str) -> Tuple[str, str]:
    s = (raw or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1], s[0]
    return s, ""


def _resolve_source_path(raw: str, proj_dir: Path, replay_app_dir: Path) -> Optional[Path]:
    s = (raw or "").strip().strip("'\"")
    if not s:
        return None
    if s.startswith("@/"):
        return (proj_dir / s[2:].lstrip("/\\")).resolve()
    if s.startswith("@\\"):
        return (proj_dir / s[2:].lstrip("/\\")).resolve()
    if s.startswith("./") or s.startswith(".\\"):
        rel = s[2:].lstrip("/\\")
        cand_proj = (proj_dir / rel).resolve()
        cand_app = (replay_app_dir / rel).resolve()
        if cand_app.exists() or glob_mod.glob(str(cand_app)):
            return cand_app
        return cand_proj
    p = Path(s).expanduser()
    if not p.is_absolute():
        cand_proj = (proj_dir / p).resolve()
        if cand_proj.exists() or glob_mod.glob(str(cand_proj)):
            return cand_proj
        return (replay_app_dir / p).resolve()
    return p.resolve()


class _BundleCollector:
    def __init__(
        self,
        proj_dir: Path,
        bundle_dir: Path,
        replay_app_dir: Path,
        include_builtin_assets: bool = False,
    ) -> None:
        self.proj_dir = proj_dir.resolve()
        self.bundle_dir = bundle_dir.resolve()
        self.replay_app_dir = replay_app_dir.resolve()
        self.include_builtin_assets = bool(include_builtin_assets)
        self.copied_map: Dict[Path, str] = {}  # resolved src -> new '@/' ref
        self.missing_files: List[Dict[str, str]] = []
        self.missing_seen: set[tuple[str, str]] = set()
        self.total_bytes: int = 0
        self.copied_count: int = 0

    def _copy_single(self, src: Path, preferred_rel: Optional[Path] = None, category_subdir: str = "misc") -> str:
        resolved = src.resolve()
        if resolved in self.copied_map:
            return self.copied_map[resolved]

        # Determine relative path inside bundle_dir
        rel_in_bundle: Optional[Path] = None
        if preferred_rel is not None:
            rel_in_bundle = preferred_rel
        else:
            try:
                rel_in_bundle = resolved.relative_to(self.proj_dir)
            except ValueError:
                rel_in_bundle = None

        if rel_in_bundle is None:
            try:
                rel_app = resolved.relative_to(self.replay_app_dir)
                rel_in_bundle = Path("media") / "builtin_assets" / rel_app
            except ValueError:
                rel_in_bundle = Path("media") / "external" / category_subdir / resolved.name

        dst = (self.bundle_dir / rel_in_bundle).resolve()
        # Avoid silent overwrite if two distinct external sources share the same basename
        if dst.exists():
            try:
                same_already = dst in self.copied_map.values()
            except Exception:
                same_already = False
            if same_already or (dst.stat().st_size != resolved.stat().st_size):
                stem = dst.stem
                suf = dst.suffix
                idx = 2
                while dst.exists():
                    dst = dst.with_name(f"{stem}_{idx}{suf}")
                    idx += 1
                rel_in_bundle = dst.relative_to(self.bundle_dir)

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(resolved, dst)
        self.copied_count += 1
        try:
            self.total_bytes += dst.stat().st_size
        except OSError:
            pass

        rel_posix = "@/" + rel_in_bundle.as_posix().lstrip("/")
        self.copied_map[resolved] = rel_posix
        return rel_posix

    def collect_ref(self, raw_ref: Any, category_subdir: str, context: str, allow_sentinel: bool = True) -> Any:
        if not isinstance(raw_ref, str):
            return raw_ref
        inner, quote_ch = _unwrap_quotes(raw_ref)
        if not inner:
            return raw_ref
        if allow_sentinel and _is_color_or_sentinel(inner):
            return raw_ref

        # Preserve software built-in ./assets/ and ./toy/ unless include_builtin_assets=True
        is_builtin_ref = inner.startswith("./assets/") or inner.startswith("./toy/") or inner.startswith(".\\assets\\") or inner.startswith(".\\toy\\")
        if is_builtin_ref and not self.include_builtin_assets:
            return raw_ref

        resolved_target = _resolve_source_path(inner, self.proj_dir, self.replay_app_dir)
        if resolved_target is None:
            return raw_ref

        target_str = str(resolved_target)
        has_wildcard = ("*" in target_str) or ("[" in target_str and "]" in target_str)

        if has_wildcard:
            matches = sorted(Path(p).resolve() for p in glob_mod.glob(target_str) if Path(p).is_file())
            if not matches:
                k = (inner, context)
                if k not in self.missing_seen:
                    self.missing_seen.add(k)
                    self.missing_files.append({"source": raw_ref, "context": context})
                return raw_ref

            # Place all matched wildcard frames under the same target directory inside bundle
            parent_dir = resolved_target.parent
            try:
                rel_parent = parent_dir.relative_to(self.proj_dir)
            except ValueError:
                rel_parent = Path("media") / "external" / category_subdir / _safe_filename(parent_dir.name, "frames")

            for mpath in matches:
                self._copy_single(mpath, preferred_rel=rel_parent / mpath.name, category_subdir=category_subdir)

            pattern_ref = "@/" + (rel_parent / Path(inner).name).as_posix().lstrip("/")
            return f"{quote_ch}{pattern_ref}{quote_ch}" if quote_ch else pattern_ref

        if not resolved_target.is_file():
            k = (inner, context)
            if k not in self.missing_seen:
                self.missing_seen.add(k)
                self.missing_files.append({"source": raw_ref, "context": context})
            return raw_ref

        new_ref = self._copy_single(resolved_target, preferred_rel=None, category_subdir=category_subdir)
        return f"{quote_ch}{new_ref}{quote_ch}" if quote_ch else new_ref


def _walk_mediadef_entry(
    entry: Dict[str, Any],
    mkey: str,
    collector: _BundleCollector,
) -> None:
    if not isinstance(entry, dict):
        return
    mtype = str(entry.get("type") or "")
    if mtype in ("comment", "blank", ""):
        return

    subdir = SUBDIR_BY_MEDIA_TYPE.get(mtype, "misc")
    path_keys = TYPE_PATH_KEYWORDS.get(mtype, ["filepath", "fontfile"])
    for pkey in path_keys:
        if pkey not in entry or entry[pkey] is None:
            continue
        val = entry[pkey]
        ctx = f"mediadef.{mkey}.{pkey}"
        allow_sentinel = pkey in ("filepath", "fg_path", "bg_path", "sub_icon")
        if isinstance(val, str):
            entry[pkey] = collector.collect_ref(val, subdir if pkey != "fontfile" else "fonts", ctx, allow_sentinel=allow_sentinel)
        elif isinstance(val, list):
            entry[pkey] = [
                collector.collect_ref(item, subdir if pkey != "fontfile" else "fonts", f"{ctx}[{idx}]", allow_sentinel=allow_sentinel)
                if isinstance(item, str) else item
                for idx, item in enumerate(val)
            ]

    # Handle inline nested media definitions (e.g. Main_Text / Header_Text / sub_Bubble / sub_Anime as dicts)
    for nested_key in ("Main_Text", "Header_Text", "sub_Bubble", "sub_Anime"):
        nv = entry.get(nested_key)
        if isinstance(nv, dict):
            _walk_mediadef_entry(nv, f"{mkey}.{nested_key}", collector)
        elif isinstance(nv, list):
            for idx, item in enumerate(nv):
                if isinstance(item, dict):
                    _walk_mediadef_entry(item, f"{mkey}.{nested_key}[{idx}]", collector)


def export_project_bundle(
    project_path: str,
    target_path: str,
    export_format: str = "zip",
    include_builtin_assets: bool = False,
    include_text_scripts: bool = False,
) -> Dict[str, Any]:
    """Export a complete self-contained `.rgpj` bundle with all referenced media & audio."""
    proj_file = Path(project_path).expanduser().resolve()
    if not proj_file.is_file():
        raise FileNotFoundError(f"找不到工程文件: {proj_file}")

    proj_dir = proj_file.parent.resolve()
    data = json.loads(proj_file.read_text(encoding="utf-8"))
    out_data = copy.deepcopy(data)

    cfg = out_data.get("config") or {}
    proj_name = _safe_filename(str(cfg.get("Name") or proj_file.stem), proj_file.stem)
    rgpj_filename = _safe_filename(proj_file.stem, proj_name) + ".rgpj"

    fmt = (export_format or "zip").strip().lower()
    if fmt not in ("zip", "folder"):
        raise ValueError(f"不支持的导出格式: {export_format}")

    raw_target = Path(target_path).expanduser().resolve()

    if fmt == "zip":
        if raw_target.suffix.lower() != ".zip":
            target_zip = raw_target / f"{proj_name}_完整工程.zip"
        else:
            target_zip = raw_target
        try:
            target_zip.relative_to(proj_dir)
            in_proj = True
        except ValueError:
            in_proj = False
        if in_proj:
            raise ValueError("不能将完整工程压缩包直接导出到当前工程目录内部，请选择工程外部的目标位置。")
        target_zip.parent.mkdir(parents=True, exist_ok=True)
        bundle_root_name = target_zip.stem
        staging_parent = REPO_ROOT / "cache" / f"bundle_stage_{int(time.time() * 1000)}_{os.getpid()}"
        bundle_dir = staging_parent / bundle_root_name
    else:
        bundle_dir = raw_target / f"{proj_name}_完整工程" if raw_target.name != f"{proj_name}_完整工程" else raw_target
        try:
            bundle_dir.relative_to(proj_dir)
            in_proj = True
        except ValueError:
            in_proj = False
        if in_proj or bundle_dir == proj_dir:
            raise ValueError("不能将完整工程直接导出到源工程目录或其子目录中，请选择工程外部的文件夹。")
        if bundle_dir.exists() and any(bundle_dir.iterdir()):
            idx = 2
            base = bundle_dir
            while bundle_dir.exists() and any(bundle_dir.iterdir()):
                bundle_dir = base.with_name(f"{base.name}_{idx}")
                idx += 1
        bundle_dir.mkdir(parents=True, exist_ok=True)
        staging_parent = None
        target_zip = None

    try:
        bundle_dir.mkdir(parents=True, exist_ok=True)
        collector = _BundleCollector(
            proj_dir=proj_dir,
            bundle_dir=bundle_dir,
            replay_app_dir=REPLAY_APP_DIR,
            include_builtin_assets=include_builtin_assets,
        )

        # 1) Cover image in config
        if isinstance(cfg, dict) and cfg.get("Cover"):
            cfg["Cover"] = collector.collect_ref(cfg["Cover"], "ui", "config.Cover", allow_sentinel=True)
            out_data["config"] = cfg

        # 2) All MediaDef entries
        mediadef = out_data.get("mediadef") or {}
        known_media_names = set(mediadef.keys())
        for mkey, mval in mediadef.items():
            if isinstance(mval, dict):
                _walk_mediadef_entry(mval, str(mkey), collector)

        # 3) Direct file paths referenced inside RplGenLog scripts (synthesized audio & inline BGM paths)
        logfile = out_data.get("logfile") or {}
        for sname, sstruct in logfile.items():
            if not isinstance(sstruct, dict):
                continue
            for lkey, sec in sstruct.items():
                if not isinstance(sec, dict):
                    continue
                sset = sec.get("sound_set")
                if isinstance(sset, dict):
                    for sk, sv in sset.items():
                        if not isinstance(sv, dict):
                            continue
                        snd = sv.get("sound")
                        if not isinstance(snd, str):
                            continue
                        unwrapped, _ = _unwrap_quotes(snd)
                        if not unwrapped or unwrapped.upper() == "NA" or unwrapped in known_media_names:
                            continue
                        sv["sound"] = collector.collect_ref(
                            snd,
                            "audio",
                            f"logfile.{sname}[{lkey}].sound_set[{sk}]",
                            allow_sentinel=True,
                        )
                if sec.get("type") == "music":
                    mval = sec.get("value")
                    if isinstance(mval, str):
                        unwrapped, _ = _unwrap_quotes(mval)
                        if unwrapped and unwrapped.lower() != "stop" and unwrapped not in known_media_names:
                            sec["value"] = collector.collect_ref(
                                mval,
                                "audio",
                                f"logfile.{sname}[{lkey}].music",
                                allow_sentinel=True,
                            )

        # 4) Write portable .rgpj
        exported_rgpj = bundle_dir / rgpj_filename
        exported_rgpj.write_text(json.dumps(out_data, ensure_ascii=False, indent=4), encoding="utf-8")

        # 5) Optional plain-text scripts export alongside .rgpj
        text_files: List[str] = []
        if include_text_scripts:
            from trpg_mcp import server as mcp_mod
            from core.ScriptParser import CharTable, MediaDef, RplGenLog

            scripts_dir = bundle_dir / "scripts_text"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            with mcp_mod._project_context(str(exported_rgpj)):
                mdf = MediaDef(dict_input=out_data.get("mediadef", {}))
                (scripts_dir / "MediaObject.txt").write_text(mdf.export(), encoding="utf-8")
                text_files.append("scripts_text/MediaObject.txt")

                ctb = CharTable(dict_input=out_data.get("chartab", {}))
                ctb.export().to_csv(scripts_dir / "CharactorTable.tsv", sep="\t", index=False, encoding="utf-8")
                text_files.append("scripts_text/CharactorTable.tsv")

                for sname, sstruct in logfile.items():
                    rgl = RplGenLog(dict_input=sstruct)
                    safe_s = _safe_filename(str(sname), "script")
                    (scripts_dir / f"{safe_s}.rgl").write_text(rgl.export(), encoding="utf-8")
                    text_files.append(f"scripts_text/{safe_s}.rgl")

        # 6) Manifest
        manifest = {
            "project_name": cfg.get("Name") or proj_file.stem,
            "rgpj_file": rgpj_filename,
            "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "format": fmt,
            "include_builtin_assets": include_builtin_assets,
            "include_text_scripts": include_text_scripts,
            "copied_count": collector.copied_count,
            "total_asset_bytes": collector.total_bytes,
            "missing_count": len(collector.missing_files),
            "missing_files": collector.missing_files,
            "text_scripts": text_files,
        }
        (bundle_dir / "EXPORT_MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        if fmt == "zip" and target_zip is not None:
            with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for item in sorted(bundle_dir.rglob("*")):
                    if item.is_file():
                        arcname = f"{bundle_dir.name}/{item.relative_to(bundle_dir).as_posix()}"
                        zf.write(item, arcname)
            zip_bytes = target_zip.stat().st_size if target_zip.is_file() else 0
            return {
                "ok": True,
                "format": "zip",
                "output_path": str(target_zip),
                "rgpj_name": rgpj_filename,
                "copied_count": collector.copied_count,
                "total_bytes": zip_bytes,
                "asset_bytes": collector.total_bytes,
                "missing_count": len(collector.missing_files),
                "missing_files": collector.missing_files,
            }

        return {
            "ok": True,
            "format": "folder",
            "output_path": str(bundle_dir),
            "rgpj_path": str(exported_rgpj),
            "rgpj_name": rgpj_filename,
            "copied_count": collector.copied_count,
            "total_bytes": collector.total_bytes,
            "asset_bytes": collector.total_bytes,
            "missing_count": len(collector.missing_files),
            "missing_files": collector.missing_files,
        }
    finally:
        if staging_parent is not None and staging_parent.exists():
            shutil.rmtree(staging_parent, ignore_errors=True)
