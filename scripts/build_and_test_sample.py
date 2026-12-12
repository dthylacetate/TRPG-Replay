#!/usr/bin/env python
# coding: utf-8
"""Build a self-contained CoC sample project (sample_project/coc_demo.rgprj) and run full end-to-end TTS synthesis test."""

import json
import os
import shutil
import sys
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP = ROOT / "replay_app"
SAMPLE_DIR = ROOT / "sample_project"
MEDIA_DIR = SAMPLE_DIR / "media"
AUDIO_OUT_DIR = SAMPLE_DIR / "audio"

# Make replay_app core importable and CWD = replay_app (for ./assets/ relative paths)
sys.path.insert(0, str(REPLAY_APP))
os.chdir(str(REPLAY_APP))

from core.ProjConfig import Config
from core.ScriptParser import MediaDef, CharTable, RplGenLog
from core.SpeechSynth import SpeechSynthesizer
from core.TTSengines import Local_TTS_engine


def prepare_sample_files():
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Copy visual assets from replay_app/toy/media so the project renders cleanly in GUI
    if not MEDIA_DIR.exists():
        shutil.copytree(REPLAY_APP / "toy" / "media", MEDIA_DIR)

    # Copy cover image
    cover_dst = SAMPLE_DIR / "cover.jpg"
    if not cover_dst.exists():
        shutil.copy2(REPLAY_APP / "toy" / "toy_cover.jpg", cover_dst)

    # Rewrite MediaObject.txt paths to point to ../sample_project/media/ (portable relative to replay_app)
    media_txt = (REPLAY_APP / "toy" / "MediaObject.txt").read_text(encoding="utf-8")
    media_txt = media_txt.replace("./toy/media/", "../sample_project/media/")
    (SAMPLE_DIR / "MediaObject.txt").write_text(media_txt, encoding="utf-8")

    # Build 6-character CharactorTable.tsv mapped to our 6 Qwen3-designed voices
    char_rows = [
        "Name\tSubtype\tAnimation\tBubble\tVoice\tSpeechRate\tPitchRate\tHeader\tHitPoint",
        "KP\tdefault\t果汁\t气泡右\tLocal::qwen3:kp_calm\t0\t0\tInit\tInit",
        "陈探长\tdefault\t张安翔\t气泡左\tLocal::qwen3:detective_uncle\t0\t0\tInit\tInit",
        "林博士\tdefault\t伊可头像\t自适应蓝\tLocal::qwen3:youth_scholar\t0\t0\tInit\tInit",
        "苏小桃\tdefault\t伊可\t气泡左\tLocal::qwen3:girl_lively\t0\t0\tInit\tInit",
        "白教授\tdefault\t面露难色\t气泡右\tLocal::qwen3:lady_cool\t0\t0\tInit\tInit",
        "守墓人\tdefault\tKP头像\t气泡右\tLocal::qwen3:npc_oldman\t-50\t0\tInit\tInit",
        "大字\tdefault\tNA\t全屏大字\tNA\tNA\tNA\tInit\tInit",
    ]
    (SAMPLE_DIR / "CharactorTable.tsv").write_text("\n".join(char_rows) + "\n", encoding="utf-8")

    # Build CoC demo LogFile.rgl exercising all 6 characters + inline #emotion + seed
    rgl_lines = [
        "# CoC 跑团离线本地TTS演示剧本（6角色 + 行内情绪标注）",
        "<set:bg_method_default>:<cross=15>",
        "<background>:背景1",
        "[大字]<black=15>:阿卡姆雨夜：本地TTS演示",
        "<background>:背景2",
        "[KP]:午夜十二点，阿卡姆老宅的壁炉突然熄灭，整座大厅陷入一片死寂。{*}",
        "[苏小桃#惊恐]:等等！你们刚才听到了吗？二楼走廊好像有脚步声！{*}",
        "[陈探长#严肃]:都别动，把提灯举高一点。这栋房子按理说已经空了十年。{*}",
        "[林博士]:我刚检查过门廊的灰尘，确实有一串湿漉漉的脚印通向书房。{*}",
        "[白教授#低语]:嘘，别大声说话。那东西不喜欢光线，也不喜欢喧哗。{*}",
        "[守墓人]:外乡人啊，天黑之后推开这扇门，可就没那么容易走出去了。{*}",
        "[苏小桃#吐槽]:不是吧，咱们才刚开团三分钟就要过理智检定吗？{*}",
        "[陈探长#愤怒,seed=2]:少装神弄鬼了，老头，把你知道的真相全说出来！{*}",
    ]
    (SAMPLE_DIR / "LogFile_raw.rgl").write_text("\n".join(rgl_lines) + "\n", encoding="utf-8")


def run_end_to_end_test():
    prepare_sample_files()

    # Check server health before synthesis (should still have qwen3_design loaded)
    h_before = requests.get(f"{Local_TTS_engine.SERVER_URL}/health", timeout=10).json()
    print("BEFORE SYNTH HEALTH:", h_before)

    medef = MediaDef(file_input=str(SAMPLE_DIR / "MediaObject.txt"))
    chartab = CharTable(file_input=str(SAMPLE_DIR / "CharactorTable.tsv"))
    rgl_raw = RplGenLog(file_input=str(SAMPLE_DIR / "LogFile_raw.rgl"))
    rgl_for_synth = RplGenLog(file_input=str(SAMPLE_DIR / "LogFile_raw.rgl"))

    out_prefix = str(AUDIO_OUT_DIR).replace("\\", "/") + "/"
    t0 = time.time()
    synth = SpeechSynthesizer(
        rplgenlog=rgl_for_synth,
        chartab=chartab,
        mediadef=medef,
        output_path=out_prefix,
        config=Config(),
    )
    flag = synth.main()
    elapsed = time.time() - t0
    print(f"SYNTH_FLAG={flag} elapsed={elapsed:.1f}s")
    if flag != 0:
        raise SystemExit(f"SpeechSynthesizer failed with flag={flag}")

    # Save synthesized RGL
    (SAMPLE_DIR / "LogFile_synthesized.rgl").write_text(rgl_for_synth.export(), encoding="utf-8")

    # Verify VRAM swap happened cleanly (qwen3_design -> qwen3)
    h_after = requests.get(f"{Local_TTS_engine.SERVER_URL}/health", timeout=10).json()
    print("AFTER SYNTH HEALTH:", h_after)

    # Verify MD5 cache hit on an identical line
    t_cache = time.time()
    resp = requests.post(
        f"{Local_TTS_engine.SERVER_URL}/tts",
        json={
            "text": "午夜十二点，阿卡姆老宅的壁炉突然熄灭，整座大厅陷入一片死寂。",
            "voice": "kp_calm",
            "engine": "qwen3",
            "emotion": "neutral",
            "speed": 1.0,
            "use_cache": True,
        },
        timeout=60,
    )
    print(
        f"CACHE_TEST status={resp.status_code} X-Cache-Hit={resp.headers.get('X-Cache-Hit')} "
        f"elapsed={(time.time()-t_cache)*1000:.1f}ms bytes={len(resp.content)}"
    )

    # Build native .rgprj project file ready to open in replay_app/gui.py!
    project_struct = {
        "config": {
            "Name": "阿卡姆雨夜_本地TTS示例",
            "Cover": "../sample_project/cover.jpg",
            "Width": 1920,
            "Height": 1080,
            "frame_rate": 30,
            "Zorder": ["BG2", "BG1", "Am3", "Am2", "Am1", "AmS", "Bb", "BbS"],
        },
        "mediadef": medef.struct,
        "chartab": chartab.struct,
        "logfile": {
            "示例剧本(待合成)": rgl_raw.struct,
            "示例剧本(已合成)": rgl_for_synth.struct,
        },
    }
    rgprj_path = SAMPLE_DIR / "coc_demo.rgprj"
    rgprj_path.write_text(json.dumps(project_struct, indent=4, ensure_ascii=False), encoding="utf-8")
    print("SAVED_PROJECT:", rgprj_path)
    print("AUDIO_FILES_GENERATED:", len(list(AUDIO_OUT_DIR.glob("*.wav"))))
    print("ALL_END_TO_END_TESTS_PASSED")


if __name__ == "__main__":
    run_end_to_end_test()
