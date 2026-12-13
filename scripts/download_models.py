#!/usr/bin/env python
# coding: utf-8
"""Standalone TTS model downloader with resume & JSON progress events.

Uses only Python stdlib + `requests`, so it works in either `.venv_app` or `.venv_tts`.
Supports ModelScope (recommended in mainland China), HF-Mirror, and HuggingFace.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests

MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "qwen3_base": {
        "name": "Qwen3-TTS 1.7B Base（语音克隆合成）",
        "dir_name": "Qwen3-TTS-12Hz-1.7B-Base",
        "ms_repo": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "hf_repo": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    },
    "qwen3_design": {
        "name": "Qwen3-TTS 1.7B VoiceDesign（AI 捏音色）",
        "dir_name": "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "ms_repo": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "hf_repo": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    },
    "indextts2": {
        "name": "IndexTTS-2（强演技与情绪解耦）",
        "dir_name": "IndexTTS-2",
        "ms_repo": "IndexTeam/IndexTTS-2",
        "hf_repo": "IndexTeam/IndexTTS-2",
    },
    "indextts2_aux": {
        "name": "IndexTTS-2 辅助模型 (w2v-bert / MaskGCT / CAMPPlus / BigVGAN)",
        "dir_name": "IndexTTS-2/hf_cache",
        "ms_repo": "",
        "hf_repo": "",
    },
}

USER_AGENT = "TRPG-Replay-Studio/0.1.0-alpha"


def emit(event: str, **data: Any) -> None:
    payload = {"event": event, **data}
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _list_modelscope(repo: str, timeout: float = 20.0) -> List[Tuple[str, int, str]]:
    """Return [(rel_path, size_bytes, download_url), ...] from ModelScope."""
    url = f"https://modelscope.cn/api/v1/models/{repo}/repo/files?Revision=master&Recursive=True"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    j = resp.json()
    files_raw = ((j.get("Data") or {}).get("Files")) or []
    out: List[Tuple[str, int, str]] = []
    for item in files_raw:
        if item.get("Type") != "blob":
            continue
        rel = item.get("Path") or item.get("Name") or ""
        if not rel or rel.startswith(".git"):
            continue
        size = int(item.get("Size") or 0)
        enc_path = quote(rel, safe="/")
        dl_url = f"https://modelscope.cn/models/{repo}/resolve/master/{enc_path}"
        out.append((rel, size, dl_url))
    return out


def _list_hf_tree(host: str, repo: str, sub_path: str = "", timeout: float = 20.0) -> List[Tuple[str, int, str]]:
    """List repo files from HuggingFace or HF-Mirror recursively."""
    suffix = f"/{quote(sub_path, safe='/')}" if sub_path else ""
    url = f"{host}/api/models/{repo}/tree/main{suffix}?recursive=true"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    items = resp.json()
    out: List[Tuple[str, int, str]] = []
    has_subdir = False
    for it in items:
        typ = it.get("type")
        rel = it.get("path") or ""
        if not rel or rel.startswith(".git"):
            continue
        if typ == "directory":
            has_subdir = True
            continue
        if typ == "file":
            lfs = it.get("lfs") or {}
            size = int(lfs.get("size") or it.get("size") or 0)
            enc_path = quote(rel, safe="/")
            dl_url = f"{host}/{repo}/resolve/main/{enc_path}"
            out.append((rel, size, dl_url))
    # Fallback if host ignored ?recursive=true
    if has_subdir and not sub_path:
        subdirs = [it.get("path") for it in items if it.get("type") == "directory" and it.get("path")]
        seen = {r for r, _, _ in out}
        for sd in subdirs:
            for item in _list_hf_tree(host, repo, sd, timeout=timeout):
                if item[0] not in seen:
                    seen.add(item[0])
                    out.append(item)
    return out


def _list_indextts2_aux(source: str) -> List[Tuple[str, int, str]]:
    """Build combined file list for IndexTTS-2 hf_cache/ auxiliary models with zero ModelScope 404."""
    out: List[Tuple[str, int, str]] = []
    hf_host = "https://huggingface.co" if source == "huggingface" else "https://hf-mirror.com"

    # 1. w2v-bert-2.0 (ModelScope mirror when source=='modelscope', else HF/HF-Mirror)
    if source == "modelscope":
        for rel, sz, url in _list_modelscope("AI-ModelScope/w2v-bert-2.0"):
            out.append((f"w2v-bert-2.0/{rel}", sz, url))
        camp_files = [it for it in _list_modelscope("iic/speech_campplus_sv_zh-cn_16k-common") if it[0] == "campplus_cn_common.bin"]
        for _rel, sz, url in camp_files:
            out.append(("campplus_cn_common.bin", sz, url))
    else:
        for rel, sz, url in _list_hf_tree(hf_host, "facebook/w2v-bert-2.0"):
            out.append((f"w2v-bert-2.0/{rel}", sz, url))
        camp_files = [it for it in _list_hf_tree(hf_host, "funasr/campplus") if it[0] == "campplus_cn_common.bin"]
        for _rel, sz, url in camp_files:
            out.append(("campplus_cn_common.bin", sz, url))

    # 2. MaskGCT semantic codec -> hf_cache/semantic_codec_model.safetensors (always HF/HF-Mirror)
    maskgct_files = [
        it for it in _list_hf_tree(hf_host, "amphion/MaskGCT", "semantic_codec")
        if it[0] == "semantic_codec/model.safetensors"
    ]
    if not maskgct_files:
        maskgct_files = [("semantic_codec/model.safetensors", 0, f"{hf_host}/amphion/MaskGCT/resolve/main/semantic_codec/model.safetensors")]
    for _rel, sz, url in maskgct_files[:1]:
        out.append(("semantic_codec_model.safetensors", sz, url))

    # 3. BigVGAN -> hf_cache/bigvgan/{config.json, bigvgan_generator.pt} (always HF/HF-Mirror)
    bv_all = _list_hf_tree(hf_host, "nvidia/bigvgan_v2_22khz_80band_256x")
    bv_map = {rel: (sz, url) for rel, sz, url in bv_all}
    for fname in ("config.json", "bigvgan_generator.pt"):
        if fname in bv_map:
            sz, url = bv_map[fname]
        else:
            sz, url = 0, f"{hf_host}/nvidia/bigvgan_v2_22khz_80band_256x/resolve/main/{fname}"
        out.append((f"bigvgan/{fname}", sz, url))

    return out


def list_remote_files(model_id: str, source: str) -> List[Tuple[str, int, str]]:
    if model_id == "indextts2_aux":
        return _list_indextts2_aux(source)
    spec = MODEL_SPECS[model_id]
    if source == "modelscope":
        return _list_modelscope(spec["ms_repo"])
    if source == "hf-mirror":
        return _list_hf_tree("https://hf-mirror.com", spec["hf_repo"])
    if source == "huggingface":
        return _list_hf_tree("https://huggingface.co", spec["hf_repo"])
    raise ValueError(f"Unknown source '{source}'. Expected: modelscope | hf-mirror | huggingface")


def download_model(model_id: str, source: str, target_dir: Path, dry_run: bool = False) -> None:
    if model_id not in MODEL_SPECS:
        raise ValueError(f"Unknown model_id '{model_id}'")

    emit("listing", model_id=model_id, source=source)
    files = list_remote_files(model_id, source)
    if not files:
        raise RuntimeError(f"No downloadable files returned for {model_id} from {source}")

    total_bytes = sum(sz for _, sz, _ in files)
    emit(
        "start",
        model_id=model_id,
        source=source,
        target_dir=str(target_dir),
        file_total=len(files),
        total_bytes=total_bytes,
        files=[{"path": p, "size": sz} for p, sz, _ in files],
    )
    if dry_run:
        emit("done", model_id=model_id, dry_run=True, file_total=len(files), total_bytes=total_bytes)
        return

    target_dir.mkdir(parents=True, exist_ok=True)
    completed_bytes = 0
    last_emit = 0.0
    t_start = time.time()

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    for idx, (rel_path, expected_size, url) in enumerate(files, 1):
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")

        if dest.is_file() and (expected_size <= 0 or dest.stat().st_size == expected_size):
            completed_bytes += dest.stat().st_size
            emit(
                "file_done",
                model_id=model_id,
                current_file=rel_path,
                file_idx=idx,
                file_total=len(files),
                downloaded_bytes=completed_bytes,
                total_bytes=total_bytes,
                percent=round((completed_bytes / total_bytes) * 100.0, 2) if total_bytes else 0.0,
                skipped=True,
            )
            continue

        existing_part = part.stat().st_size if part.is_file() else 0
        headers = {}
        mode = "wb"
        file_downloaded = 0
        if existing_part > 0 and (expected_size <= 0 or existing_part < expected_size):
            headers["Range"] = f"bytes={existing_part}-"
            mode = "ab"
            file_downloaded = existing_part

        with session.get(url, headers=headers, stream=True, timeout=(20, 120), allow_redirects=True) as resp:
            if resp.status_code == 416 and part.is_file():
                part.replace(dest)
                completed_bytes += dest.stat().st_size
                continue
            if mode == "ab" and resp.status_code != 206:
                mode = "wb"
                file_downloaded = 0
            resp.raise_for_status()

            if expected_size <= 0:
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit():
                    expected_size = int(cl) + file_downloaded

            with open(part, mode) as fp:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    fp.write(chunk)
                    file_downloaded += len(chunk)
                    now = time.time()
                    if now - last_emit >= 0.25:
                        cur_total_done = completed_bytes + file_downloaded
                        elapsed = max(0.05, now - t_start)
                        speed = int(cur_total_done / elapsed)
                        pct = round((cur_total_done / total_bytes) * 100.0, 2) if total_bytes else 0.0
                        emit(
                            "progress",
                            model_id=model_id,
                            current_file=rel_path,
                            file_idx=idx,
                            file_total=len(files),
                            downloaded_bytes=cur_total_done,
                            total_bytes=total_bytes,
                            percent=min(100.0, pct),
                            speed_bps=speed,
                        )
                        last_emit = now

        part.replace(dest)
        completed_bytes += dest.stat().st_size
        elapsed = max(0.05, time.time() - t_start)
        emit(
            "file_done",
            model_id=model_id,
            current_file=rel_path,
            file_idx=idx,
            file_total=len(files),
            downloaded_bytes=completed_bytes,
            total_bytes=total_bytes,
            percent=min(100.0, round((completed_bytes / total_bytes) * 100.0, 2)) if total_bytes else 100.0,
            speed_bps=int(completed_bytes / elapsed),
            skipped=False,
        )

    emit(
        "done",
        model_id=model_id,
        target_dir=str(target_dir),
        file_total=len(files),
        downloaded_bytes=completed_bytes,
        total_bytes=max(total_bytes, completed_bytes),
        percent=100.0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Download TRPG-Replay local TTS models")
    parser.add_argument("--model", required=True, choices=list(MODEL_SPECS.keys()))
    parser.add_argument("--source", default="modelscope", choices=["modelscope", "hf-mirror", "huggingface"])
    parser.add_argument("--target", default=None, help="Target model folder (defaults to models/<dir_name>)")
    parser.add_argument("--dry-run", action="store_true", help="Only list remote files without downloading")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    spec = MODEL_SPECS[args.model]
    target_dir = Path(args.target).resolve() if args.target else (repo_root / "models" / spec["dir_name"])

    try:
        download_model(args.model, args.source, target_dir, dry_run=args.dry_run)
    except Exception as exc:
        emit("error", model_id=args.model, source=args.source, error=str(exc))
        sys.exit(1)


if __name__ == "__main__":
    main()
