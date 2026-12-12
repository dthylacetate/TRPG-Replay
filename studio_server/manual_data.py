#!/usr/bin/env python
# coding: utf-8
"""Built-in RplGenStudio Operation Manual & RGL Command Reference.

Synthesized from the official 回声工坊 (RplGenStudio) manual and verified
against `replay_app/core/ScriptParser.py` and `replay_app/core/Motion.py`,
plus TRPG-Replay local offline TTS extensions (`#情绪,seed=N`).
"""

from __future__ import annotations

from typing import Any, Dict, List

OFFICIAL_MANUAL_URL = "https://www.wolai.com/mJpcu5LUk3cECUjNXfHaqT"

COMMAND_CATEGORIES: List[Dict[str, str]] = [
    {"id": "all", "label": "全部指令"},
    {"id": "dialog", "label": "对话与语音"},
    {"id": "scene", "label": "场景与图层"},
    {"id": "trpg", "label": "跑团演出"},
    {"id": "control", "label": "动态控制与变量"},
    {"id": "effect", "label": "切换特效与文本动画"},
]

OPERATION_GUIDES: List[Dict[str, Any]] = [
    {
        "id": "quickstart",
        "title": "1. 快速上手与工程结构",
        "tag": "入门必读",
        "summary": "理解 .rgpj 工程的三大核心模块，5 分钟跑通第一个 Replay 视频。",
        "sections": [
            {
                "heading": "工程文件的三棵树（左侧资源管理器）",
                "bullets": [
                    "媒体库 (MediaDef)：定义画面上用到的所有素材对象，分为「位置、字体、气泡、立绘、背景、音频」6 大类共 17 种对象。",
                    "角色配置 (CharTable)：为每位跑团角色（及不同差分如 default / 惊恐 / 开心）绑定立绘、气泡以及本地离线 TTS 音色与默认情绪。",
                    "剧本文件 (RplGenLog)：以 .rgl 标记语言编写的演出脚本，支持「分镜表」可视化查看与「RGL 源码」直接编辑。",
                ],
            },
            {
                "heading": "标准制作流程",
                "bullets": [
                    "① 新建或打开 .rgpj 工程（文件 -> 新建工程，或点击顶部工程切换栏）。",
                    "② 通过「项目 -> 从预设模板库导入...」一键导入 17 套本地离线风格模板（免 Steam），或进入媒体库各分类导入自己的立绘/背景/字体/音效。",
                    "③ 在「角色配置」中绑定每个角色的立绘、气泡与本地音色（IndexTTS2 / Qwen3-TTS）。",
                    "④ 在左侧「跑团记录解析」导入 QQ / 海豹骰（SealDice）记录，自动生成带 {*} 标记和 <dice>: 动画的 RGL 剧本。",
                    "⑤ 点击「一键合成」离线生成全部台词配音 -> 「音频质检」排查异常 -> 预览任意帧 -> 「导出视频」或「导出 PR 工程」。",
                ],
            },
        ],
    },
    {
        "id": "mediadef",
        "title": "2. 媒体库 6 大分类与 17 种对象",
        "tag": "素材管理",
        "summary": "在左侧媒体库点开任意分类即可查看实时 1080p 画布预览与可视化参数面板。",
        "sections": [
            {
                "heading": "新增子项与批量导入技巧",
                "bullets": [
                    "点击任意分类后，左下角「新增子项」会以中文列出该分类的全部可选子类，鼠标悬停可查看详细说明。",
                    "左键点击子类按钮：新建一个空白对象；右键点击子类按钮（非位置类）：直接弹出文件选择器批量导入本地文件并按该子类创建。",
                    "所有引用类参数（如主文本、头文本、定位、对齐方式、标签色、角色列）均已还原为下拉列表，避免手写拼错。",
                ],
            },
            {
                "heading": "6 大分类速览",
                "bullets": [
                    "位置 (Pos)：固定点(Pos)、自由点(FreePos，可用 <move> 移动)、点网格(PosGrid)、曲线(BezierCurve，运动轨迹)。",
                    "字体 (Text)：字体(Text)、描边字体(StrokeText)、富文本(RichText，支持内联样式与图标)、血条标签(HPLabel)。",
                    "气泡 (Bubble)：气泡(Bubble)、气球(Balloon，支持多头文本)、动态气泡(DynamicBubble，底图随字数伸缩)、聊天窗(ChatWindow，社交软件滚动样式)。",
                    "立绘 (Animation)：立绘(Animation，静态图/APNG/GIF/序列帧)、精灵(Sprite，支持拆分的眨眼与口型同步)。",
                    "背景 (Background)：画面最底层的背景层，支持图片或纯色名（如 black / white）。",
                    "音频 (Audio)：音效(Audio，对话行内单次播放)、背景音乐(BGM，可循环并通过 <BGM>: 控制)。",
                ],
            },
        ],
    },
    {
        "id": "chartable_tts",
        "title": "3. 角色配置与本地离线 TTS 音色库",
        "tag": "配音核心",
        "summary": "彻底告别云端付费 API，纯本地双引擎（IndexTTS2 / Qwen3-TTS）支持情绪控制与抽卡。",
        "sections": [
            {
                "heading": "双引擎定位与切换",
                "bullets": [
                    "IndexTTS2：情绪表现力极强，支持按情绪参考音频切换语气（neutral / happy / sad / angry / fear / surprise / whisper 等），适合核心剧情与情绪爆发。",
                    "Qwen3-TTS：推理速度快、自然度高，支持通过自然语言描述「捏新音色」（VoiceDesign Studio，左侧音色库点击 + 打开）。",
                    "单槽位显存管理：两个引擎不会同时占满显存，切换时自动卸载旧模型并加载新模型（10GB 显存流畅运行）。",
                ],
            },
            {
                "heading": "角色差分与行内情绪覆盖",
                "bullets": [
                    "每个角色可以有多个差分（如 林晚.default、林晚.惊恐），在剧本中写 [林晚.惊恐]:台词 即可切换立绘/气泡与语音配置。",
                    "也可以不建新差分，直接在剧本行内指定情绪与随机种子：[林晚#fear,seed=7]:那上面有什么东西！",
                ],
            },
        ],
    },
    {
        "id": "log_parser",
        "title": "4. 海豹骰 / QQ 跑团记录一键解析",
        "tag": "效率工具",
        "summary": "将原始群聊记录秒变规范 RGL 剧本，自动保留场外与骰点注释并生成掷骰动画。",
        "sections": [
            {
                "heading": "解析规则说明",
                "bullets": [
                    "括号场外发言（如（抱歉手机快没电了））：自动转为 # 注释行保留，不删内容也不进入配音。",
                    "海豹骰指令（.ra / .rc / .rd / .sc 等）与骰娘播报：自动注释原文，并紧接生成原生 <dice>:(技能,100,成功率,出目) 演出指令。",
                    "图片/CQ码/QQ链接：自动注释标记，方便后期手动替换背景或立绘。",
                    "长句分段：勾选「长句自动按句号分段」后，超长独白会自动拆为多条对话，避免字幕溢出气泡。",
                ],
            },
        ],
    },
    {
        "id": "qa_export",
        "title": "5. 音频质检、视频导出与 PR 工程导出",
        "tag": "成片交付",
        "summary": "从批量配音、质检重抽，到 1080p MP4 成片或 Premiere Pro 二次剪辑。",
        "sections": [
            {
                "heading": "音频质检 (Audio QA)",
                "bullets": [
                    "点击剧本工具栏「音频质检」，自动扫描所有已合成音频，检测静音、过短/异常超长、语速畸变或文件缺失。",
                    "对不满意的单句台词，可在分镜表直接修改情绪或切换 seed 重新合成（重抽），无需重跑整本剧本。",
                ],
            },
            {
                "heading": "导出成片与 Premiere Pro 工程",
                "bullets": [
                    "导出 MP4：自动探测 NVIDIA NVENC 硬件加速（h264_nvenc）并平滑回退至 libx264，直接输出 1080p 视频。",
                    "导出 PR 工程：与原版回声工坊完全一致，生成 .prproj.xml 工程文件、对应 PNG 素材文件夹以及可选的 .main.srt / .head.srt 字幕文件，可直接拖入 Premiere Pro 继续精剪。",
                ],
            },
        ],
    },
    {
        "id": "copilot",
        "title": "6. AI Copilot 助手与快捷键",
        "tag": "AI 辅助",
        "summary": "在右侧 Copilot 面板用自然语言让 AI 帮你改剧本、标情绪、查错、合成或渲染预览。",
        "sections": [
            {
                "heading": "Copilot 可以直接调用 17 个本地 MCP 工具",
                "bullets": [
                    "你可以直接说：「帮我把第 5 到 15 行加上合适的情绪标签」「给 KP 换一个沉稳的男声」「检查剧本有没有语法错误并渲染第 8 帧看看」。",
                    "在「设置 -> AI Copilot」中填写任意兼容 OpenAI 接口的 Base URL / API Key / Model 即可启用。",
                ],
            },
            {
                "heading": "常用快捷键",
                "bullets": [
                    "Ctrl + S：保存当前打开的 RGL 剧本或配置。",
                    "F1：快速打开/切换本「操作手册与 RGL 指令集」标签页。",
                ],
            },
        ],
    },
]

RGL_COMMANDS: List[Dict[str, Any]] = [
    # ---------- 1. 对话与语音 ----------
    {
        "id": "dialog_basic",
        "category": "dialog",
        "name": "对话行（基础 / 多人同框 / 差分 / 透明度）",
        "syntax": "[角色1(透明度).差分,角色2]:台词内容#换行内容",
        "summary": "最核心的剧本行，控制谁在说话、画面上站着谁、显示什么台词。",
        "description": "方括号内最多同时放 3 位角色，首位角色为当前发言者（使用其气泡与语音），其余角色仅展示立绘。角色名后可用 (0~100) 指定立绘透明度，用 .差分名 切换角色差分；台词中用 # 手动换行。",
        "params": [
            {"name": "[角色1,角色2,角色3]", "desc": "角色名列表（最多 3 个），首位角色为发言者。"},
            {"name": "(透明度)", "desc": "可选，0~100 的整数，控制该角色立绘不透明度。"},
            {"name": ".差分", "desc": "可选，角色表中的 Subtype，省略时为 default。"},
            {"name": "#", "desc": "台词文本中的手动换行符。"},
        ],
        "example": "[林晚,沈砚(60).严肃]:门缝里透出一点暖黄的光，#还能闻到一股淡淡的蜡油味。",
        "insert_snippet": "[角色名]:这里填写台词内容{*}",
    },
    {
        "id": "dialog_emotion_seed",
        "category": "dialog",
        "name": "本地 TTS 行内情绪与抽卡种子（增强语法）",
        "syntax": "[角色名.差分#情绪,seed=数字]:台词内容{*}",
        "summary": "为单句台词临时覆盖本地 TTS 合成情绪与随机种子，无需新建角色差分。",
        "description": "TRPG-Replay 本地离线 TTS 专属扩展语法。在角色名（或差分名）后加 #情绪名 可临时指定该句语气（支持 neutral / happy / sad / angry / fear / surprise / whisper 及中文别名如 惊恐/开心/愤怒/低语），加 seed=整数 可固定或更换抽卡结果。",
        "params": [
            {"name": "#情绪", "desc": "临时覆盖本句合成情绪，如 #fear、#angry、#whisper 或 #惊恐。"},
            {"name": "seed=N", "desc": "可选随机种子（整数），对单句不满意时换个数字即可重抽。"},
        ],
        "example": "[林晚#fear,seed=7]:……这店不是只有一层吗？{*}",
        "insert_snippet": "[角色名#fear,seed=42]:台词内容{*}",
    },
    {
        "id": "sound_asterisk",
        "category": "dialog",
        "name": "星标语音与行内音效",
        "syntax": "[角色]:台词{*}  /  {*指定朗读文本}  /  {音频路径;*时长}  /  {音效名;延迟帧}",
        "summary": "标记待合成语音、指定特殊读音、绑定已合成音频，或在对话同时播放音效。",
        "description": "每条对话行最多包含 1 个星标语音块（决定该句持续时长），以及任意个普通音效块 {音效名;延迟帧}。{*} 表示待语音合成；{*文本} 可让配音读出与字幕不同的文本（常用于多音字或省略号）。",
        "params": [
            {"name": "{*}", "desc": "待合成标记，点击「一键合成」后会自动替换为 {音频路径;*秒数}。"},
            {"name": "{*指定文本}", "desc": "字幕仍显示冒号后的原文，但 TTS 实际按括号内文本朗读。"},
            {"name": "{路径;*时长}", "desc": "已合成或外部导入的语音文件及其时长（秒）。"},
            {"name": "{音效名;延迟帧}", "desc": "在对话开始后延迟指定帧数播放媒体库中的 Audio 音效，延迟为 0 可简写为 {音效名}。"},
        ],
        "example": "[沈砚]:「咔哒」一声，锁开了。{SE_lock;5}{*}",
        "insert_snippet": "{SE_音效名;0}{*}",
    },
    {
        "id": "comment",
        "category": "dialog",
        "name": "注释行",
        "syntax": "# 注释或场外备注内容",
        "summary": "以 # 开头的行会被渲染器与语音合成完全忽略，适合保留场外发言与章节分隔。",
        "description": "海豹骰/QQ 跑团记录解析器会自动把括号场外发言、原始骰子命令与图片链接转为注释行，方便回溯原记录而不影响视频画面。",
        "params": [
            {"name": "# 内容", "desc": "行首必须为英文半角 #。"},
        ],
        "example": "# 第一幕：雨夜拾遗书店（场外：KP提示记得先过侦查）",
        "insert_snippet": "# 章节备注",
    },

    # ---------- 2. 场景与图层 ----------
    {
        "id": "background",
        "category": "scene",
        "name": "背景切换",
        "syntax": "<background><效果=帧数>:背景对象名",
        "summary": "切换当前画面的背景层（BG 图层），可附带黑屏淡入淡出或交叉溶解特效。",
        "description": "背景对象需预先在「媒体库 -> 背景」中定义，也可直接使用内置纯色名 black / white。<效果=帧数> 可省略，省略时沿用全局默认背景切换效果。",
        "params": [
            {"name": "<效果=帧数>", "desc": "可选，如 <black=30>（黑屏过渡30帧）、<cross=20>（交叉溶解20帧）。"},
            {"name": "背景对象名", "desc": "媒体库中的 Background 对象名，或 black / white。"},
        ],
        "example": "<background><black=30>:书店雨夜外景",
        "insert_snippet": "<background><black=30>:背景对象名",
    },
    {
        "id": "animation",
        "category": "scene",
        "name": "常驻立绘层 (AmS)",
        "syntax": "<animation><效果=帧数>:立绘名  /  (立绘1,立绘2)  /  NA",
        "summary": "在常驻立绘图层放置或清除道具、前景装饰或固定角色立绘，不随对话角色切换消失。",
        "description": "与对话行自动显示的 Am1~Am3 图层不同，<animation> 控制的常驻立绘（AmS 图层）会一直保留在画面上，直到下一次 <animation>:NA 清除或替换为其他对象。支持用括号同时放置多个立绘。",
        "params": [
            {"name": "立绘名 / (立绘1,立绘2)", "desc": "单个 Animation 对象名，或括号包裹的多个对象名。"},
            {"name": "NA", "desc": "清除当前常驻立绘层。"},
        ],
        "example": "<animation><cross=15>:(旧账簿特写,回放标记)",
        "insert_snippet": "<animation><cross=15>:立绘对象名",
    },
    {
        "id": "bubble",
        "category": "scene",
        "name": "常驻气泡层 (BbS)",
        "syntax": "<bubble><效果=帧数>:气泡对象(\"头文本\",\"主文本\",<文本效果>)  /  NA",
        "summary": "在画面常驻显示时间地点栏、章节标题或提示框，不随普通对话覆盖。",
        "description": "控制独立于普通对话气泡的常驻气泡图层（BbS）。可传入气泡名与自定义头文本/主文本，也可以只写气泡名显示空白底图，写 NA 清除。",
        "params": [
            {"name": "气泡对象", "desc": "媒体库中的 Bubble / DynamicBubble 对象名。"},
            {"name": "\"头文本\",\"主文本\"", "desc": "可选，用英文双引号包裹的显示文字。"},
            {"name": "<文本效果>", "desc": "可选，如 <w2w=2> 或 <all=0>。"},
        ],
        "example": "<bubble><cross=15>:全屏大字(\"10月31日 23:52\",\"拾遗书店 · 雨夜\",<w2w=2>)",
        "insert_snippet": "<bubble><cross=15>:气泡对象(\"标题\",\"正文\",<all=0>)",
    },
    {
        "id": "bgm",
        "category": "scene",
        "name": "背景音乐控制",
        "syntax": "<BGM>:音乐对象名  /  <BGM>:stop",
        "summary": "开始播放、切换或停止循环背景音乐（支持 <BGM>: 与 <bgm>: 大小写）。",
        "description": "切换新的 BGM 时会自动停止上一首；写 stop 则停止当前背景音乐。BGM 对象需在「媒体库 -> 音频」中创建为「背景音乐 (BGM)」子类。",
        "params": [
            {"name": "音乐对象名", "desc": "媒体库中已定义的 BGM 对象名。"},
            {"name": "stop", "desc": "停止当前正在播放的背景音乐。"},
        ],
        "example": "<BGM>:雨夜悬疑钢琴",
        "insert_snippet": "<BGM>:BGM对象名",
    },
    {
        "id": "clear",
        "category": "scene",
        "name": "清空聊天窗",
        "syntax": "<clear>:聊天窗对象名",
        "summary": "清空指定 ChatWindow（聊天窗）中已累积的历史聊天记录。",
        "description": "仅对「聊天窗 (ChatWindow)」类型气泡生效，常用于切换聊天场景或新开一段群聊时清空旧消息。",
        "params": [
            {"name": "聊天窗对象名", "desc": "媒体库中类型为 ChatWindow 的对象名。"},
        ],
        "example": "<clear>:调查员群聊窗",
        "insert_snippet": "<clear>:聊天窗对象名",
    },

    # ---------- 3. 跑团演出 ----------
    {
        "id": "dice",
        "category": "trpg",
        "name": "掷骰检定动画",
        "syntax": "<dice>:(检定名,骰子面数,检定阈值,最终出目)",
        "summary": "播放原生掷骰滚动与成功/失败判定动画，支持同一行并行展示多个骰子。",
        "description": "检定判定规则由「全局设置 -> 预设动画 -> 掷骰模式」（COC / DND / 无规则）决定。如果只是纯掷骰没有成功率阈值，第 3 项填 NA。多个骰子用英文逗号分隔。",
        "params": [
            {"name": "检定名", "desc": "显示的技能或事件标题，如 侦查、锁匠、理智检定。"},
            {"name": "骰子面数", "desc": "整数，如 100（D100）、20（D20）、6（D6）。"},
            {"name": "检定阈值", "desc": "目标成功率/难度整数，无判定时填 NA。"},
            {"name": "最终出目", "desc": "实际掷出的点数整数。"},
        ],
        "example": "<dice>:(沈砚·锁匠,100,45,27),(林晚·侦查,100,60,88)",
        "insert_snippet": "<dice>:(侦查,100,60,35)",
    },
    {
        "id": "hitpoint",
        "category": "trpg",
        "name": "生命值 / 理智值变动动画",
        "syntax": "<hitpoint>:(标题或角色名,最大值,变化前数值,变化后数值)",
        "summary": "播放心形/血条扣血或回血动画，用于展示伤害结算、治疗或 SAN 值损失。",
        "description": "心形贴图与音效可在「全局设置 -> 预设动画 (BIA)」中自定义。变化后数值小于变化前播放扣血动画，大于变化前播放回复动画。",
        "params": [
            {"name": "标题或角色名", "desc": "动画上方显示的文字，如 沈砚 HP。"},
            {"name": "最大值", "desc": "血量上限（整数）。"},
            {"name": "变化前数值", "desc": "变动前的当前值（整数）。"},
            {"name": "变化后数值", "desc": "变动后的目标值（整数）。"},
        ],
        "example": "<hitpoint>:(沈砚 HP,12,12,8)",
        "insert_snippet": "<hitpoint>:(角色名,10,10,7)",
    },
    {
        "id": "wait",
        "category": "trpg",
        "name": "画面停顿等待",
        "syntax": "<wait>:停顿帧数",
        "summary": "让画面保持上一小节的结束状态静止指定帧数，用于制造悬疑停顿或留白。",
        "description": "停顿时间以帧为单位（在 30fps 工程中，30 帧 = 1 秒）。等待期间不会清除常驻图层（BG / AmS / BbS）和背景音乐。",
        "params": [
            {"name": "停顿帧数", "desc": "正整数帧数，如 30 表示 30fps 下停顿 1 秒。"},
        ],
        "example": "<wait>:45",
        "insert_snippet": "<wait>:30",
    },

    # ---------- 4. 动态控制与变量 ----------
    {
        "id": "move",
        "category": "control",
        "name": "移动自由点 (FreePos)",
        "syntax": "<move:自由点名>:目标坐标或位置对象",
        "summary": "实时改变 FreePos 的坐标，所有绑定该自由点的立绘、气泡会同步移动。",
        "description": "目标可以是绝对坐标 (x,y)、另一个位置对象名、贝塞尔曲线对象（沿曲线运动），或者位置加减运算（如 原位置+(100,0)）。",
        "params": [
            {"name": "自由点名", "desc": "媒体库中类型为 FreePos 的对象名。"},
            {"name": "目标位置", "desc": "坐标 (x,y)、Pos 对象、BezierCurve 对象，或加减表达式如 PosA+(200,-50)。"},
        ],
        "example": "<move:KP立绘位置>:(320,480)",
        "insert_snippet": "<move:自由点名>:(640,360)",
    },
    {
        "id": "table",
        "category": "control",
        "name": "动态修改角色表属性",
        "syntax": "<table:角色名.列名>:新值  /  <table:角色名.差分.列名>:新值",
        "summary": "在剧本播放中途动态更新角色表的字段（如 HP、SAN、自定义栏位、立绘或气泡）。",
        "description": "配合「气球 (Balloon)」或「血条标签 (HPLabel)」使用时，可以在台词之间实时刷新角色状态栏上的血量、理智或状态文本。省略差分名时会修改该角色的所有差分。",
        "params": [
            {"name": "角色名.差分.列名", "desc": "目标角色与列名（如 HP、SAN、Animation、Bubble 或自定义列）。"},
            {"name": "新值", "desc": "要写入的新文本或对象名。"},
        ],
        "example": "<table:沈砚.default.HP>:8/12",
        "insert_snippet": "<table:角色名.default.列名>:新值",
    },
    {
        "id": "set",
        "category": "control",
        "name": "设置全局演出参数",
        "syntax": "<set:参数名>:参数值",
        "summary": "从当前行开始修改默认切换特效、默认时长、无配音阅读语速、次要角色变暗等参数。",
        "description": "支持的参数完整列表（与源码 ScriptParser.py 完全一致）：\n• 时长类（帧数整数）：am_dur_default（立绘切换帧）、bb_dur_default（气泡切换帧）、bg_dur_default（背景切换帧）、tx_dur_default（文本动画帧）、asterisk_pause（句间停顿帧）\n• 效果类：am_method_default、bb_method_default、bg_method_default、tx_method_default（如 <cross=15>、<w2w=2>）\n• 阅读与视觉：speech_speed（无配音时每分钟字数，默认 220）、secondary_alpha（非发言角色透明度 0~100）、secondary_brightness（非发言角色亮度 0~100）\n• 曲线与协议：formula（运动速率函数：linear / quadratic / quadraticR / sigmoid / right / left / sincurve）、inline_method_apply（function / anime / both / none）、method_protocol（identical / charactor / none）。",
        "params": [
            {"name": "参数名", "desc": "上述 15 个受支持的内置参数名之一。"},
            {"name": "参数值", "desc": "整数、效果标签（如 <cross=15>）或枚举关键字。"},
        ],
        "example": "<set:am_method_default>:<cross=15>\n<set:secondary_brightness>:65",
        "insert_snippet": "<set:am_method_default>:<cross=15>",
    },

    # ---------- 5. 切换特效与文本动画 ----------
    {
        "id": "ab_method",
        "category": "effect",
        "name": "立绘/气泡/背景切换特效组合",
        "syntax": "<透明度_运动_方向_尺度_进出=帧数>",
        "summary": "用下划线自由组合 5 维动态切换效果，写在角色框或场景标签之后。",
        "description": "5 个维度可按需任意组合（缺省项自动取默认值）：\n1. 透明度：replace（直接替换）、black（淡入淡出）、cross（交叉溶解）、delay（延后替换）\n2. 运动：static（静止）、pass（滑过）、leap（跳入跳出）、circular（环形）、shake（震动）\n3. 方向：up / down / left / right / DG45（任意角度，如 DG45 表示 45 度）\n4. 尺度：major（长距离30%）、minor（短距离12%）、entire（全屏100%）、或纯像素整数（如 100）\n5. 进出：both（双端）、in（仅切入）、out（仅切出）",
        "params": [
            {"name": "组合关键字", "desc": "多个关键字用下划线 _ 连接，顺序不限。"},
            {"name": "=帧数", "desc": "可选，本次过渡持续帧数（如 =15）。"},
        ],
        "example": "[林晚]<cross_leap_up_minor_in=12>:你听到了吗？楼上有脚步声！",
        "insert_snippet": "<cross_leap_up_minor_in=12>",
    },
    {
        "id": "tx_method",
        "category": "effect",
        "name": "文本逐字/逐行显示动画",
        "syntax": "[角色]:台词内容<效果=帧数>",
        "summary": "控制气泡内台词文字的出现方式（瞬间显示、逐字打出、逐行浮现）。",
        "description": "紧跟在对话行台词文本之后（音效花括号之前）。最常用的是 <w2w=2>（每 2 帧打出 1 个字，打字机效果）和 <all=0>（瞬间全部显示）。",
        "params": [
            {"name": "<all=0>", "desc": "瞬间显示全部台词。"},
            {"name": "<w2w=N>", "desc": "逐字显示，每 N 帧出现一个字（推荐 1~3）。"},
            {"name": "<l2l=N>", "desc": "逐行显示，每 N 帧出现一行。"},
            {"name": "<run=N>", "desc": "滚动推进显示效果。"},
        ],
        "example": "[希亚]:天花板上，有一道你们进门时没有注意到的活板门。<w2w=2>{*}",
        "insert_snippet": "<w2w=2>",
    },
]


def build_agent_rgl_cheatsheet() -> str:
    """Compact RGL syntax reference injected into AI Copilot system prompt."""
    lines = ["【RGL 剧本核心指令速查（严格遵守以下语法）】"]
    for cmd in RGL_COMMANDS:
        lines.append(f"- {cmd['name']}: `{cmd['syntax']}`  示例: `{cmd['example'].splitlines()[0]}`")
    return "\n".join(lines)
