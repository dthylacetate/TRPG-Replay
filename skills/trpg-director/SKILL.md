---
name: trpg-director
description: TRPG-Replay Studio 本地工作流扩展技能：配合内置 Agent 与 MCP 工具（trpg-replay）操作本地 .rgpj 工程、解析海豹骰/QQ 跑团 Log、使用 `rplgen-polish` 进行文字润色与结构自检，并调用本地双引擎 TTS（Qwen3-TTS / IndexTTS-2）批量合成音频、质检抽卡与导出成片。涉及 RGL 剧本语法、润色规范、分行排版与演出配方时，严格以 `rplgen-studio` 与 `rplgen-polish` 技能为准。
---

# TRPG-Replay 本地工程与离线配音工作流（扩展层）

> **权威优先级约定**：本技能仅补充 TRPG-Replay Studio 的**本地 `.rgpj` 工具链、MCP 工具调用、以及本地离线双引擎 TTS（`Local::` / `#情绪[,seed=N]`）能力**。凡涉及 **RGL 剧本语法、文字润色纪律、只读区保护、中文全角标点、`#备注` / 分行规范、角色表情差分补全、旁白关联主体、媒体清单约束、全局设置块与演出配方**，一律以 [rplgen-studio](../rplgen-studio/SKILL.md) 和 [rplgen-polish](../rplgen-polish/SKILL.md) 为最高规范；出现任何冲突时，**严格以 `rplgen-studio` 与 `rplgen-polish` 为准**。

---

## 1. 标准执行闭环（Agent / MCP 工具调用顺序）

1. **先摸底，不瞎猜**：
   - 调用 `inspect_project(project_path)` 获取工程中已定义的角色/差分清单（`chartab`）、媒体库名称清单（背景、BGM、音效、气泡）与现有剧本名。
   - **背景 / 媒体名称唯一来源原则**：严禁自行编造工程 `mediadef` 之外的背景、BGM 或音效名；找不到时应在剧本头部注释列出需要用户在媒体库新建的清单。
   - 如需本地配音，调用 `list_voices()` 获取当前可用音色预设，如有必要先用 `upsert_character` 写入/更新角色表。
2. **原始 Log 转换与剧本润色（遵循 `rplgen-polish` + `rplgen-studio`）**：
   - 收到 QQ / 海豹骰（SealDice）原始 Log 时，可先调用 `parse_raw_log(raw_text)` 完成初步清洗（括号场外转 `# [OOC]` 注释保留、`.ra`/`.rc`/`.sc` 指令转 `# [CMD]` 注释保留），再依据 `rplgen-polish` 的规则人工精修：
     - **只修文字与标点，不增删剧情**；保护只读语法区（`[]` `<>` `{}` `<set:...>` 富文本标签 `<dice>` `<hitpoint>` 媒体名）内的英文半角符号。
     - **完整分行规范**：每条 `#备注：【…】`、每条 `[骰子]`、每句角色对话均独立成行；对话行内部句号不超过 2 个；连续句号 `。。。` 统一为 `……`。
     - **按清单补全表情差分**：`chartab` 中存在差分（如 `林晚.惊恐`）的角色，每一次发言与内心独白都必须显式带 `.差分名`；没有额外差分的角色保持 `[角色]:` 裸名，严禁编造不存在的差分，更不能留下空差分尾随点 `[角色.]:`。
     - **旁白关联叙述主体**：以特定角色为主体/动作承接者的旁白行挂入角色框（如 `[旁白,艾琳.思考]:`），至多挂 1 位主体角色；纯环境、群体或无主体描写保持纯 `[旁白]:`。
     - **骰子演出兼容原则**：默认尊重既有的播报式骰子行（如 `[骰子,角色.差分]<all=1>:【某人进行检定：D100=xx】{NA;*0.7}{骰子音效}`）与原版 `<dice>:(描述,面数,检定值,出目)` 动画两种写法；仅在用户明确要求转换时相互改写。
     - **全球设置块与剧本长度**：存在同角色连续发言时，推荐在剧本开头配置 `<set:method_protocol>:charactor`（或 `identical`）以及全局设定的标准块；单剧本控制在 `<= 1000` 行以内。
3. **写入与双轨自检（必须同时通过）**：
   - 调用 `write_script(project_path, script_name, rgl_text)` 写入工程并运行 `RplGenLog` 解析与媒体/角色引用校验。
   - 调用 `check_script_polish(project_path, script_name)` 运行 `rplgen-polish/scripts/check_polish.py` 结构自检，确保 `ERROR = 0`，并逐条核对 `WARN` / `HINT`。
4. **本地离线配音与音频质检（仅在用户需要合成语音时）**：
   - 确认本地 TTS 服务在线后调用 `synthesize_script(project_path, script_name, output_script_name)`，将行尾 `{*}` / `{*指定读法}` 替换为本地合成后的 `{'./audio/...wav';*秒数}`。
   - 随后可调用 `audit_script_audio(project_path, script_name, auto_reroll=True)` 排查静音/吞字/爆音；对单句语气不满意时调用 `resynthesize_line(..., emotion=..., seed=...)` 局部重抽。
5. **视觉抽帧质检与导出**：
   - 调用 `render_preview_frame(project_path, script_name, line_index=...)` 抽查 1080p 渲染画面。
   - 调用 `export_video(project_path, script_name, ...)` 无头混音并导出 MP4。

---

## 2. 本地离线 TTS 扩展语法（TRPG-Replay Studio 专属增强）

在不违背 `rplgen-studio` 标准语法的前提下，本地双引擎 TTS 支持以下增强写法：

```text
[角色名.差分]:常规发言，使用角色表默认音色与情绪。{*}
[角色名.差分#fear]:临时覆盖本句 TTS 合成情绪为 fear（惊恐），不改变立绘。{*}
[角色名.差分#angry,seed=42]:固定随机种子抽卡（同一 seed 可复现）。{*}
[角色名.差分#seed=7]:保留默认情绪但更换抽卡种子。{*}
[角色名.差分]:……？！{*呃，什么？！}
```

- **可用行内情绪标签**（支持中英文）：`平静`/`neutral`、`低语`/`whisper`、`惊恐`/`panic`/`fear`、`严肃`/`serious`、`愤怒`/`angry`、`悲伤`/`sad`、`开心`/`happy`、`吐槽`/`sarcastic`、`惊讶`/`surprise`。
- 角色表 `Voice` 字段采用 `Local::<engine>:<voice_id>:<emotion>`（如 `Local::indextts2:lady_cool:neutral` 或 `Local::qwen3:youth_scholar:happy`）。
- 如剧本中包含不需要配音的旁白或纯字幕行，保持不加 `{*}` 即可，切勿擅自更改他人已标记的 `{*}` 范围。

---

## 3. 详细规范索引

- 剧本语法完整手册、切换效果表、可变参数、富文本与图层顺序 → [rplgen-studio/references/script-syntax.md](../rplgen-studio/references/script-syntax.md)
- 17 种常用演出配方（全局设置块、播报/动画骰子、道具展示、聊天窗、透明度视频等）→ [rplgen-studio/references/staging-recipes.md](../rplgen-studio/references/staging-recipes.md)
- 润色与四道转换完整规则 → [rplgen-polish/SKILL.md](../rplgen-polish/SKILL.md)
- 原始 Log 转换参考与脚本 → [rplgen-studio/references/conversion-guide.md](../rplgen-studio/references/conversion-guide.md)
