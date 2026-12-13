#!/usr/bin/env python
# coding: utf-8
"""Million-character RGL benchmark for Rust trpg_core."""

import json
import os
import time
import trpg_core


def generate_million_char_rgl(target_chars: int = 1_050_000) -> str:
    header = [
        "# 百万字级 RGL 性能压测剧本",
        "<set:speech_speed>:600",
        "<set:asterisk_pause>:30",
        "<background>:雾港电车站",
        "<BGM>:雾港夜曲",
    ]
    sample_lines = [
        "[陆沉.normal#serious]:午夜的电车穿过浓雾，站台尽头的钟楼在零点十二分准时敲响了第一声。",
        "[苏青.think#whisper]:你看那块怀表的指针还在倒走，难道整座车站的时间都停在了那场大火之前？{*}",
        "[白鸦.normal#calm]:（翻开泛黄的检定记录本）根据当年的车票存根，最后一班车并没有登记任何乘客。",
        "<dice>:(侦查检定,100,60,27)",
        "<hitpoint>:(陆沉 SAN,65,65,61)",
        "<wait>:15",
        "# [OOC] 陆沉: 等等我喝口水，继续过一个灵感吧",
    ]
    block = "\n".join(sample_lines) + "\n"
    block_chars = len(block)
    repeats = (target_chars // block_chars) + 1
    return "\n".join(header) + "\n" + (block * repeats)


def main():
    info = trpg_core.engine_info()
    print(f"Engine Info: {info}")

    script = generate_million_char_rgl(1_050_000)
    print(f"Generated test script: {len(script):,} chars, {script.count(chr(10)):,} lines")

    t0 = time.perf_counter()
    res_json = trpg_core.analyze_rgl(
        script,
        known_chars=["陆沉", "苏青", "白鸦"],
        known_medias=["雾港电车站", "雾港夜曲"],
    )
    t1 = time.perf_counter()
    analysis = json.loads(res_json)
    print(
        f"[analyze_rgl] total={(t1-t0)*1000:.2f}ms (rust_internal={analysis['compile_ms']}ms) | "
        f"lines={analysis['line_count']:,} | chars={analysis['char_count']:,} | "
        f"dialogs={analysis['dialog_count']:,} | pending_tts={analysis['pending_tts_count']:,} | "
        f"est_duration={analysis['estimated_duration_sec']:.1f}s | errors={analysis['error_count']}"
    )

    t2 = time.perf_counter()
    tl_json = trpg_core.compile_sparse_timeline(script, 30, 600, 30)
    t3 = time.perf_counter()
    tl = json.loads(tl_json)
    print(
        f"[compile_sparse_timeline] total={(t3-t2)*1000:.2f}ms | "
        f"segments={tl['segment_count']:,} | total_frames={tl['total_frames']:,}"
    )

    t4 = time.perf_counter()
    sl_json = trpg_core.get_storyboard_slice(script, 1000, 200, "", "pending_tts", 30)
    t5 = time.perf_counter()
    sl = json.loads(sl_json)
    print(
        f"[get_storyboard_slice] total={(t5-t4)*1000:.2f}ms | "
        f"filtered={sl['filtered_count']:,} | returned={len(sl['rows'])}"
    )

    t6 = time.perf_counter()
    sr_json = trpg_core.search_rgl(script, "怀表的指针", False, False, 100)
    t7 = time.perf_counter()
    sr = json.loads(sr_json)
    print(
        f"[search_rgl] total={(t7-t6)*1000:.2f}ms | total_matches={sr['total_matches']:,} | "
        f"returned={len(sr['matches'])}"
    )

    t8 = time.perf_counter()
    pt_json = trpg_core.scan_pending_tts(script)
    t9 = time.perf_counter()
    pt = json.loads(pt_json)
    print(
        f"[scan_pending_tts] total={(t9-t8)*1000:.2f}ms | total_pending={pt['total_pending']:,}"
    )

    assert analysis["char_count"] >= 1_000_000
    assert analysis["compile_ms"] < 150.0, f"Too slow: {analysis['compile_ms']}ms"
    print("MILLION_CHAR_BENCHMARK_PASSED")


if __name__ == "__main__":
    main()
