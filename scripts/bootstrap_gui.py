#!/usr/bin/env python
# coding: utf-8
"""TRPG-Replay Studio — Mandatory First-Run Bootstrap & Model Downloader Window.

Pure Python stdlib (tkinter/ttk) so it launches directly using the user's system
Python before any venv exists. Soft-light theme, live dual progress bars, and a
real-time scrollable log pane.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.environ.get("TRPG_MODELS_DIR", str(REPO_ROOT / "models")))
HF_HUB_CACHE = Path.home() / ".cache" / "huggingface" / "hub"
SETUP_MARKER = REPO_ROOT / ".setup_complete"
DOWNLOAD_SCRIPT = REPO_ROOT / "scripts" / "download_models.py"
CREATIONFLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Soft light palette
C_BG = "#F6F7FB"
C_CARD = "#FFFFFF"
C_BORDER = "#E2E8F0"
C_TEXT = "#1E293B"
C_MUTED = "#64748B"
C_ACCENT = "#3B82F6"
C_ACCENT_SOFT = "#EFF6FF"
C_TRACK = "#E5E7EB"
C_LOG_BG = "#F8FAFC"
C_OK = "#16A34A"
C_ERR = "#DC2626"

INDEXTTS2_PIP_DEPS = [
    "omegaconf",
    "einops",
    "munch",
    "jieba",
    "cn2an",
    "g2p-en",
    "wetext",
    "sentencepiece",
    "librosa",
    "safetensors",
    "accelerate",
    "modelscope",
    "descript-audiotools",
    "json5",
    "openai-whisper",
    "tiktoken",
    "fugashi",
    "unidic-lite",
    "opencv-python",
    "textstat",
]


def _fmt_bytes(num: float) -> str:
    b = max(0.0, float(num or 0.0))
    if b < 1024:
        return f"{int(b)} B"
    if b < 1024 * 1024:
        return f"{b / 1024:.1f} KB"
    if b < 1024 * 1024 * 1024:
        return f"{b / (1024 * 1024):.1f} MB"
    return f"{b / (1024 * 1024 * 1024):.2f} GB"


def _venv_python(venv_name: str, gui: bool = False) -> Path:
    exe = "pythonw.exe" if gui else "python.exe"
    return REPO_ROOT / venv_name / "Scripts" / exe


def _venv_pip(venv_name: str) -> Path:
    return REPO_ROOT / venv_name / "Scripts" / "pip.exe"


def _has_qwen_files(folder: Path) -> bool:
    return folder.is_dir() and (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))


def has_qwen3_model(dir_name: str, hf_cache_name: str) -> bool:
    if _has_qwen_files(MODELS_DIR / dir_name):
        return True
    snaps = HF_HUB_CACHE / hf_cache_name / "snapshots"
    if snaps.is_dir():
        for snap in snaps.iterdir():
            if _has_qwen_files(snap):
                return True
    return False


def has_indextts2_main() -> bool:
    d = MODELS_DIR / "IndexTTS-2"
    return (d / "config.yaml").is_file() and (d / "gpt.pth").is_file() and (d / "s2mel.pth").is_file()


def has_indextts2_aux() -> bool:
    aux = MODELS_DIR / "IndexTTS-2" / "hf_cache"
    return (
        (aux / "bigvgan" / "config.json").is_file()
        and (aux / "bigvgan" / "bigvgan_generator.pt").is_file()
        and (aux / "campplus_cn_common.bin").is_file()
        and (aux / "semantic_codec_model.safetensors").is_file()
        and (aux / "w2v-bert-2.0" / "model.safetensors").is_file()
    )


def verify_venv_app() -> bool:
    py = _venv_python(".venv_app")
    if not py.is_file():
        return False
    res = subprocess.run(
        [str(py), "-c", "import fastapi, uvicorn, webview, pygame, pandas, yaml, requests, mcp"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        creationflags=CREATIONFLAGS,
    )
    return res.returncode == 0


def verify_venv_tts() -> bool:
    py = _venv_python(".venv_tts")
    if not py.is_file():
        return False
    code = (
        "import sys; from pathlib import Path; "
        "tp = Path(r'" + str(REPO_ROOT / "third_party" / "index-tts") + "'); "
        "sys.path.insert(0, str(tp)) if (tp / 'indextts').is_dir() else None; "
        "import torch; from qwen_tts import Qwen3TTSModel; from indextts.infer_v2 import IndexTTS2"
    )
    res = subprocess.run(
        [str(py), "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        creationflags=CREATIONFLAGS,
    )
    return res.returncode == 0


def check_all_ready() -> Tuple[bool, List[Tuple[str, bool]]]:
    checks = [
        ("桌面运行环境 (.venv_app)", verify_venv_app()),
        ("双引擎 TTS 环境 (.venv_tts)", verify_venv_tts()),
        ("Qwen3-TTS 1.7B Base 权重", has_qwen3_model("Qwen3-TTS-12Hz-1.7B-Base", "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base")),
        ("Qwen3-TTS 1.7B VoiceDesign 权重", has_qwen3_model("Qwen3-TTS-12Hz-1.7B-VoiceDesign", "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign")),
        ("IndexTTS-2 主模型权重", has_indextts2_main()),
        ("IndexTTS-2 辅助模型 (BigVGAN/CAMPPlus/w2v-bert/MaskGCT)", has_indextts2_aux()),
    ]
    return all(ok for _, ok in checks), checks


class BootstrapWindow:
    def __init__(self) -> None:
        import tkinter as tk
        from tkinter import scrolledtext, ttk

        self.tk = tk
        self.ttk = ttk
        self.root = tk.Tk()
        self.root.title("TRPG-Replay Studio — 初始化环境与模型下载向导")
        self.root.configure(bg=C_BG)
        try:
            ico_path = REPO_ROOT / "studio_web" / "app_icon.ico"
            if ico_path.is_file():
                self.root.iconbitmap(str(ico_path))
        except Exception:
            pass

        w, h = 760, 580
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.minsize(680, 520)

        self._style = ttk.Style(self.root)
        try:
            self._style.theme_use("clam")
        except Exception:
            pass
        self._style.configure(
            "Soft.Horizontal.TProgressbar",
            troughcolor=C_TRACK,
            background=C_ACCENT,
            bordercolor=C_TRACK,
            lightcolor=C_ACCENT,
            darkcolor=C_ACCENT,
            thickness=10,
        )
        self._style.configure("Soft.TCombobox", fieldbackground="#FFFFFF", background="#FFFFFF")

        self._running = False
        self._cancel_requested = False
        self._active_proc: Optional[subprocess.Popen] = None
        self._source_var = tk.StringVar(value="modelscope")

        self._build_ui(scrolledtext)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(200, self.start_pipeline)

    def _build_ui(self, scrolledtext) -> None:
        tk = self.tk
        ttk = self.ttk

        outer = tk.Frame(self.root, bg=C_BG, padx=18, pady=16)
        outer.pack(fill="both", expand=True)

        # Header Card
        hdr = tk.Frame(outer, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1, padx=16, pady=12)
        hdr.pack(fill="x", pady=(0, 12))

        hdr_left = tk.Frame(hdr, bg=C_CARD)
        hdr_left.pack(side="left", fill="x", expand=True)
        tk.Label(
            hdr_left,
            text="TRPG-Replay Studio 初始化向导",
            bg=C_CARD,
            fg=C_TEXT,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            hdr_left,
            text="首次启动将自动一次性装齐双引擎环境与全部离线模型权重，完成后自动进入主界面。",
            bg=C_CARD,
            fg=C_MUTED,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        hdr_right = tk.Frame(hdr, bg=C_CARD)
        hdr_right.pack(side="right", padx=(12, 0))
        tk.Label(hdr_right, text="下载镜像源:", bg=C_CARD, fg=C_MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="e")
        self.cmb_source = ttk.Combobox(
            hdr_right,
            state="readonly",
            width=26,
            values=[
                "modelscope (国内高速推荐)",
                "hf-mirror (国内镜像)",
                "huggingface (官方源)",
            ],
            style="Soft.TCombobox",
        )
        self.cmb_source.current(0)
        self.cmb_source.bind("<<ComboboxSelected>>", self._on_source_change)
        self.cmb_source.pack(pady=(3, 0))

        # Progress Card
        prog_card = tk.Frame(outer, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1, padx=16, pady=12)
        prog_card.pack(fill="x", pady=(0, 12))

        top_row = tk.Frame(prog_card, bg=C_CARD)
        top_row.pack(fill="x")
        self.lbl_step = tk.Label(
            top_row,
            text="正在检测本地环境与模型完整度...",
            bg=C_CARD,
            fg=C_TEXT,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        )
        self.lbl_step.pack(side="left", fill="x", expand=True)
        self.lbl_overall_pct = tk.Label(
            top_row,
            text="0%",
            bg=C_ACCENT_SOFT,
            fg=C_ACCENT,
            font=("Consolas", 10, "bold"),
            padx=8,
            pady=2,
        )
        self.lbl_overall_pct.pack(side="right")

        self.pb_overall = ttk.Progressbar(
            prog_card, style="Soft.Horizontal.TProgressbar", mode="determinate", maximum=100, value=0
        )
        self.pb_overall.pack(fill="x", pady=(8, 10))

        sub_row = tk.Frame(prog_card, bg=C_CARD)
        sub_row.pack(fill="x")
        self.lbl_sub = tk.Label(
            sub_row, text="等待开始...", bg=C_CARD, fg=C_MUTED, font=("Consolas", 9), anchor="w"
        )
        self.lbl_sub.pack(side="left", fill="x", expand=True)
        self.lbl_metrics = tk.Label(
            sub_row, text="", bg=C_CARD, fg=C_MUTED, font=("Consolas", 9), anchor="e"
        )
        self.lbl_metrics.pack(side="right")

        self.pb_step = ttk.Progressbar(
            prog_card, style="Soft.Horizontal.TProgressbar", mode="determinate", maximum=100, value=0
        )
        self.pb_step.pack(fill="x", pady=(6, 0))

        # Scrollable Log Card
        log_card = tk.Frame(outer, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1, padx=14, pady=10)
        log_card.pack(fill="both", expand=True, pady=(0, 12))

        log_hdr = tk.Frame(log_card, bg=C_CARD)
        log_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            log_hdr, text="实时安装与下载日志", bg=C_CARD, fg=C_TEXT, font=("Microsoft YaHei UI", 9, "bold")
        ).pack(side="left")

        self.log_box = scrolledtext.ScrolledText(
            log_card,
            bg=C_LOG_BG,
            fg=C_TEXT,
            font=("Consolas", 9),
            relief="flat",
            borderwidth=0,
            wrap="word",
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("step", foreground="#1D4ED8", font=("Consolas", 9, "bold"))
        self.log_box.tag_config("ok", foreground=C_OK)
        self.log_box.tag_config("err", foreground=C_ERR)
        self.log_box.tag_config("muted", foreground=C_MUTED)

        # Footer Buttons
        ftr = tk.Frame(outer, bg=C_BG)
        ftr.pack(fill="x")
        self.lbl_footer = tk.Label(
            ftr,
            text="请保持网络畅通（断点续传已启用，关闭窗口将安全终止当前子任务）",
            bg=C_BG,
            fg=C_MUTED,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.lbl_footer.pack(side="left", fill="x", expand=True)

        self.btn_copy = tk.Button(
            ftr,
            text="复制日志",
            command=self._copy_log,
            bg=C_CARD,
            fg=C_TEXT,
            activebackground="#E2E8F0",
            relief="solid",
            bd=1,
            padx=12,
            pady=4,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        )
        self.btn_copy.pack(side="right", padx=(8, 0))

        self.btn_retry = tk.Button(
            ftr,
            text="重试",
            command=self.start_pipeline,
            state="disabled",
            bg=C_ACCENT,
            fg="#FFFFFF",
            activebackground="#2563EB",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=5,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        )
        self.btn_retry.pack(side="right")

    def _on_source_change(self, _evt=None) -> None:
        val = self.cmb_source.get()
        if val.startswith("hf-mirror"):
            self._source_var.set("hf-mirror")
        elif val.startswith("huggingface"):
            self._source_var.set("huggingface")
        else:
            self._source_var.set("modelscope")

    def _ui(self, fn: Callable[[], None]) -> None:
        try:
            self.root.after(0, fn)
        except Exception:
            pass

    def log(self, msg: str, tag: str = "") -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line, tag)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self._ui(_append)

    def _set_progress(
        self,
        step_title: Optional[str] = None,
        overall_pct: Optional[float] = None,
        step_pct: Optional[float] = None,
        sub_text: Optional[str] = None,
        metrics: Optional[str] = None,
    ) -> None:
        def _upd():
            if step_title is not None:
                self.lbl_step.configure(text=step_title)
            if overall_pct is not None:
                val = max(0.0, min(100.0, overall_pct))
                self.pb_overall.configure(value=val)
                self.lbl_overall_pct.configure(text=f"{val:.0f}%")
            if step_pct is not None:
                self.pb_step.configure(value=max(0.0, min(100.0, step_pct)))
            if sub_text is not None:
                self.lbl_sub.configure(text=sub_text)
            if metrics is not None:
                self.lbl_metrics.configure(text=metrics)

        self._ui(_upd)

    def _copy_log(self) -> None:
        txt = self.log_box.get("1.0", "end")
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self.log("已复制日志到剪贴板。", "muted")

    def _on_close(self) -> None:
        self._cancel_requested = True
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self.root.destroy()

    def _run_cmd(self, cmd: List[str], on_line: Optional[Callable[[str], None]] = None) -> int:
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATIONFLAGS,
        )
        self._active_proc = proc
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, ""):
            if self._cancel_requested:
                proc.terminate()
                break
            txt = raw.rstrip()
            if txt:
                if on_line:
                    on_line(txt)
                else:
                    self.log(txt, "muted")
        rc = proc.wait()
        self._active_proc = None
        return rc

    def _ensure_venv_app(self) -> None:
        if verify_venv_app():
            self.log("[跳过] .venv_app 桌面环境已就绪。", "ok")
            return
        py_exe = _venv_python(".venv_app")
        if not py_exe.is_file():
            self.log("正在创建桌面虚拟环境 .venv_app ...")
            rc = self._run_cmd([sys.executable, "-m", "venv", ".venv_app"])
            if rc != 0:
                raise RuntimeError("创建 .venv_app 失败")

        pip_exe = _venv_pip(".venv_app")
        self._run_cmd([str(py_exe), "-m", "pip", "install", "--upgrade", "pip"])
        rc = self._run_cmd([str(pip_exe), "install", "-r", str(REPO_ROOT / "replay_app" / "requirements.txt")])
        if rc != 0:
            raise RuntimeError("安装 replay_app/requirements.txt 失败")
        rc = self._run_cmd(
            [str(pip_exe), "install", "fastapi", "uvicorn", "pydantic", "pywebview", "requests", "pyyaml", "mcp"]
        )
        if rc != 0:
            raise RuntimeError("安装桌面端依赖包失败")
        if not verify_venv_app():
            raise RuntimeError(".venv_app 环境校验未通过")
        self.log(".venv_app 桌面环境安装与校验通过。", "ok")

    def _ensure_venv_tts(self) -> None:
        if verify_venv_tts():
            self.log("[跳过] .venv_tts 双引擎 TTS 环境 (Qwen3 + IndexTTS2) 已就绪。", "ok")
            return
        py_exe = _venv_python(".venv_tts")
        if not py_exe.is_file():
            self.log("正在创建语音合成虚拟环境 .venv_tts ...")
            rc = self._run_cmd([sys.executable, "-m", "venv", ".venv_tts"])
            if rc != 0:
                raise RuntimeError("创建 .venv_tts 失败")

        pip_exe = _venv_pip(".venv_tts")
        self._run_cmd([str(py_exe), "-m", "pip", "install", "--upgrade", "pip"])

        steps = [
            (["install", "torch", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cu124"], "PyTorch CUDA 12.4"),
            (["install", "-r", str(REPO_ROOT / "tts_server" / "requirements.txt"), "qwen-tts"], "Qwen3-TTS 依赖"),
            (["install", *INDEXTTS2_PIP_DEPS], "IndexTTS-2 全部推理依赖"),
        ]
        for args, desc in steps:
            if self._cancel_requested:
                return
            self.log(f"正在安装 {desc} ...")
            self._set_progress(sub_text=f"pip install ({desc})...")
            rc = self._run_cmd([str(pip_exe), *args])
            if rc != 0:
                raise RuntimeError(f"安装 {desc} 失败 (code={rc})")

        tp = REPO_ROOT / "third_party" / "index-tts"
        if (tp / "pyproject.toml").is_file():
            rc = self._run_cmd(
                [str(pip_exe), "install", "--no-deps", "--ignore-requires-python", "-e", str(tp)]
            )
            if rc != 0:
                raise RuntimeError("注册 third_party/index-tts 失败")

        if not verify_venv_tts():
            raise RuntimeError(".venv_tts 推理模块导入校验未通过")
        self.log(".venv_tts 双引擎推理环境全部安装并校验通过。", "ok")

    def _download_one_model(self, model_id: str, step_idx: int, total_steps: int, check_fn: Callable[[], bool]) -> None:
        if check_fn():
            self.log(f"[跳过] {model_id} 本地权重已完整存在。", "ok")
            return
        src = self._source_var.get()
        py_exe = _venv_python(".venv_app")
        if not py_exe.is_file():
            py_exe = Path(sys.executable)
        self.log(f"正在从 {src} 下载 {model_id} ...")

        base_overall = ((step_idx - 1) / total_steps) * 100.0
        span = 100.0 / total_steps
        last_err = ""

        def _parse_json_line(txt: str) -> None:
            nonlocal last_err
            try:
                evt = json.loads(txt)
            except Exception:
                self.log(txt, "muted")
                return
            kind = evt.get("event")
            if kind == "start":
                tot = _fmt_bytes(evt.get("total_bytes", 0))
                self.log(f"文件清单获取完成：共 {evt.get('file_total', 0)} 个文件，总大小 {tot}")
            elif kind in ("progress", "file_done"):
                pct = float(evt.get("percent") or 0.0)
                cur_f = evt.get("current_file") or ""
                idx = evt.get("file_idx") or 0
                tot_n = evt.get("file_total") or 0
                done_b = _fmt_bytes(evt.get("downloaded_bytes", 0))
                tot_b = _fmt_bytes(evt.get("total_bytes", 0))
                spd = _fmt_bytes(evt.get("speed_bps", 0)) + "/s" if evt.get("speed_bps") else "--"
                self._set_progress(
                    overall_pct=base_overall + (pct / 100.0) * span,
                    step_pct=pct,
                    sub_text=f"{cur_f} ({idx}/{tot_n})",
                    metrics=f"{done_b} / {tot_b} · {spd}",
                )
                if kind == "file_done" and not evt.get("skipped"):
                    self.log(f"已完成文件: {cur_f}", "muted")
            elif kind == "error":
                last_err = evt.get("error") or "未知下载错误"
                self.log(f"下载错误: {last_err}", "err")

        rc = self._run_cmd(
            [str(py_exe), str(DOWNLOAD_SCRIPT), "--model", model_id, "--source", src],
            on_line=_parse_json_line,
        )
        if rc != 0:
            raise RuntimeError(last_err or f"{model_id} 下载失败 (exit={rc})")
        if not check_fn():
            raise RuntimeError(f"{model_id} 下载后校验文件仍不完整，请点击「重试」继续断点续传")
        self.log(f"{model_id} 全部文件校验通过。", "ok")

    def start_pipeline(self) -> None:
        if self._running:
            return
        self._running = True
        self._cancel_requested = False
        self.btn_retry.configure(state="disabled")
        threading.Thread(target=self._pipeline_worker, daemon=True).start()

    def _pipeline_worker(self) -> None:
        steps = [
            ("配置桌面运行环境 (.venv_app)", self._ensure_venv_app),
            ("配置双引擎 TTS 环境 (.venv_tts)", self._ensure_venv_tts),
            ("下载 Qwen3-TTS 1.7B Base", lambda: self._download_one_model("qwen3_base", 3, 6, lambda: has_qwen3_model("Qwen3-TTS-12Hz-1.7B-Base", "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base"))),
            ("下载 Qwen3-TTS 1.7B VoiceDesign", lambda: self._download_one_model("qwen3_design", 4, 6, lambda: has_qwen3_model("Qwen3-TTS-12Hz-1.7B-VoiceDesign", "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign"))),
            ("下载 IndexTTS-2 主模型", lambda: self._download_one_model("indextts2", 5, 6, has_indextts2_main)),
            ("下载 IndexTTS-2 辅助模型 (BigVGAN/CAMPPlus/w2v-bert/MaskGCT)", lambda: self._download_one_model("indextts2_aux", 6, 6, has_indextts2_aux)),
        ]
        total = len(steps)
        try:
            for idx, (title, fn) in enumerate(steps, 1):
                if self._cancel_requested:
                    return
                self.log(f"=== [{idx}/{total}] {title} ===", "step")
                self._set_progress(
                    step_title=f"[{idx}/{total}] {title}",
                    overall_pct=((idx - 1) / total) * 100.0,
                    step_pct=0.0,
                    sub_text="正在执行...",
                    metrics="",
                )
                fn()
                self._set_progress(overall_pct=(idx / total) * 100.0, step_pct=100.0)

            SETUP_MARKER.write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"), encoding="utf-8")
            self._set_progress(
                step_title="全部环境与离线模型已准备就绪！正在打开主程序...",
                overall_pct=100.0,
                step_pct=100.0,
                sub_text="启动 TRPG-Replay Studio...",
                metrics="",
            )
            self.log("初始化全部完成！正在启动 TRPG-Replay Studio 主程序...", "ok")

            pyw = _venv_python(".venv_app", gui=True)
            if not pyw.is_file():
                pyw = _venv_python(".venv_app", gui=False)
            env = os.environ.copy()
            env["PATH"] = f"{REPO_ROOT / 'bin'}{os.pathsep}{REPO_ROOT / 'replay_app'}{os.pathsep}{env.get('PATH', '')}"
            subprocess.Popen(
                [str(pyw), str(REPO_ROOT / "studio_server" / "desktop.py")],
                cwd=str(REPO_ROOT),
                env=env,
                creationflags=CREATIONFLAGS,
            )
            self._ui(lambda: self.root.after(700, self.root.destroy))
        except Exception as exc:
            self.log(f"[失败] {exc}", "err")
            self._set_progress(step_title="初始化中断（可切换镜像源后点击右下角「重试」，支持断点续传）", sub_text=str(exc))
            self._ui(lambda: self.btn_retry.configure(state="normal"))
        finally:
            self._running = False

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="TRPG-Replay Studio mandatory first-run setup GUI")
    parser.add_argument("--check-only", action="store_true", help="Exit 0 if all env and models are complete, 1 otherwise")
    args = parser.parse_args()

    if args.check_only:
        ok, checks = check_all_ready()
        for name, passed in checks:
            print(f"[{'OK' if passed else 'MISSING'}] {name}")
        sys.exit(0 if ok else 1)

    try:
        app = BootstrapWindow()
        app.run()
    except Exception:
        import traceback

        tb = traceback.format_exc()
        err_log = REPO_ROOT / "cache" / "bootstrap_error.log"
        try:
            err_log.parent.mkdir(parents=True, exist_ok=True)
            err_log.write_text(tb, encoding="utf-8")
        except Exception:
            pass
        try:
            import tkinter as tk
            from tkinter import messagebox

            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("TRPG-Replay Studio 初始化窗口启动失败", f"{tb}\n\n已记录到：{err_log}")
            r.destroy()
        except Exception:
            sys.stderr.write(tb + "\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
