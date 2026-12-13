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
        "id": "concepts",
        "title": "1. 核心概念与画面是怎么拼出来的",
        "tag": "零基础必读",
        "summary": "第一次接触回声工坊？先花 2 分钟搞懂三大文件、图层叠放顺序（Zorder）和相对路径规则，后面所有操作都会豁然开朗。",
        "sections": [
            {
                "heading": "一个 .rgpj 工程由哪三部分组成？",
                "bullets": [
                    "① 媒体库 (MediaDef) ——「演员和道具仓库」：你视频里会出现的每一张背景图、立绘、对话框、字体、音效、BGM、坐标点，都要先在媒体库里注册成一个带名字的对象（例如叫「书店雨夜」「林晚立绘」「主气泡」）。",
                    "② 角色配置 (CharTable) ——「演员定妆表」：把「角色名 + 差分名（如 林晚.default、林晚.惊恐）」和媒体库里的「立绘 + 气泡」以及「本地语音音色」绑定在一起。这样写剧本时只需写 [林晚]:台词，软件就知道该把哪张立绘、哪个气泡、哪个声音端上台。",
                    "③ 剧本文件 (RplGenLog) ——「分镜演出脚本」：按时间顺序写下谁在说话、切什么背景、放什么 BGM、什么时候掷骰子或扣血。一个工程里可以建多个剧本文件（例如 第一幕、第二幕）。",
                ],
            },
            {
                "heading": "画面的图层叠放顺序（Zorder）是怎么工作的？",
                "bullets": [
                    "每一帧画面都是像 Photoshop 一样一层层往上叠的，默认从底到顶的顺序是：BG2 → BG1 → Am3 → Am2 → Am1 → AmS → Bb → BbS（可在「设置 -> 项目设置」里自定义）。",
                    "BG1 / BG2（背景层）：最底部的场景背景，由 <background>: 指令控制。",
                    "Am1 / Am2 / Am3（对话立绘层）：对话行 [角色1,角色2,角色3]:台词 中自动上台的立绘，最多同时站 3 个人，Am1 在最前。",
                    "AmS（常驻立绘层）：由 <animation>: 指令放置的前景道具、线索特写、录屏角标等，盖在普通立绘上方，不会因为换人说话而消失，直到 <animation>:NA 才撤掉。",
                    "Bb（对话气泡层）：当前发言角色的气泡和台词文字。",
                    "BbS（常驻气泡层）：由 <bubble>: 指令放置的常驻标题栏、时间地点条、地图提示等，盖在最顶层。",
                ],
            },
            {
                "heading": "路径前缀 @/ 是什么意思？",
                "bullets": [
                    "@/ 代表「当前 .rgpj 工程文件所在的文件夹」。例如工程在 D:/CoC/demo.rgpj，那么 @/media/bg.png 就指向 D:/CoC/media/bg.png。",
                    "使用 @/ 相对路径的好处是：以后你把整个工程文件夹拷到别的盘或发给朋友，所有图片、字体、音频都不会丢路径！在媒体库点「浏览...」选择工程目录内的文件时，软件会自动转为 @/ 路径。",
                ],
            },
        ],
        "tip": "一句话记住制作顺序：先在「媒体库」准备素材（或直接从预设模板库导入现成 UI）→ 再在「角色配置」给角色绑定立绘/气泡/音色 → 最后写或导入「剧本」→ 一键合成语音并导出视频！",
    },
    {
        "id": "pos_guide",
        "title": "2. 定位系统详解（固定点 / 自由点 / 点网格 / 曲线）",
        "tag": "媒体库 · 定位",
        "summary": "为什么不直接给每个立绘手写坐标 (x,y)，而要先建定位对象？一次搞懂 4 种定位对象的用途。",
        "sections": [
            {
                "heading": "画布坐标系规则",
                "bullets": [
                    "标准 1080p 画布宽 1920、高 1080。左上角是 (0, 0)，向右 X 增大，向下 Y 增大，右下角是 (1920, 1080)。",
                    "立绘、气泡、背景的「位置 (pos)」指的是图片**左上角**放在画布上的坐标（支持负数，用于把图片一部分藏在画面外）。",
                ],
            },
            {
                "heading": "4 种定位子类有什么区别？",
                "bullets": [
                    "【固定点 (Pos)】：画布上一个固定的坐标点，比如定义「左立绘位 = (120, 300)」「右立绘位 = (1200, 300)」。让所有左边出场的立绘都引用「左立绘位」，以后想整体微调站位，改这一个点就能让几十张立绘一起对齐！",
                    "【自由点 (FreePos)】：和固定点一样可以给多个媒体共用，但它是**可移动的**！在剧本里用 <move:自由点名>:(新X,新Y) 就能让所有绑定在这个自由点上的立绘和气泡同步瞬移或滑动。",
                    "【点网格 (PosGrid)】：给定起点、终点和水平/垂直点数，自动生成棋盘格子状的一组坐标点。适合战旗地图、跑团多人头像墙，在脚本中用 网格名[行,列] 取用某个格子。",
                    "【曲线 (BezierCurve)】：由起点、多个锚点和左右控制点组成的贝塞尔路径，配合 <move> 或动效可以让物体沿着平滑曲线飞行（比如子弹轨迹、地图行进路线）。",
                ],
            },
        ],
        "tip": "新手建议：先建 2~3 个「固定点」（如 左站位、中站位、右站位）给立绘复用；如果某个角色需要在剧情中走动，再把它改成「自由点」。",
    },
    {
        "id": "text_guide",
        "title": "3. 字体与文字详解（字体 / 描边字体 / 富文本 / 血条标签）",
        "tag": "媒体库 · 字体",
        "summary": "文字对象本身不会直接显示在屏幕上，它相当于「字号+颜色+换行规则的样式模板」，供气泡和气球调用。",
        "sections": [
            {
                "heading": "4 种字体子类有什么区别？",
                "bullets": [
                    "【字体 (Text)】：最基础的文字样式，指定字体文件（.ttf / .otf）、字号（fontsize）、颜色（RGBA 四元组，如 [255,255,255,255] 表示不透明纯白）以及每行最多字数（line_limit，超过会自动换行）。",
                    "【描边字体 (StrokeText)】：在普通字体基础上增加了外描边（edge_color 描边色、edge_width 描边像素宽度）和投影方向（projection：选「中心」就是均匀四周描边，选「右下 SE」就是阴影效果）。浅色背景上放白色字时必用！",
                    "【富文本 (RichText)】：允许在单句台词里混排不同颜色、加粗、斜体、字号，还可以配置「图标替换（sub_key / sub_icon）」，把特定关键词替换成小图片图标（例如把 [骰子] 替换为骰子图标）。",
                    "【血条标签 (HPLabel)】：跑团神器！它专门用来解析形如「8/12」的数值文本，把前景色图（fg_path）和背景色图（bg_path）自动绘制成**血条或心形格**！配合「气球 (Balloon)」和 <table:> 指令，就能在画面上做出实时掉血/掉 SAN 的状态条。",
                ],
            },
            {
                "heading": "新手最常踩的两个坑",
                "bullets": [
                    "台词超出对话框右边了？→ 去对应气泡引用的「字体」里把「单行字数 (line_limit)」调小即可。",
                    "字体文件建议放在工程目录下（用 @/ 路径），或者直接使用内置的思源黑体 ./assets/SourceHanSansCN-Regular.otf / 思源宋体 ./assets/SourceHanSerifSC-Heavy.otf。",
                ],
            },
        ],
        "tip": "一般一个工程至少建 2 个字体对象：一个「正文主字体」（字号 36~42，line_limit 24~30），一个「人名头字体」（描边字体，字号 40~46，加粗醒目）。",
    },
    {
        "id": "bubble_guide",
        "title": "4. 气泡系统详解（气泡 vs 气球 vs 动态气泡 vs 聊天窗）",
        "tag": "核心重点",
        "summary": "新手最容易搞混的 4 个概念！它们本质上都是「用来装文字的对话框容器」，只是功能强弱和排版方式不同。",
        "sections": [
            {
                "heading": "一句话分清 4 种对话框",
                "bullets": [
                    "① 【气泡 (Bubble)】—— 标准 AVG / Galgame 对话框：由「1 张底图 + 1 个主文本（显示台词）+ 1 个头文本（通常显示说话人名字）」组成。90% 的普通跑团 Replay 用它就够了。",
                    "② 【气球 (Balloon)】—— 升级版多栏位对话框：它和「气泡」几乎完全一样，唯一的区别是**可以添加多个头文本（头文本-1、头文本-2、头文本-3...）**！比如：头文本-1 绑定角色表的 Name（显示人名），头文本-2 绑定自定义列 HP（显示血量，甚至可以用血条标签 HPLabel 画出血条），头文本-3 绑定 SAN（显示理智值）。想做带状态栏的硬核跑团 UI，就选「气球」！",
                    "③ 【动态气泡 (DynamicBubble)】—— 会自己变大变小的气泡：普通气泡底图尺寸是死的，而动态气泡的底图会根据台词字数自动伸缩（支持「拉伸 stretch」或九宫格「拼贴 collage」，可设水平/垂直/自由缩放）。它最常用来做「聊天窗」里的单条微信/QQ 消息气泡。",
                    "④ 【聊天窗 (ChatWindow)】—— 社交软件/群聊滚动窗口：它自己不直接管字体，而是把多个「子气泡（通常是动态气泡）」和「子立绘（群聊头像）」装进一个滚动区域里。每次有人发言，新消息从底部顶上来，旧消息往上滚并保留在屏幕上，像真实 QQ/微信群聊一样！**注意：在角色表里给角色绑定聊天窗时，气泡栏必须写成 `聊天窗名:关键字`（例如 `调查员群聊窗:陆沉`）**，用 <clear>:聊天窗名 可以清空历史消息。",
                ],
            },
            {
                "heading": "气泡参数调校指南（避坑必看）",
                "bullets": [
                    "底图位置 (pos)：整个对话框图片放在 1080p 画布上的位置（如 [0, 720] 放在底部）。如果不想用底图（比如全屏纯字幕），把底图路径留空/填 None 即可。",
                    "主文本坐标 (mt_pos) & 头文本坐标 (ht_pos)：**注意！这两个坐标是相对于气泡底图左上角的偏移量，不是全屏坐标！** 例如底图在 [100, 700]，你想让台词距离底图左边缘 50px、上边缘 80px，那 mt_pos 就填 [50, 80]。",
                    "头文本目标 (ht_target)：决定头文本显示角色表里的哪一列。默认选「Name（角色名）」，如果是气球还可以选自定义列如 HP / SAN。",
                    "主文本对齐 (align / vertical_align) 与行距 (line_distance)：推荐 line_distance 填 1.3 ~ 1.6，字间距看着最舒服；改完点右上角「保存修改」，中间画布立刻渲染 1080p 真实效果！",
                ],
            },
        ],
        "tip": "不想从零手调坐标？点击顶部「模板库」，里面已经内置了 17 套本地离线风格模板（含通用 AVG、聊天窗、CoC 调查员面板等），一键导入后可以直接套用或照着它的参数微调！",
    },
    {
        "id": "anim_bg_guide",
        "title": "5. 立绘、精灵与背景详解（Animation / Sprite / Background）",
        "tag": "媒体库 · 图像",
        "summary": "静态立绘、会动的 APNG/GIF、会自动眨眼和张嘴说话的「精灵」，以及画面背景层的正确用法。",
        "sections": [
            {
                "heading": "立绘 (Animation) vs 精灵 (Sprite)",
                "bullets": [
                    "【立绘 (Animation)】：最通用的图像对象，支持单张透明 PNG，也支持 GIF、APNG 或多张序列帧图片。参数里的「帧率分频 (tick)」控制动画播放快慢（tick=1 表示每画面帧播一帧动画，tick=3 表示放慢 3 倍），「循环 (loop)」控制播完是否重头循环。",
                    "【精灵 (Sprite)】：专为有配音的视频打造的动态立绘！它需要 3 组图片：身体底图（filepath）、眨眼差分（eyepath）、嘴型差分（mouthpath）。视频渲染时，精灵会自动分析角色当前的语音波形，有声音就动嘴、停顿就闭嘴，同时每隔几秒（blink_mean / blink_std）自然眨一次眼！",
                    "缩放比例 (scale)：如果导入的立绘太大或太小，直接改 scale（如 0.6 或 1.2）即可，不需要去外部软件重新裁图。",
                ],
            },
            {
                "heading": "背景 (Background) 使用注意",
                "bullets": [
                    "背景层位于最底层，图片分辨率最好与工程画幅（1920×1080）一致或能完全覆盖画幅，否则露出的边缘可能会残留上一帧画面。",
                    "除了导入图片，背景路径也可以直接填英文颜色名 black（纯黑）或 white（纯白）作为转场黑屏/白屏。",
                ],
            },
        ],
        "tip": "批量导入小技巧：在左侧点开「立绘 (Animation)」或「背景 (Background)」分类后，直接右键点击左下角的「+ 立绘」或「+ 背景」按钮，可以一次多选几十张图片批量建好对象！",
    },
    {
        "id": "audio_guide",
        "title": "6. 音频系统（音效 Audio 与 背景音乐 BGM）",
        "tag": "媒体库 · 音频",
        "summary": "区分「单次音效」和「循环 BGM」两种音频对象，以及音量调节方式。",
        "sections": [
            {
                "heading": "音效 (Audio) vs 背景音乐 (BGM)",
                "bullets": [
                    "【音效 (Audio)】：用于开门声、枪声、翻书声、雷声等短音频。在剧本对话行末尾写 {音效名} 或 {音效名;延迟帧} 触发，每次只播一遍，不会打断当前 BGM。",
                    "【背景音乐 (BGM)】：用于铺垫场景氛围的长音频，默认开启循环（loop=是）。在剧本里用独立一行 <BGM>:音乐名 开始播放或无缝切歌，用 <BGM>:stop 停止。",
                    "音量 (volume)：0 ~ 100 的整数。建议 BGM 音量设在 25 ~ 45 左右，避免盖过角色的配音人声；音效可设在 70 ~ 100。",
                ],
            },
        ],
        "tip": "角色台词配音不需要手动建 Audio 对象！台词语音由本地 TTS 引擎自动合成并直接写入剧本的 {路径;*时长} 星标中。",
    },
    {
        "id": "chartable_guide",
        "title": "7. 角色配置（CharTable）、差分与本地离线配音",
        "tag": "角色与配音",
        "summary": "给角色配置多套表情差分、绑定本地双引擎离线 TTS 音色与情绪，以及自定义列进阶用法。",
        "sections": [
            {
                "heading": "角色名与差分（Name.Subtype）",
                "bullets": [
                    "每个角色在角色表里都以「角色名.差分名」标识。每个角色至少有一个名为 default 的默认差分（写 [林晚]:台词 时默认调用它）。",
                    "点击角色编辑页左上角「+ 新增差分」可以添加如 惊恐、开心、严肃、黑化 等差分，每个差分都可以独立指定不同的立绘、不同的气泡、甚至不同的默认说话情绪！",
                    "剧本里写 [林晚.惊恐]:怎么可能！ 就会自动切到惊恐立绘和对应情绪。",
                ],
            },
            {
                "heading": "双引擎本地离线 TTS（零云端费用）",
                "bullets": [
                    "IndexTTS2：主打**情绪表现力**，支持按情绪参考音频切换语气（neutral / happy / sad / angry / fear / surprise / whisper 等），适合戏剧张力强的跑团对话。",
                    "Qwen3-TTS：主打**极速推理与高自然度**，还支持「捏新音色」（在左侧「本地音色库」点 + 号打开 VoiceDesign，用中文描述声音特征即可零样本生成全新音色并保存进音色库）。",
                    "两个模型采用单槽位显存管理（10GB 显存流畅跑），切换引擎时会自动释放旧模型显存，状态栏右上角也可以随时点「释放显存」。",
                    "语速倍率：通过滑块调整 0.5x ~ 2.0x（1.0x 为原速），在音色下拉旁点 ▶ 可随时试听参考音。",
                ],
            },
        ],
        "tip": "不想为了一句台词专门建新差分？可以直接在剧本里用行内情绪覆盖：[林晚#fear,seed=7]:那上面有什么东西！{*}",
    },
    {
        "id": "workflow_guide",
        "title": "8. 从跑团记录到成片的完整实战流程",
        "tag": "实战工作流",
        "summary": "跟着这 6 步走，把一份原始 QQ / 海豹骰群聊记录快速做成 1080p 有声 Replay 视频。",
        "sections": [
            {
                "heading": "6 步标准流水线",
                "bullets": [
                    "第 1 步 · 建工程与套模板：点击「文件 -> 新建工程」，再点顶部「模板库」选一套喜欢的风格模板导入（自动把字体、气泡、定位全配好）。",
                    "第 2 步 · 准备立绘与角色：把角色立绘导入媒体库，在「角色配置」里为 KP 和每位调查员绑定立绘、气泡和本地音色。",
                    "第 3 步 · 解析跑团记录：点击左侧 Activity Bar 第三个图标「跑团记录解析」，粘贴或选择 QQ / 海豹骰 .txt/.json 记录。软件会自动：① 括号场外发言转为 # 注释不删除 ② .ra/.rc 骰子命令与骰娘播报自动注释并生成原生 <dice>: 动画 ③ 台词末尾自动加 {*} 待合成标记 ④ 超长句按句号自动拆段。",
                    "第 4 步 · 分镜表精修与预览：在主编辑区切换「分镜表 / RGL 源码」，插入 <background>: 切场、<BGM>: 配乐、调整情绪标签；点击任意一行即可在底部面板实时渲染 1080p 单帧画面核对构图。",
                    "第 5 步 · 离线批量配音与质检：点击「一键合成」生成全部带 {*} 台词的配音 → 点击「音频质检」自动抓出静音、吞字或异常超长的句子 → 对个别不满意的句子改一下情绪或换个 seed 单独重抽。",
                    "第 6 步 · 导出交付：直接点「导出 MP4」出 1080p 成片（自动启用 NVENC 硬件加速）；如果想进 Premiere Pro 加特效剪辑，点「导出 PR」生成 .prproj.xml + PNG 素材文件夹 + .srt 字幕！",
                ],
            },
        ],
        "tip": "遇到报错别慌：底部单帧预览和导出前都会自动做语法检查并告诉你是第几行出了问题，或者直接让右侧 Agent 帮你查错并修复！",
    },
    {
        "id": "rgl_tips",
        "title": "9. RGL 剧本进阶演出技巧",
        "tag": "进阶演出",
        "summary": "掌握多人同框变暗、多音字读音修正、自定义动态转场，让你的 Replay 拥有商业级观感。",
        "sections": [
            {
                "heading": "常用提质小技巧",
                "bullets": [
                    "多人同框突出说话人：在剧本开头加上 <set:secondary_brightness>:60，当 [林晚,沈砚]:台词 多人同框时，没说话的沈砚会自动压暗到 60% 亮度，观众一眼看清谁在说话！",
                    "修正 TTS 多音字或特殊符号：字幕想显示「……？！」，但想让配音读「呃……什么？！」，可以写成 [林晚]:……？！{*呃，什么？！}，星标花括号里的文字只给配音读，不改字幕。",
                    "自然立绘入场动效：在剧本开头设 <set:am_method_default>:<cross=12>，或在某句惊吓台词上加 <cross_shake_left_40=10>，立绘就会在出现瞬间左右震动！",
                    "善用 <wait>: 留白与连句防闪烁：在悬疑反转台词前加一行 <wait>:30（停顿 1 秒），在剧本开头加上 <set:method_protocol>:charactor 可防止同一角色连续发言时立绘/气泡反复触发切换闪烁。",
                ],
            },
        ],
        "tip": "切换到上方「RGL 指令集」标签页，可以查看全部 17 条指令的完整参数表，并一键把模板插入到当前剧本光标处！",
    },
    {
        "id": "agent_shortcuts",
        "title": "10. 内置 Agent 与常用快捷键",
        "tag": "效率加速",
        "summary": "在右侧 Agent 面板用自然语言驱动 17 个本地 MCP 工具，大幅减少手工重复劳动。",
        "sections": [
            {
                "heading": "可以让 Agent 帮你做什么？",
                "bullets": [
                    "情绪与剧本精修：「帮我通读当前剧本，给情绪起伏明显的台词加上 #fear / #angry / #whisper 标签」。",
                    "定向修改选中行：在分镜表勾选几行，直接对 Agent 说「把选中的这几句台词改得更口语化，并重新合成配音」。",
                    "排错与质检：「检查当前剧本有没有语法错误或缺失素材」「跑一遍音频质检，把有问题的句子换个 seed 重抽」。",
                    "配置方法：点击「设置 -> Agent 配置 (LLM)」，填入任意兼容 OpenAI 接口的 Base URL / API Key / Model（支持 DeepSeek、OpenAI、本地 Ollama 等）即可使用。",
                ],
            },
            {
                "heading": "IDE 全局快捷键",
                "bullets": [
                    "Ctrl + S：保存当前正在编辑的剧本、媒体参数、角色配置或设置。",
                    "F5：弹出原版实时播放预览窗口，整段播放当前剧本（含 BGM、音效、配音与所有动效，无需等待导出 MP4）。",
                    "F1：随时打开「操作手册与 RGL 指令集」。",
                    "Ctrl + B：折叠 / 展开左侧边栏。",
                    "Ctrl + J：折叠 / 展开底部 1080p 单帧预览面板。",
                    "Ctrl + ,：快速打开全部设置。",
                ],
            },
        ],
        "tip": "Agent 内置了完整的 17 条 RGL 语法速查表，写出来的脚本严格遵守回声工坊规范，改完后 IDE 会自动刷新视图。",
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
        "description": "支持的参数完整列表（与源码 ScriptParser.py 完全一致）：\n• 时长类（帧数整数）：am_dur_default（立绘切换帧）、bb_dur_default（气泡切换帧）、bg_dur_default（背景切换帧）、tx_dur_default（文本动画帧）、asterisk_pause（句间停顿帧）\n• 效果类：am_method_default、bb_method_default、bg_method_default、tx_method_default（如 <cross=15>、<w2w=2>）\n• 阅读与视觉：speech_speed（无配音时每分钟字数，默认 220）、secondary_alpha（非发言角色透明度 0~100）、secondary_brightness（非发言角色亮度 0~100）\n• 曲线与协议：formula（运动速率函数：linear / quadratic / quadraticR / sigmoid / right / left / sincurve）、inline_method_apply（animation / bubble / both / none）、method_protocol（charactor / subtype / identical / none，用 charactor 可防同角色连句闪切）。",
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
    lines = [
        "【RGL 剧本核心指令速查（严格遵守 rplgen-studio / rplgen-polish 权威规范）】",
        "- 铁律：语法符号（[] <> : , () {} \" ' ;）全部使用英文半角；自然语言区使用中文全角标点；一句一行；背景/BGM/音效名必须严格来自工程 mediadef。",
        "- 润色规范：每条 #备注：【...】 和 [骰子] 独立成行；同角色连句逐行拆分且开头加 <set:method_protocol>:charactor；有差分的角色按情境写 [角色.表情]:；以特定角色为主体的旁白写 [旁白,角色.表情]:。",
    ]
    for cmd in RGL_COMMANDS:
        lines.append(f"- {cmd['name']}: `{cmd['syntax']}`  示例: `{cmd['example'].splitlines()[0]}`")
    return "\n".join(lines)
