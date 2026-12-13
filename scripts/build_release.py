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
  - empty models/ folder (ZERO model weight files bundled; IDE downloads on first launch)
  - TRPG-Replay Studio.bat (single-click unified launcher) & setup_env.bat
"""

from __future__ import annotations

import argparse
import os
import shutil
import zipfile
from pathlib import Path

DEFAULT_VERSION = "v0.1.2-alpha"
REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_WEIGHT_EXTS = {".pth", ".safetensors", ".bin", ".pt", ".ckpt", ".onnx"}

TRPG_STUDIO_BAT = r"""@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%~dp0bin;%~dp0replay_app;%PATH%"

if not exist "%~dp0.venv_app\Scripts\python.exe" goto :run_setup
if not exist "%~dp0.venv_tts\Scripts\python.exe" goto :run_setup
goto :launch_ide

:run_setup
echo [首次运行] 正在自动初始化桌面端与本地双引擎 TTS 环境 (Qwen3-TTS + IndexTTS-2)...
call "%~dp0setup_env.bat" --auto
if errorlevel 1 (
    echo [错误] 环境初始化未完成，请检查上述输出日志后重试。
    pause
    exit /b 1
)

:launch_ide
if not exist "%~dp0.venv_app\Scripts\python.exe" (
    echo [错误] 未检测到 .venv_app\Scripts\python.exe，无法启动桌面端。
    pause
    exit /b 1
)
if exist "%~dp0.venv_app\Scripts\pythonw.exe" (
    start "" "%~dp0.venv_app\Scripts\pythonw.exe" "%~dp0studio_server\desktop.py"
) else (
    "%~dp0.venv_app\Scripts\python.exe" "%~dp0studio_server\desktop.py"
)
"""

SETUP_ENV_BAT = r"""@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "AUTO_CALL=0"
if /I "%~1"=="--auto" set "AUTO_CALL=1"

echo ========================================================================
echo   TRPG-Replay Studio Alpha 一键全量环境安装脚本
echo   自动配置桌面端 (.venv_app) + 双引擎本地 TTS (.venv_tts: Qwen3 + IndexTTS2)
echo   要求：本机已安装 Python 3.10 - 3.13（推荐 Python 3.13 匹配预编译 Rust 内核）
echo ========================================================================
echo.

set "BASE_PY="
py -3.13 --version >nul 2>&1 && set "BASE_PY=py -3.13"
if "%BASE_PY%"=="" (
    py -3 --version >nul 2>&1 && set "BASE_PY=py -3"
)
if "%BASE_PY%"=="" (
    python --version >nul 2>&1 && set "BASE_PY=python"
)
if "%BASE_PY%"=="" (
    echo [错误] 未检测到 Python，请先安装 Python 3.13 并勾选 Add python.exe to PATH。
    if "%AUTO_CALL%"=="0" pause
    exit /b 1
)

echo [1/4] 检测到 Python 启动器: %BASE_PY%
%BASE_PY% --version

if not exist ".venv_app\Scripts\python.exe" (
    echo.
    echo [2/4] 正在创建桌面端虚拟环境 .venv_app 并安装依赖...
    %BASE_PY% -m venv .venv_app
) else (
    echo.
    echo [2/4] 已存在 .venv_app，正在同步桌面端依赖...
)

".venv_app\Scripts\python.exe" -m pip install --upgrade pip
".venv_app\Scripts\pip.exe" install -r replay_app\requirements.txt
".venv_app\Scripts\pip.exe" install fastapi uvicorn pydantic pywebview requests pyyaml mcp
if errorlevel 1 (
    echo [错误] .venv_app 依赖安装失败！
    if "%AUTO_CALL%"=="0" pause
    exit /b 1
)

echo.
echo [3/4] 正在配置双引擎本地 TTS 虚拟环境 .venv_tts (Qwen3-TTS + IndexTTS-2)...
if not exist ".venv_tts\Scripts\python.exe" (
    %BASE_PY% -m venv .venv_tts
)
".venv_tts\Scripts\python.exe" -m pip install --upgrade pip
".venv_tts\Scripts\pip.exe" install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
".venv_tts\Scripts\pip.exe" install -r tts_server\requirements.txt qwen-tts
".venv_tts\Scripts\pip.exe" install omegaconf einops munch jieba cn2an g2p-en wetext sentencepiece librosa safetensors accelerate modelscope descript-audiotools json5 openai-whisper tiktoken fugashi unidic-lite opencv-python textstat
if exist "third_party\index-tts\pyproject.toml" (
    ".venv_tts\Scripts\pip.exe" install --no-deps --ignore-requires-python -e third_party\index-tts
)
if errorlevel 1 (
    echo [错误] .venv_tts 依赖安装失败，请检查网络连接或 CUDA 环境！
    if "%AUTO_CALL%"=="0" pause
    exit /b 1
)

echo.
echo [4/4] 正在校验 Qwen3-TTS 与 IndexTTS-2 推理模块导入...
".venv_tts\Scripts\python.exe" -c "from qwen_tts import Qwen3TTSModel; from indextts.infer_v2 import IndexTTS2; print('[校验通过] Qwen3-TTS 与 IndexTTS-2 全部推理依赖已就绪！')"
if errorlevel 1 (
    echo [错误] TTS 推理模块校验未通过！
    if "%AUTO_CALL%"=="0" pause
    exit /b 1
)

echo.
echo ========================================================================
echo   全部运行环境就绪！即将启动 TRPG-Replay Studio，
echo   首次进入界面将自动提示下载本地 TTS 模型权重（支持 ModelScope 进度条）。
echo ========================================================================
if "%AUTO_CALL%"=="1" exit /b 0
timeout /t 2 /nobreak >nul
call "%~dp0TRPG-Replay Studio.bat"
exit /b 0
"""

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

RELEASE_NOTES_MD = """# TRPG-Replay Studio v0.1.2-alpha Release Notes

## Highlights
- **Python + Rust Hybrid Engine (`trpg_core 0.1.0`)**: Built-in precompiled Rust native extension (`prebuilt_rust/`) delivers ~13ms RGL parsing and 60fps virtual-scroll editing on million-character scripts.
- **Unified Single-Click Desktop IDE**: Launch `TRPG-Replay Studio.bat` directly — no need to start a separate TTS terminal window. Managed TTS starts automatically and preloads an installed local engine into VRAM.
- **First-Run TTS Model Wizard**: Automatically detects `models/` at startup and offers one-click download from ModelScope / HF-Mirror / HuggingFace with live progress bar and resume support.
- **Full Voice Design Studio ("捏音色")**: Restored all 8 TRPG presets, 5-dimension voice trait builder, default engine selector (`qwen3` / `indextts2`), Sampling controls (`Seed`, `Temperature`, `Top-P`, `Repetition Penalty`), and local `.wav/.mp3/.ogg` audio import.
- **Crash-Hardened Architecture**: Isolated all `pygame` frame/object/MP4 rendering into a dedicated headless subprocess (`render_worker.py`), replaced all synchronous WebView2 `prompt()`/`confirm()` popups with async HTML modals, and guarded native WinForms file dialogs against re-entry.
- **Tri-Theme IDE & Full 回声工坊 Parity**: Light, VS Code Default High Contrast, and VS Code Dark Modern themes; all 15 offline `.rgint` templates + `ffmpeg.exe` + preset `voices/` + sample & tutorial `.rgpj` projects included.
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
        if is_dir and p.name in ("audio", "audio_shiyi", "backup", "previews", "voice"):
            return True
        if not is_dir and p.name == "shiyi_bookstore.rgpj":
            return True
        return False

    def ignore_tutorial(p: Path, is_dir: bool) -> bool:
        return is_dir and p.name in ("audio", "previews")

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

    # 4. Launchers & release notes
    (stage_dir / "TRPG-Replay Studio.bat").write_text(TRPG_STUDIO_BAT, encoding="utf-8")
    (stage_dir / "setup_env.bat").write_text(SETUP_ENV_BAT, encoding="utf-8")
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
