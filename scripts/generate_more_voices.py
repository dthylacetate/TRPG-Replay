#!/usr/bin/env python
# coding: utf-8
"""Batch-generate 10 additional TRPG voice presets using Qwen3-TTS VoiceDesign."""

import json
import sys
import time
import urllib.request
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
VOICES_ROOT = REPO_ROOT / "voices"

NEW_VOICES = [
    {
        "voice_id": "kp_female",
        "name": "知性女KP（旁白）",
        "description": "温柔沉静、吐字清晰、带有悬疑叙事张力的知性女声，适合氛围向跑团主持与旁白",
        "instruct": "知性温柔的成年女性旁白声，音色温润清澈，语速平稳舒缓，略带神秘和叙事张力，吐字非常清晰",
        "sample_text": "午夜的钟声刚刚敲过十二下，雨点顺着老宅的窗棂滑落，你们手中的煤油灯忽然微微晃动了一下。",
        "default_engine": "qwen3",
        "tags": ["女", "旁白", "KP", "知性"],
    },
    {
        "voice_id": "man_rough",
        "name": "豪爽硬汉",
        "description": "浑厚粗犷、中气十足的壮汉男声，适合雇佣兵、退伍军人、暴力调查员或警长",
        "instruct": "三十五岁左右的粗犷硬汉男声，声音浑厚低沉、中气十足，带一点豪爽直率的江湖气和力量感",
        "sample_text": "管他门后面藏着什么鬼东西，都给我退后一步，我这就一脚把这破门踹开！",
        "default_engine": "indextts2",
        "tags": ["男", "硬汉", "战斗", "调查员"],
    },
    {
        "voice_id": "boy_sunny",
        "name": "热血少年",
        "description": "清亮有朝气、语速明快的少年男声，适合高中生、实习记者、热血冲动的年轻调查员",
        "instruct": "十八岁左右的阳光热血少年男声，音色清亮干净、充满朝气和活力，语速略快，语气真诚爽朗",
        "sample_text": "太好了！我刚才在档案室里找到了一张十年前的旧地图，咱们现在就出发去看看吧！",
        "default_engine": "qwen3",
        "tags": ["男", "少年", "热血", "调查员"],
    },
    {
        "voice_id": "man_villain",
        "name": "优雅反派",
        "description": "低沉磁性、从容慢条斯理、暗藏压迫感与戏谑的绅士反派，适合邪教徒、贵族或幕后黑手",
        "instruct": "三十多岁优雅而危险的成年男性声音，音色低沉磁性、语速偏慢从容，带着一丝若有若无的戏谑、傲慢与压迫感",
        "sample_text": "真是令人钦佩的好奇心啊，亲爱的调查员。可惜你们推开这扇门的时候，仪式就已经无法停止了。",
        "default_engine": "indextts2",
        "tags": ["男", "反派", "优雅", "NPC"],
    },
    {
        "voice_id": "lady_gentle",
        "name": "温柔大姐姐",
        "description": "温润亲切、充满安抚感的温柔女声，适合医生、心理咨询师、委托人或可靠队友",
        "instruct": "二十八岁左右温柔知性的大姐姐女声，声线柔软温润、亲切自然，带着让人安心的温和笑意",
        "sample_text": "别太紧张，先坐下来喝杯热茶吧。有什么奇怪的线索，我们可以一点一点慢慢梳理。",
        "default_engine": "qwen3",
        "tags": ["女", "温柔", "治愈", "委托人"],
    },
    {
        "voice_id": "girl_shy",
        "name": "怯懦少女",
        "description": "轻柔细弱、略带紧张与犹豫的胆小少女声，适合容易掉San的可怜调查员或受惊目击者",
        "instruct": "年轻胆小的少女声音，声线轻柔偏细，带着一丝紧张、犹豫和小心翼翼的气息感",
        "sample_text": "那、那个……我们真的还要继续往地下室走吗？我总觉得黑暗里好像有人在盯着我们看……",
        "default_engine": "indextts2",
        "tags": ["女", "胆小", "少女", "调查员"],
    },
    {
        "voice_id": "npc_oldwoman",
        "name": "慈祥老奶奶",
        "description": "缓慢沙哑、饱经岁月的老年女声，适合村落老人、宿管阿姨、老修女或神婆",
        "instruct": "七十岁左右的慈祥老年女性声音，嗓音略微苍老沙哑，语速缓慢平和，带着岁月沉淀的温和与一丝沧桑",
        "sample_text": "孩子们啊，天色已经这么晚了，老街尽头那栋老房子可千万别随便靠近，那是很多年前的事了。",
        "default_engine": "qwen3",
        "tags": ["女", "老年", "NPC", "悬疑"],
    },
    {
        "voice_id": "child_eerie",
        "name": "诡异幼童",
        "description": "稚嫩清脆却异常平静空灵的童声，CoC 恐怖模组神级 NPC（幽灵小孩、人偶、怪谈儿童）",
        "instruct": "七八岁小孩的稚嫩清脆童声，但语气异常平静、缓慢而空灵，缺乏情绪起伏，让人隐隐感到诡异和发毛",
        "sample_text": "大哥哥，大姐姐，你们也是来陪我玩捉迷藏的吗？可是刚才躲进衣柜里的那个人，一直没有出来哦。",
        "default_engine": "indextts2",
        "tags": ["童声", "诡异", "恐怖", "NPC"],
    },
    {
        "voice_id": "man_nerd",
        "name": "社恐技术宅",
        "description": "语速偏快、略带拘谨与神经质的年轻男声，适合黑客、图书管理员、怪咖学者或吐槽役",
        "instruct": "二十多岁略带社恐和书卷气的年轻技术宅男声，声线偏清瘦，语速稍快，带着一点拘谨、急促和认真劲儿",
        "sample_text": "等等等等！从物理学和档案编号逻辑上来说这根本不合理啊，除非这份记录是被人刻意伪造的！",
        "default_engine": "qwen3",
        "tags": ["男", "技术宅", "吐槽", "调查员"],
    },
    {
        "voice_id": "dice_ai",
        "name": "冷静AI/骰娘",
        "description": "清脆干练、字正腔圆、带轻微理性播报感的女声，适合骰娘检定播报或科幻模组AI助手",
        "instruct": "清脆干净、字正腔圆的年轻女性播报声，语调平稳冷静、利落干练，略带一丝人工智能助手般的精准理性感",
        "sample_text": "检定指令已确认。正在进行理智检定，目标数值六十五，当前骰点结果已生成，请注意记录状态变化。",
        "default_engine": "qwen3",
        "tags": ["女", "骰娘", "AI", "系统"],
    },
]


def main() -> None:
    server_online = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:9880/health", timeout=2) as r:
            server_online = r.status == 200
    except Exception:
        server_online = False

    print("SERVER_ONLINE:", server_online, flush=True)

    if server_online:
        for v in NEW_VOICES:
            t0 = time.time()
            req = urllib.request.Request(
                "http://127.0.0.1:9880/voice_design",
                data=json.dumps(v).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=300) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            # Ensure tags are preserved in meta.yaml
            meta_path = VOICES_ROOT / v["voice_id"] / "meta.yaml"
            if meta_path.is_file():
                meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
                meta["tags"] = v["tags"]
                meta["description"] = v["description"]
                meta_path.write_text(yaml.safe_dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8")
            print(f"CREATED(HTTP) {v['voice_id']} ({v['name']}) in {time.time() - t0:.1f}s -> {res.get('ref_audio')}", flush=True)
    else:
        sys.path.insert(0, str(REPO_ROOT))
        from tts_server.engine_manager import EngineManager

        em = EngineManager()
        eng = em.get_engine("qwen3_design")
        for v in NEW_VOICES:
            t0 = time.time()
            vdir = VOICES_ROOT / v["voice_id"]
            vdir.mkdir(parents=True, exist_ok=True)
            ref_path = vdir / "ref.wav"
            eng.design(
                text=v["sample_text"],
                instruct=v["instruct"],
                output_path=ref_path,
                seed=42,
            )
            meta = {
                "name": v["name"],
                "description": v["description"],
                "default_engine": v["default_engine"],
                "ref_audio": "ref.wav",
                "ref_text": v["sample_text"],
                "tags": v["tags"],
            }
            (vdir / "meta.yaml").write_text(
                yaml.safe_dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8"
            )
            print(f"CREATED(LOCAL) {v['voice_id']} ({v['name']}) in {time.time() - t0:.1f}s", flush=True)
        em.unload_all()

    print("ALL_10_NEW_VOICES_DONE!", flush=True)


if __name__ == "__main__":
    main()
