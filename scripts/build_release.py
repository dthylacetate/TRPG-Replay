#!/usr/bin/env python
# coding: utf-8
"""Build the portable Windows Alpha release package for TRPG-Replay Studio.

Generates:
  release/TRPG-Replay-Studio-<version>-win64/
  release/TRPG-Replay-Studio-<version>-win64.zip

Bundled:
  - studio_server/, studio_web/, replay_app/ (deduped), tts_server/, trpg_mcp/, scripts/, skills/
  - prebuilt_rust/trpg_core/ (native Rust PyO3 extension)
  - bin/ (ffmpeg.exe, ffprobe.exe)
  - templates/ (all offline .rgint preset templates)
  - voices/ (preset voice library & _emotions_global configs)
  - clean tutorial_project/ & sample_project/
  - empty models/ folder (ZERO model weight files bundled; bootstrap wizard downloads on first launch)
  - TRPG-Replay Studio.exe (native Windows single-click launcher)
"""

from __future__ import annotations

import argparse
import os
import shutil
import zipfile
from pathlib import Path

DEFAULT_VERSION = "v0.1.4-alpha"
REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_WEIGHT_EXTS = {".pth", ".safetensors", ".bin", ".pt", ".ckpt", ".onnx"}

MODELS_README = """TRPG-Replay Studio 模型权重存放目录
==================================

Alpha 便携包默认不包含数 GB 级别的本地 TTS 模型权重。
请直接双击根目录「TRPG-Replay Studio.bat」启动软件：
首次打开时，程序会自动检测本目录并弹出「本地 TTS 模型检测与下载向导」，
支持选择 ModelScope 魔搭 / HF-Mirror / HuggingFace 断点续传下载与实时进度条。

各模型对应的标准目录名：
- Qwen3-TTS-12Hz-1.7B-Base/        (Qwen3 零样本声音克隆合成)
- Qwen3-TTS-12Hz-1.7B-VoiceDesign/ (Qwen3 AI 声线捏脸台)
- IndexTTS-2/                      (IndexTTS-2 强演技情绪解耦)
"""

RELEASE_NOTES_MD = """# TRPG-Replay Studio v0.1.4-alpha Release Notes

## Highlights (v0.1.4-alpha)
- **Built-in Skill Pack Integration (`rplgen-studio` + `rplgen-polish`)**: Embedded the official 回声工坊 skill rules into `skills/`, Agent Director system prompt, and interactive manual, plus a new `check_script_polish` MCP tool & static structural checker.
- **New Built-in Sample Project《坏消息 · 暴风雨前夜》**: CoC 7e opening scenario (~100 dialogue lines) in dual-script mode (`01_暴风雨前夜_直接预览` for zero-setup instant preview & `02_暴风雨前夜_待配音版` with `{*}` ready for local TTS + inline `#情绪`), complete with custom 1080p coastal manor backgrounds, transparent character sprites, urgent letter prop, and synthesized BGM/SE audio.
- **Voice Binding, Character Editing & Pipeline Fixes**: Fixed character `voice_id` (`v.id`) persistence, auto-saved character tab edits without manual Save clicks, prevented custom voice creation from overwriting presets, fixed Windows CP936/GBK pipe encoding for Chinese paths in `render_worker`, and kept the bundled tutorial project clean.
- **Native Windows Launcher (`TRPG-Replay Studio.exe`) & Hybrid Engine**: Zero-console single-click launcher with soft-light bootstrap wizard, on-demand dynamic TTS VRAM loading (`Qwen3-TTS` + `IndexTTS-2`), Python + Rust (`trpg_core 0.1.0`) parsing, and isolated `pygame` preview/export.
"""


def _copy_tree_filtered(src: Path, dst: Path, ignore_fn=None) -> int:
    count = 0
    if not src.exists():
        return 0
    for root, dirs, files in os.walk(src):
        rel_root = Path(root).relative_to(src)
        # Filter dirs in place
        kept_dirs = []
        for d in dirs:
            if d in ("__pycache__", ".git", ".pytest_cache", "target"):
                continue
            if ignore_fn and ignore_fn(src / rel_root / d, is_dir=True):
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs

        out_dir = dst / rel_root
        out_dir.mkdir(parents=True, exist_ok=True)
        for f in files:
            fpath = Path(root) / f
            if f.endswith((".pyc", ".pyo", ".pdb", ".log")):
                continue
            if ignore_fn and ignore_fn(fpath, is_dir=False):
                continue
            shutil.copy2(fpath, out_dir / f)
            count += 1
    return count


def build_release(version: str = DEFAULT_VERSION) -> Path:
    pkg_name = f"TRPG-Replay-Studio-{version}-win64"
    rel_root = REPO_ROOT / "release"
    stage_dir = rel_root / pkg_name
    zip_path = rel_root / f"{pkg_name}.zip"

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    if zip_path.exists():
        zip_path.unlink()
    stage_dir.mkdir(parents=True, exist_ok=True)

    print(f"[build_release] Staging {stage_dir}...")

    # 1. Core Python & Web modules
    def ignore_studio_server(p: Path, is_dir: bool) -> bool:
        return not is_dir and p.name in ("agent_config.json", "ui_prefs.json")

    def ignore_replay_app(p: Path, is_dir: bool) -> bool:
        # Exclude duplicate ffmpeg/ffprobe in replay_app root (bin/ carries canonical copies)
        return not is_dir and p.parent == (REPO_ROOT / "replay_app") and p.name.lower() in ("ffmpeg.exe", "ffprobe.exe")

    def ignore_sample(p: Path, is_dir: bool) -> bool:
        if is_dir and p.parent in (REPO_ROOT / "sample_project", REPO_ROOT / "sample_project" / "bad_news") and p.name in ("audio", "audio_shiyi", "backup", "previews", "voice"):
            return True
        if not is_dir and p.parent == (REPO_ROOT / "sample_project") and p.name == "shiyi_bookstore.rgpj":
            return True
        return False

    def ignore_tutorial(p: Path, is_dir: bool) -> bool:
        return is_dir and p.parent == (REPO_ROOT / "tutorial_project") and p.name in ("audio", "previews")

    def ignore_voices(p: Path, is_dir: bool) -> bool:
        return is_dir and p.name.startswith("_tmp_")

    _copy_tree_filtered(REPO_ROOT / "studio_server", stage_dir / "studio_server", ignore_studio_server)
    _copy_tree_filtered(REPO_ROOT / "studio_web", stage_dir / "studio_web")
    _copy_tree_filtered(REPO_ROOT / "replay_app", stage_dir / "replay_app", ignore_replay_app)
    _copy_tree_filtered(REPO_ROOT / "tts_server", stage_dir / "tts_server")
    _copy_tree_filtered(REPO_ROOT / "trpg_mcp", stage_dir / "trpg_mcp")
    _copy_tree_filtered(REPO_ROOT / "scripts", stage_dir / "scripts")
    _copy_tree_filtered(REPO_ROOT / "skills", stage_dir / "skills")
    _copy_tree_filtered(REPO_ROOT / "bin", stage_dir / "bin")
    _copy_tree_filtered(REPO_ROOT / "templates", stage_dir / "templates")
    _copy_tree_filtered(REPO_ROOT / "voices", stage_dir / "voices", ignore_voices)
    _copy_tree_filtered(REPO_ROOT / "tutorial_project", stage_dir / "tutorial_project", ignore_tutorial)
    _copy_tree_filtered(REPO_ROOT / "sample_project", stage_dir / "sample_project", ignore_sample)

    # Bundle IndexTTS-2 source package so setup_env.bat installs both Qwen3-TTS and IndexTTS-2 automatically
    idx_src = REPO_ROOT / "third_party" / "index-tts"
    if (idx_src / "indextts").is_dir():
        idx_dst = stage_dir / "third_party" / "index-tts"
        _copy_tree_filtered(idx_src / "indextts", idx_dst / "indextts")
        if (idx_src / "checkpoints" / "pinyin.vocab").is_file():
            (idx_dst / "checkpoints").mkdir(parents=True, exist_ok=True)
            shutil.copy2(idx_src / "checkpoints" / "pinyin.vocab", idx_dst / "checkpoints" / "pinyin.vocab")
        for f in ("pyproject.toml", "LICENSE", "LICENSE_ZH.txt", "README.md"):
            if (idx_src / f).is_file():
                shutil.copy2(idx_src / f, idx_dst / f)

    # 2. Prebuilt Rust native extension (trpg_core)
    trpg_core_src = REPO_ROOT / ".venv_app" / "Lib" / "site-packages" / "trpg_core"
    if not trpg_core_src.is_dir():
        raise RuntimeError(f"Precompiled Rust extension not found at {trpg_core_src}")
    _copy_tree_filtered(trpg_core_src, stage_dir / "prebuilt_rust" / "trpg_core")

    # 3. Root docs, configs, and empty models/ directory
    for fname in ("README.md", "mcp_config.example.json", ".gitignore"):
        src_f = REPO_ROOT / fname
        if src_f.is_file():
            shutil.copy2(src_f, stage_dir / fname)

    models_dir = stage_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "README.txt").write_text(MODELS_README, encoding="utf-8")

    # 4. Native EXE Launcher (with embedded cute anime icon) & release notes
    launcher_exe = (
        REPO_ROOT / "rust_launcher" / "target" / "x86_64-pc-windows-gnu" / "release" / "trpg_replay_studio.exe"
    )
    if not launcher_exe.is_file():
        raise RuntimeError(f"Native launcher exe not built at {launcher_exe}. Run cargo build --release first.")
    dest_exe = stage_dir / "TRPG-Replay Studio.exe"
    shutil.copy2(launcher_exe, dest_exe)
    ico_path = REPO_ROOT / "studio_web" / "app_icon.ico"
    if ico_path.is_file():
        import sys

        if str(REPO_ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(REPO_ROOT / "scripts"))
        from embed_exe_icon import count_exe_icons, embed_exe_icon

        embed_exe_icon(dest_exe, ico_path)
        n_ico = count_exe_icons(dest_exe)
        print(f"[build_release] Embedded app icon into {dest_exe.name} (ExtractIconExW={n_ico})")
        if n_ico < 1:
            raise RuntimeError("Icon embedding succeeded call but ExtractIconExW reported 0 icons!")
    (stage_dir / "RELEASE_NOTES.md").write_text(RELEASE_NOTES_MD, encoding="utf-8")

    # 5. Safety verification: guarantee zero TTS model weight files leaked in
    leaked_models = [p for p in models_dir.rglob("*") if p.is_file() and p.name != "README.txt"]
    leaked_weights = [
        p for p in stage_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in FORBIDDEN_WEIGHT_EXTS and p.stat().st_size > 1024 * 1024
    ]
    if leaked_models or leaked_weights:
        raise RuntimeError(f"Aborted: forbidden model weight files detected in release stage: {(leaked_models + leaked_weights)[:5]}")

    # 6. Create portable zip archive
    print(f"[build_release] Compressing -> {zip_path} ...")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fpath in sorted(stage_dir.rglob("*")):
            if fpath.is_file():
                arcname = f"{pkg_name}/{fpath.relative_to(stage_dir).as_posix()}"
                zf.write(fpath, arcname)

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"[build_release] Done! Zip size: {size_mb:.1f} MB -> {zip_path}")
    return zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build TRPG-Replay Studio Alpha release package")
    parser.add_argument("--version", default=DEFAULT_VERSION)
    args = parser.parse_args()
    build_release(args.version)


if __name__ == "__main__":
    main()
