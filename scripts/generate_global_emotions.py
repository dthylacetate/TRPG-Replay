#!/usr/bin/env python
# coding: utf-8
"""Generate 7 expressive global emotion reference clips under voices/_emotions_global/.

Used by IndexTTS2 (`emo_audio` in emotions.yaml) for strong emotion disentanglement
across all character voices.
"""

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tts_server.engines.qwen3_engine import Qwen3DesignEngine  # noqa: E402

OUT_DIR = REPO_ROOT / "voices" / "_emotions_global"
OUT_DIR.mkdir(parents=True, exist_ok=True)

EMOTION_SPECS = [
    (
        "happy",
        "青年声音，极其开心、轻快、充满笑意与惊喜，语调上扬活泼。",
        "太好了！居然是大成功！我就知道今天运气一定站在我们这边，快来看看发现了什么好东西！",
        101,
    ),
    (
        "angry",
        "成年声音，极度愤怒、严厉质问、情绪激动爆发，咬字用力、音量提高。",
        "够了！你从一开始就在隐瞒真相，现在大家全都陷入危险了，你还要继续撒谎到什么时候！",
        102,
    ),
    (
        "sad",
        "成年声音，非常低落、悲伤、沉重无力、略带哽咽与叹息，语速偏慢。",
        "我们还是来晚了一步……账簿上的名字，已经全都划掉了，再也没有人能回到这里了。",
        103,
    ),
    (
        "panic",
        "青年声音，极度惊恐、慌张失措、呼吸急促、声音微微发抖，充满恐惧感。",
        "快跑！那东西不是人！门打不开了，它正在往楼梯这边爬过来，别回头，快往里面躲！",
        104,
    ),
    (
        "whisper",
        "轻声压低嗓音的气声耳语，神秘、紧张、小心翼翼，仿佛怕被门外的人听见。",
        "嘘，小声点，别出声……走廊尽头的灯刚才闪了一下，门外面好像站着什么人。",
        105,
    ),
    (
        "sarcastic",
        "青年声音，无奈、调侃、带着明显吐槽与阴阳怪气的戏谑口吻，节奏灵动。",
        "哦，真棒，大晚上的不回家睡觉，非要撬锁钻进一家闹鬼的旧书店，这主意可真是天才极了。",
        106,
    ),
    (
        "serious",
        "沉稳低沉的成年声音，严肃冷峻、克制而有压迫感，像悬疑侦探宣告关键推理。",
        "先别急着下结论。所有的线索都指向同一个日期，这件事背后绝对不是巧合。",
        107,
    ),
]


def main() -> None:
    eng = Qwen3DesignEngine()
    try:
        for key, instruct, text, seed in EMOTION_SPECS:
            out_wav = OUT_DIR / f"{key}.wav"
            print(f"[EmotionGen] Generating {out_wav.name} ...")
            eng.design(
                text=text,
                instruct=instruct,
                output_path=out_wav,
                language="Chinese",
                seed=seed,
            )
            print(f"  -> OK ({out_wav.stat().st_size} bytes)")
    finally:
        eng.unload()
        print("[EmotionGen] Unloaded Qwen3DesignEngine, VRAM released.")


if __name__ == "__main__":
    main()
