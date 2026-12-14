# TRPG-Replay Studio

<p align="center">
  <strong>Python + Rust 混合引擎驱动的 纯本地离线 TRPG 跑团 Replay 视频制作 IDE</strong>
</p>

基于 [回声工坊 (TRPG-Replay-Generator)](https://github.com/dthylacetate/TRPG-Replay-Generator) 深度重构与进化：彻底移除云端付费 TTS，集成 **Rust 原生解析/时间轴内核 + 本地双引擎语音合成 (Qwen3-TTS & IndexTTS2) + 声线捏脸台 + 17 个 MCP 工具 + Agent 协作 + 完整回声工坊 `.rgpj` 工程兼容**。

---

## 核心特性

- **⚡ Python + Rust 混合引擎 (`trpg_core 0.1.0`)**：
  - 使用 Rust (`PyO3` + `rayon`) 重写 RGL 剧本词法语法分析、稀疏时间轴构建、音频时长并发探测、检索与海豹骰/QQ 跑团日志解析。
  - 百万字超大剧本实测（1,050,207 字符 / 28,719 行）：RGL 解析 **~13 ms**、157 万帧稀疏时间轴编译 **~35 ms**、全文检索 **~9 ms**。
  - 前端配备 **60fps 虚拟滚动 RGL 编辑器**（兼容中文输入法）、实时诊断红线提示、`Ctrl+F` 检索、**`Tab` / 方向键上下文智能补全**、一键 `{*}` 批量标记与右侧快捷工具条。
- **🎙️ 100% 本地离线双引擎语音合成（单槽显存智能调度）**：
  - **Qwen3-TTS 1.7B (Base + VoiceDesign)**：自然高保真零样本音色克隆 + AI 文字捏新音色。
  - **IndexTTS-2 (FP16)**：强演技与情绪向量/参考音频解耦（惊恐、哭腔、愤怒、低语表现极佳）。
  - 专为 **RTX 3080 10GB** 等消费级显卡优化：**同一时间仅单引擎驻留显存**，按引擎分组批量合成以零化无效显存切换，并内置 **MD5 内容哈希缓存**，改写单句其余台词秒级跳过。
- **🎨 完整三主题与隔离无崩桌面端**：
  - 原生桌面容器（`pywebview` + Edge WebView2），支持 **亮色工坊**、**VS Code 高对比度（纯黑）**、**VS Code Dark Modern** 三套完整配色。
  - `pygame` 渲染与视频导出完全隔离在无头独立子进程（`render_worker.py`）中执行，避免与桌面 UI 线程抢占或崩溃。
  - 非阻塞异步模态对话框替代原生弹窗。
- **🚀 单入口开箱体验**：
  - 双击 `3_启动TRPG-Replay_IDE.bat`（或 Release 版 `TRPG-Replay Studio.bat`）即可单入口启动：**自动托管本地 TTS 服务**；首次打开自动检测本地模型权重，缺失时弹出向导提供 **ModelScope / HF-Mirror / HuggingFace 断点续传 + 实时进度条下载**；已有模型时自动静默拉起并预载默认 TTS 引擎。
- **🎬 完整回声工坊工程兼容 & 便携打包/视频/PR 导出**：
  - 完整兼容 `.rgpj` 工程格式，支持全部 17 种 `MediaDef` 媒体子类、`CharTable` 差分角色与语音配置、本地 `templates/` 预设模板库一键导入、原版 `PreviewDisplay` 实时播放预览（`F5`）、**完整便携工程打包导出（`.zip`/文件夹，含全部引用的立绘/背景/音频并自动重链接）**、**1080p MP4 一键导出**与 **Premiere Pro (.prproj.xml)** 工程导出。
- **🤖 内置 Agent + 17 个 MCP 工具 + 完整 RGL 操作手册**：
  - 支持接入任意 OpenAI 兼容 LLM 接口在右侧栏辅助标注 `#情绪`、重抽台词、质检音频、执行导出，也可直接将 `trpg_mcp/server.py` 挂载到外部 IDE/Agent（见 `mcp_config.example.json`）。

---

## 目录结构

```text
TRPG-Replay/
├── studio_server/        # FastAPI 桌面后端、隔离渲染子进程、TTS 与模型托管
│   ├── app.py            # 核心 HTTP API
│   ├── desktop.py        # pywebview 原生桌面窗口与系统文件对话框
│   ├── render_worker.py  # 独立 SDL dummy 隔离渲染子进程
│   ├── rust_bridge.py    # trpg_core 原生 Rust 内核桥接与兜底
│   ├── tts_manager.py    # 单入口本地 TTS 进程与模型自动预载托管
│   └── model_manager.py  # 本地模型检测与后台队列下载管理
├── studio_web/           # 零 CDN 离线三主题工作台界面 + 虚拟滚动 RGL 编辑器
├── rust_core/            # PyO3 + Rayon 原生 Rust 内核源码 (trpg_core)
├── replay_app/           # 回声工坊渲染核心、导出器、原版 GUI 与内嵌资源
├── tts_server/           # 本地双引擎 FastAPI TTS 服务 (Qwen3-TTS / IndexTTS2)
├── trpg_mcp/             # 17 个标准 MCP 工具与跑团记录解析器
├── voices/               # 预设本地角色音色库与全局情绪配置 (_emotions_global)
├── templates/            # 本地离线预设 .rgint 演出模板库
├── sample_project/       # 示例工程（坏消息 · 暴风雨前夜 / 阿卡姆雨夜 / 拾遗书店等）
├── tutorial_project/     # 全功能操作手册示范工程（雾港钟楼·午夜电车）
├── models/               # 本地 TTS 模型权重目录（不入 git，首发向导可自动下载）
└── scripts/              # 模型下载器、Release 打包脚本、默认音色生成脚本
```

---

## 快速开始

### 方式一：使用 Alpha Release 便携包（推荐）

1. 在 Releases 页面下载 `TRPG-Replay-Studio-v0.1.5-alpha-win64.zip` 并解压到全英文/无特殊权限路径。
2. 直接双击 **`TRPG-Replay Studio.exe`**（需要本机已安装 Windows Python 3.10–3.13 且勾选 `tcl/tk`）：
   - 首次启动会自动弹出**独立柔和白浅色初始化与下载窗口**，强制且一次性自动配置完成 `.venv_app`（含预编译 Rust 内核）、双引擎 `.venv_tts`（`Qwen3-TTS` + `IndexTTS-2`），以及全套 4 组本地离线权重（`Qwen3 Base`、`Qwen3 VoiceDesign`、`IndexTTS-2 主模型`、`IndexTTS-2 辅助模型`）并展示实时进度条与完整日志；
   - 初始化与下载全部完成后，自动启动主程序桌面端（之后每次双击 `TRPG-Replay Studio.exe` 秒开直接进入主界面，本地 TTS 采用按需动态单槽加载，启动不占显存）。

### 方式二：从源码构建（开发者）

1. **创建桌面端虚拟环境 `.venv_app`**：
   ```powershell
   python -m venv .venv_app
   .\.venv_app\Scripts\pip install -r replay_app\requirements.txt
   .\.venv_app\Scripts\pip install fastapi uvicorn pydantic pywebview requests pyyaml mcp
   ```
   - 如需自行编译 Rust 内核（需要 `stable-x86_64-pc-windows-gnu` 或 MSVC + `maturin`）：
     ```powershell
     cd rust_core
     ..\.venv_app\Scripts\maturin develop --release --target x86_64-pc-windows-gnu
     ```
2. **创建语音合成虚拟环境 `.venv_tts`**（需要 NVIDIA 显卡 + CUDA，同时安装双引擎）：
   ```powershell
   python -m venv .venv_tts
   .\.venv_tts\Scripts\pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
   .\.venv_tts\Scripts\pip install -r tts_server\requirements.txt qwen-tts
   .\.venv_tts\Scripts\pip install omegaconf einops munch jieba cn2an g2p-en wetext sentencepiece librosa safetensors accelerate modelscope descript-audiotools json5 openai-whisper tiktoken fugashi unidic-lite opencv-python textstat
   .\.venv_tts\Scripts\pip install --no-deps --ignore-requires-python -e third_party\index-tts
   ```
3. 将 `ffmpeg.exe` 与 `ffprobe.exe` 放入 `bin/` 目录。
4. 双击 **`3_启动TRPG-Replay_IDE.bat`** 即可直接启动。

---

## RGL 情绪与抽卡语法

在 `.rgl` 剧本对话行中，可在角色名后直接添加 `#情绪` 与可选的 `,seed=N`（用于单句抽卡重跑），完全兼容立绘差分 `.差分名` 与所有原生 RGL 控制指令：

```text
[KP]: 窗外的雨越下越大，壁炉里的火苗突然剧烈晃动了一下。{*}
[林晚#惊恐]: 等等，门把手自己在动！{*}
[林晚.惊恐#惊恐,seed=7]: 快把门顶住！{*}
[沈砚#低语]: 嘘……别出声，天花板上好像有动静。{*}
```

* 角色表 `Voice` 列支持格式：
  * `Local::qwen3:<voice_id>` 或 `Local::qwen3:<voice_id>:<default_emotion>`
  * `Local::indextts2:<voice_id>` 或 `Local::indextts2:<voice_id>:<default_emotion>`
* **声线捏脸台**：在左侧「音色」面板点击 `+` 打开 **声线捏脸台**：
  * **AI 声线捏脸台**：支持 8 套跑团预设、5 维度声线拼装器（性别/年龄/质感/语速节奏/情绪底色）、语言与标签、入库默认合成引擎选择，以及 `Seed` / `Temperature` / `Top-P` / `Repetition Penalty` 高级采样参数，支持先试听抽卡再入库；
  * **本地音频导入**：支持直接选择 3–15 秒干声 `.wav` / `.mp3` / `.ogg` / `.flac` 一键入库用于零样本克隆。

---

## 致谢

- 核心工程格式与渲染框架源自开源项目 [回声工坊 (TRPG-Replay-Generator)](https://github.com/dthylacetate/TRPG-Replay-Generator)。
- 本地语音合成由 [Qwen3-TTS](https://huggingface.co/Qwen) 与 [IndexTTS-2](https://github.com/index-tts/index-tts) 提供离线能力支持。
