#!/usr/bin/env python
# coding: utf-8
"""CLI helper: call local /voice_design endpoint (Qwen3-TTS VoiceDesign) to create a new voice in voices/."""

import argparse
import requests


def main():
    parser = argparse.ArgumentParser(description="用 Qwen3-TTS VoiceDesign 凭空捏造一个新角色音色并存入 voices/")
    parser.add_argument("--id", required=True, help="音色目录ID，例如 uncle_detective")
    parser.add_argument("--name", default="", help="显示名称，例如 沧桑大叔侦探")
    parser.add_argument("--desc", required=True, help="自然语言音色描述，例如：略带沙哑、沉稳的中年男声")
    parser.add_argument(
        "--text",
        default="你好，欢迎来到阿卡姆镇。今晚的雨下得很大，我们最好先找个地方落脚。",
        help="参考干声的朗读文本（8~12秒为佳）",
    )
    parser.add_argument("--engine", default="indextts2", choices=["indextts2", "qwen3"], help="该音色默认合成引擎")
    parser.add_argument("--gender", default="unknown", help="male / female / unknown")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（不满意可换数字抽卡）")
    parser.add_argument("--url", default="http://127.0.0.1:9880", help="本地 TTS 服务地址")
    args = parser.parse_args()

    payload = {
        "voice_id": args.id,
        "name": args.name or args.id,
        "description": args.desc,
        "sample_text": args.text,
        "default_engine": args.engine,
        "gender": args.gender,
        "seed": args.seed,
        "save_to_library": True,
    }
    resp = requests.post(f"{args.url.rstrip('/')}/voice_design", json=payload, timeout=300)
    resp.raise_for_status()
    print("创建成功：", resp.json())


if __name__ == "__main__":
    main()
