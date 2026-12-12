# TRPG-Replay（纯本地离线双引擎跑团 Replay 制作工具）

基于回声工坊（TRPG-Replay-Generator）重构的**纯本地离线**跑团 Replay 视频制作工程：
- **彻底移除所有云端付费 TTS 依赖**（阿里云、Azure、腾讯云、在线鉴权上报）。
- **内置本地双引擎 TTS 服务**（`IndexTTS2` + `Qwen3-TTS`），采用**单槽显存自动切换 + 按引擎分组批量调度**，专为 **RTX 3080 10G** 等消费级显卡优化，不爆显存。
- **支持 `角色#情绪[,seed=N]` 行内标注**、全局/角色级音色情绪库、内容哈希缓存与单句抽卡重跑。

---

## 目录结构

```text
TRPG-Replay/
├── replay_app/          # 改造后的回声工坊主程序（仅保留 LocalTTS 与 Beats 节奏音）
├── tts_server/          # 独立的本地双引擎 FastAPI TTS 服务
│   ├── server.py        # /tts, /tts/batch, /voice_design, /voices, /emotions, /health
│   ├── engine_manager.py# 单槽显存懒加载与自动卸载切换
│   ├── voice_library.py # 音色库与全局/角色级情绪解析
│   └── engines/         # indextts2_engine.py & qwen3_engine.py
├── voices/              # 本地音色库 & 全局情绪配置（_emotions_global/emotions.yaml）
├── models/              # 本地模型权重目录（自行下载，不入 git）
├── cache/tts/           # MD5 内容哈希音频缓存（改单句时其余台词秒过）
└── scripts/             # 启动脚本与捏音色工具
```

---

## 剧本「角色 + 情绪」标注语法

在 `.rgl` 剧本对话行中，可以直接在角色名后加 `#情绪` 和可选的 `,seed=数字`（用于单句抽卡重跑），完全兼容原有差分与透明度语法：

```text
[KP]: 窗外的雨越下越大，壁炉里的火苗突然剧烈晃动了一下。{*}
[调查员A#惊恐]: 等等，门把手自己在动！{*}
[调查员A.惊恐立绘#惊恐,seed=3]: 快把门顶住！{*}
[调查员B#低语]: 嘘……别出声，走廊里有人在走动。{*}
```

* 角色表 `Voice` 列支持格式：
  * `Local::indextts2:sample_kp`（指定引擎 + 音色 ID）
  * `Local::qwen3:girl_energetic:happy`（指定引擎 + 音色 ID + 默认情绪）
  * `sample_kp`（省略前缀时自动使用该音色 `meta.yaml` 中的默认引擎）
* 内置中文情绪别名：`平静`、`开心`、`愤怒`、`悲伤`、`惊恐`、`低语`、`吐槽`、`严肃`（详见 `voices/_emotions_global/emotions.yaml`）。

---

## 环境部署（推荐两个独立虚拟环境）

### 1. 本地 TTS 服务环境（推荐 Python 3.10–3.12 + CUDA）
```powershell
python -m venv .venv_tts
.\.venv_tts\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
pip install -r tts_server\requirements.txt

# 安装 Qwen3-TTS（用于自然合成 & 凭空捏新音色）
pip install qwen-tts

# 安装 IndexTTS2（用于强演技/情绪解耦合成）
git clone https://github.com/index-tts/index-tts.git ..\index-tts
pip install -e ..\index-tts
# 将 IndexTTS2 权重放到 models\IndexTTS-2\（含 config.yaml）
```

### 2. 回声工坊主程序环境
```powershell
python -m venv .venv_app
.\.venv_app\Scripts\activate
pip install -r replay_app\requirements.txt
```

---

## 使用流程

1. 双击 `scripts\start_tts_server.bat` 启动本地 TTS 服务（默认 `http://127.0.0.1:9880`）。
2. （可选）用 Qwen3-TTS 捏造一个新角色音色存入 `voices/`：
   ```powershell
   python scripts\design_voice.py --id uncle_detective --name "沧桑侦探" --desc "略带沙哑、沉稳冷静的中年男声"
   ```
3. 双击 `scripts\start_replay_gui.bat` 打开回声工坊，在【音源选择】的「本地TTS」标签页中挑选音色并试听，点击语音合成即可全自动按引擎分组离线批量生成。
