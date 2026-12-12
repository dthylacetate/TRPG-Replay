#!/usr/bin/env python
# coding: utf-8
"""Batch-generate 6 diverse TRPG/CoC voice presets into voices/ using Qwen3-TTS VoiceDesign."""

import time
import requests

BASE = "http://127.0.0.1:9880"

PRESETS = [
    {
        "voice_id": "kp_calm",
        "name": "沉稳KP（旁白）",
        "description": "沉稳低沉、吐字清晰、略带悬疑感的中年男声，适合克苏鲁跑团KP旁白。",
        "sample_text": "阿卡姆镇的雨从傍晚一直下到深夜，古老的钟楼传来沉闷的敲击声，街道上空无一人。",
        "default_engine": "qwen3",
        "gender": "male",
        "tags": ["kp", "旁白", "沉稳", "悬疑"],
        "seed": 101,
    },
    {
        "voice_id": "detective_uncle",
        "name": "沧桑侦探",
        "description": "略带沙哑、冷静老练、语速沉稳的35岁男性声音，像经验丰富的私家侦探。",
        "sample_text": "别急着下结论，先看看门锁有没有被撬过的痕迹，这屋子里刚才绝对来过别人。",
        "default_engine": "qwen3",
        "gender": "male",
        "tags": ["调查员", "侦探", "大叔", "冷静"],
        "seed": 102,
    },
    {
        "voice_id": "youth_scholar",
        "name": "斯文青年",
        "description": "温和斯文、清朗自然的24岁年轻男声，像大学研究生或年轻医生。",
        "sample_text": "这本手稿里的拉丁文拼写很奇怪，似乎是在刻意隐瞒某种仪式的具体日期。",
        "default_engine": "qwen3",
        "gender": "male",
        "tags": ["调查员", "学者", "青年", "温和"],
        "seed": 103,
    },
    {
        "voice_id": "girl_lively",
        "name": "元气少女",
        "description": "清脆活泼、语调明快、充满好奇心的20岁年轻女声，适合活泼调查员或吐槽役。",
        "sample_text": "哇，不是吧，咱们才刚进村十分钟就触发理智检定，这剧本也太刺激了一点！",
        "default_engine": "qwen3",
        "gender": "female",
        "tags": ["调查员", "少女", "活泼", "吐槽"],
        "seed": 104,
    },
    {
        "voice_id": "lady_cool",
        "name": "清冷御姐",
        "description": "冷静知性、音色清澈低润、从容不迫的28岁御姐女声，适合神秘学教授或贵族女士。",
        "sample_text": "如果你还想活着离开这座庄园，最好现在就把那枚银质徽章放回原处。",
        "default_engine": "qwen3",
        "gender": "female",
        "tags": ["调查员", "御姐", "清冷", "知性"],
        "seed": 105,
    },
    {
        "voice_id": "npc_oldman",
        "name": "诡秘老人",
        "description": "苍老低哑、语速偏慢、带着神秘气息的老年男声，适合守墓人或旅馆老老板。",
        "sample_text": "外乡人啊，天黑之后千万别往黑松林里看，那里的雾气会记住你们的名字。",
        "default_engine": "qwen3",
        "gender": "male",
        "tags": ["npc", "老人", "神秘", "低哑"],
        "seed": 106,
    },
]


def main():
    health = requests.get(f"{BASE}/health", timeout=10).json()
    print("HEALTH:", health)

    for p in PRESETS:
        t0 = time.time()
        payload = {**p, "save_to_library": True}
        print(f"Designing {p['voice_id']} ({p['name']})...", flush=True)
        resp = requests.post(f"{BASE}/voice_design", json=payload, timeout=1200)
        if resp.status_code != 200:
            print("FAILED:", p["voice_id"], resp.status_code, resp.text)
            raise SystemExit(1)
        data = resp.json()
        print(f"CREATED {p['voice_id']} in {time.time() - t0:.1f}s -> {data['voice']['ref_audio']}", flush=True)

    print("ALL_6_VOICES_DESIGNED_OK")


if __name__ == "__main__":
    main()
