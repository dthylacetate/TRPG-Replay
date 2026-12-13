#!/usr/bin/env python
# coding: utf-8
"""Build the built-in 《坏消息 / Bad Tidings》 (~100 dialogue lines) CoC sample project.

Generates:
  sample_project/bad_news/
    - cover.jpg
    - README.md
    - 坏消息_暴风雨前夜.rgpj
    - scripts_rgl/01_暴风雨前夜.rgl
    - media/bg/*.jpg          (4 painted 1920x1080 backgrounds)
    - media/char/*.png        (9 clean RGBA transparent cutouts from generated art)
    - media/ui/*.png          (1 cutout clue prop + 4 bespoke 1937 CoC UI bubbles)
    - media/audio/*.ogg,.wav  (3 loopable BGMs + 5 atmospheric SE tracks)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Dict, List

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"
OUT_DIR = REPO_ROOT / "sample_project" / "bad_news"
MEDIA_DIR = OUT_DIR / "media"
BG_DIR = MEDIA_DIR / "bg"
CHAR_DIR = MEDIA_DIR / "char"
UI_DIR = MEDIA_DIR / "ui"
AUDIO_DIR = MEDIA_DIR / "audio"
SCRIPTS_DIR = OUT_DIR / "scripts_rgl"

BRAIN_DIR = Path(
    r"C:\Users\trinitrotoluene\.gemini\antigravity\brain\0f63792c-d905-47a2-bd9b-a97c396debbe"
)

GENERATED_IMAGES = {
    # 4 Backgrounds
    "bg_coastal_road": BRAIN_DIR / "bad_news_bg_coastal_road_1797172017846.jpg",
    "bg_manor_foyer": BRAIN_DIR / "bad_news_bg_manor_foyer_1797171961582.jpg",
    "bg_bedroom": BRAIN_DIR / "bad_news_bg_bedroom_1797171969661.jpg",
    "bg_study": BRAIN_DIR / "bad_news_bg_study_1797171981359.jpg",
    # 9 Sprites (on #FFFFFF)
    "char_irene_normal": BRAIN_DIR / "bad_news_irene_normal_1797171946616.jpg",
    "char_irene_think": BRAIN_DIR / "bad_news_irene_think_1797172000468.jpg",
    "char_irene_shock": BRAIN_DIR / "bad_news_irene_shock_1797172011280.jpg",
    "char_marcos_normal": BRAIN_DIR / "bad_news_marcos_normal_1797171956233.jpg",
    "char_lucas_normal": BRAIN_DIR / "bad_news_lucas_normal_1797171965931.jpg",
    "char_borges_weak": BRAIN_DIR / "bad_news_borges_weak_1797171947758.jpg",
    "char_borges_frantic": BRAIN_DIR / "bad_news_borges_frantic_1797171986538.jpg",
    "char_marta_stern": BRAIN_DIR / "bad_news_marta_stern_1797171957776.jpg",
    "char_marta_panic": BRAIN_DIR / "bad_news_marta_panic_1797171997686.jpg",
    # 1 Prop (on #FFFFFF)
    "prop_urgent_letter": BRAIN_DIR / "bad_news_prop_letter_1797172060801.jpg",
}


def find_ffmpeg() -> str:
    local_bin = REPO_ROOT / "bin" / "ffmpeg.exe"
    if local_bin.is_file():
        return str(local_bin)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("ffmpeg.exe not found in bin/ or PATH")


def cover_resize(src: Path, dst: Path, size: tuple[int, int], quality: int = 92) -> None:
    with Image.open(src) as im:
        im = im.convert("RGB")
        tw, th = size
        sw, sh = im.size
        scale = max(tw / sw, th / sh)
        nw, nh = int(round(sw * scale)), int(round(sh * scale))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        cropped = resized.crop((left, top, left + tw, top + th))
        dst.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(dst, "JPEG", quality=quality)


def cutout_white_background(src: Path, dst: Path, target_height: int) -> None:
    """Remove border-connected pure/near-white background via RGB floodfill without eating interior whites."""
    with Image.open(src) as im:
        rgba = im.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    rgb = arr[:, :, :3].astype(np.int16)
    h, w, _ = rgb.shape

    min_c = rgb.min(axis=2)
    max_c = rgb.max(axis=2)
    # Candidate white/near-white background pixels (handles minor JPEG compression noise)
    is_near_white = (min_c >= 230) & ((max_c - min_c) <= 20)

    # PIL ImageDraw.floodfill works reliably on 3-channel RGB images (whereas mode='L' can no-op)
    seed_rgb = np.where(
        is_near_white[:, :, None],
        np.array([128, 128, 128], dtype=np.uint8),
        np.array([0, 0, 0], dtype=np.uint8),
    )
    mask_img = Image.fromarray(seed_rgb, mode="RGB")
    px = mask_img.load()
    fill_color = (255, 0, 255)
    for x in range(w):
        if px[x, 0] == (128, 128, 128):
            ImageDraw.floodfill(mask_img, (x, 0), fill_color)
        if px[x, h - 1] == (128, 128, 128):
            ImageDraw.floodfill(mask_img, (x, h - 1), fill_color)
    for y in range(h):
        if px[0, y] == (128, 128, 128):
            ImageDraw.floodfill(mask_img, (0, y), fill_color)
        if px[w - 1, y] == (128, 128, 128):
            ImageDraw.floodfill(mask_img, (w - 1, y), fill_color)

    m = np.array(mask_img, dtype=np.uint8)
    ext_bg = (m[:, :, 0] == 255) & (m[:, :, 1] == 0) & (m[:, :, 2] == 255)

    # Also clear large enclosed pure-white gaps (e.g. space trapped inside bent arm loops)
    # without touching tiny bright highlights or sclera (eye whites).
    cand_holes = (~ext_bg) & (min_c >= 245) & ((max_c - min_c) <= 10)
    hole_ys, hole_xs = np.where(cand_holes)
    if len(hole_ys) >= 120:
        visited = np.zeros((h, w), dtype=bool)
        for sy, sx in zip(hole_ys.tolist(), hole_xs.tolist()):
            if visited[sy, sx]:
                continue
            stack = [(sy, sx)]
            comp = []
            visited[sy, sx] = True
            while stack:
                cy, cx = stack.pop()
                comp.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and cand_holes[ny, nx]:
                        visited[ny, nx] = True
                        stack.append((ny, nx))
            if len(comp) >= 120:
                cys, cxs = zip(*comp)
                ext_bg[np.array(cys), np.array(cxs)] = True

    # Edge-decontamination: soften 1px transition fringe adjacent to external white background
    dilated_bg = np.array(
        Image.fromarray(np.where(ext_bg, 255, 0).astype(np.uint8), mode="L").filter(ImageFilter.MaxFilter(3)),
        dtype=np.uint8,
    ) > 0
    fringe = dilated_bg & (~ext_bg)
    fringe_white = fringe & (min_c >= 205) & ((max_c - min_c) <= 28)

    alpha = np.where(ext_bg, 0, 255).astype(np.uint8)
    alpha[fringe_white] = 96

    # Gentle alpha feather along outer silhouette without blurring solid interior
    alpha_blur = np.array(
        Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.7)),
        dtype=np.uint8,
    )
    alpha = np.where(ext_bg, 0, np.where(dilated_bg, alpha_blur, 255)).astype(np.uint8)
    arr[:, :, 3] = alpha

    # Trim transparent margins cleanly (leaving tiny 6px pad)
    ys, xs = np.where(alpha > 12)
    if len(xs) > 0 and len(ys) > 0:
        x0 = max(0, int(xs.min()) - 6)
        y0 = max(0, int(ys.min()) - 6)
        x1 = min(w, int(xs.max()) + 7)
        y1 = min(h, int(ys.max()) + 7)
        arr = arr[y0:y1, x0:x1]

    out_img = Image.fromarray(arr, mode="RGBA")
    ow, oh = out_img.size
    if target_height > 0 and oh != target_height:
        nw = max(2, int(round(ow * target_height / oh)))
        out_img = out_img.resize((nw, target_height), Image.Resampling.LANCZOS)

    dst.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(dst, "PNG")


def build_ui_bubbles() -> None:
    UI_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Standard 1937 Atlantic Gothic Dialogue Bubble (1680x290)
    w, h = 1680, 290
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    # Main dark navy panel
    dr.rounded_rectangle((12, 34, w - 12, h - 12), radius=14, fill=(14, 21, 34, 224), outline=(176, 146, 92, 230), width=3)
    dr.rounded_rectangle((20, 42, w - 20, h - 20), radius=10, outline=(112, 92, 58, 150), width=1)
    # Top-left nameplate tab
    dr.rounded_rectangle((46, 8, 418, 62), radius=10, fill=(24, 34, 52, 245), outline=(212, 178, 114, 245), width=2)
    im.save(UI_DIR / "bubble_dialog.png", "PNG")

    # 2. Narrator Caption Bubble (1680x250)
    nw, nh = 1680, 250
    nim = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    ndr = ImageDraw.Draw(nim)
    ndr.rounded_rectangle((12, 22, nw - 12, nh - 12), radius=12, fill=(10, 14, 22, 216), outline=(120, 134, 156, 170), width=2)
    ndr.line((44, 62, nw - 44, 62), fill=(160, 142, 102, 130), width=1)
    nim.save(UI_DIR / "bubble_narrator.png", "PNG")

    # 3. Dice Broadcast Banner (1280x145)
    dw, dh = 1280, 145
    dim = Image.new("RGBA", (dw, dh), (0, 0, 0, 0))
    ddr = ImageDraw.Draw(dim)
    ddr.rounded_rectangle((10, 12, dw - 10, dh - 12), radius=14, fill=(24, 19, 16, 232), outline=(214, 170, 94, 245), width=3)
    ddr.rounded_rectangle((18, 20, dw - 18, dh - 20), radius=10, outline=(140, 108, 60, 150), width=1)
    dim.save(UI_DIR / "bubble_dice.png", "PNG")

    # 4. Scene Title Card (860x120)
    tw, th = 860, 120
    tim = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    tdr = ImageDraw.Draw(tim)
    tdr.rounded_rectangle((4, 4, tw - 4, th - 4), radius=10, fill=(12, 18, 30, 214), outline=(188, 156, 98, 220), width=2)
    tdr.rectangle((14, 18, 20, th - 18), fill=(214, 174, 102, 240))
    tim.save(UI_DIR / "bubble_title_bar.png", "PNG")


def _write_wav(path: Path, samples: np.ndarray, sr: int = 44100) -> None:
    clipped = np.clip(samples, -0.95, 0.95)
    pcm = (clipped * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _wav_to_ogg(wav_path: Path, ogg_path: Path, ffmpeg_exe: str) -> None:
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(wav_path),
        "-c:a",
        "libvorbis",
        "-q:a",
        "4",
        str(ogg_path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed converting {wav_path}: {proc.stderr.decode('utf-8', 'replace')}")
    wav_path.unlink(missing_ok=True)


def _pad_tone(freq: float, dur: float, sr: int = 44100) -> np.ndarray:
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    # Seamless loop using harmonic frequencies quantized to cycle length
    f0 = round(freq * dur) / dur
    sig = (
        0.55 * np.sin(2 * np.pi * f0 * t)
        + 0.25 * np.sin(2 * np.pi * 2 * f0 * t + 0.4)
        + 0.12 * np.sin(2 * np.pi * 3 * f0 * t + 1.1)
    )
    return sig


def build_audio_assets() -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = find_ffmpeg()
    sr = 44100
    rng = np.random.default_rng(1937)

    # 1. BGM: Atlantic Clouds (24s seamless minor-key brooding drone + coastal rain)
    dur = 24.0
    n = int(sr * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    chord = (
        0.22 * _pad_tone(73.42, dur, sr)  # D2
        + 0.16 * _pad_tone(110.0, dur, sr)  # A2
        + 0.14 * _pad_tone(174.61, dur, sr)  # F3
        + 0.10 * _pad_tone(220.0, dur, sr)  # A3
    )
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * (1.0 / 8.0) * t)
    noise = rng.normal(0, 0.04, n)
    # Simple 1-pole lowpass rain/surf wash
    surf = np.zeros(n)
    prev = 0.0
    for i in range(n):
        prev = 0.96 * prev + 0.04 * noise[i]
        surf[i] = prev
    mono = 0.45 * chord * swell + 1.8 * surf
    stereo = np.stack([mono, np.roll(mono, 320)], axis=1)
    tmp_wav = AUDIO_DIR / "_tmp_bgm1.wav"
    _write_wav(tmp_wav, stereo, sr)
    _wav_to_ogg(tmp_wav, AUDIO_DIR / "bgm_atlantic_clouds.ogg", ffmpeg_exe)

    # 2. BGM: Sickroom Whisper (24s eerie ticking music-box + hollow drone)
    drone = 0.18 * _pad_tone(65.41, dur, sr) + 0.12 * _pad_tone(155.56, dur, sr)  # C2 + Eb3
    notes = [523.25, 622.25, 587.33, 493.88, 523.25, 392.00, 415.30, 392.00]
    bell_track = np.zeros(n)
    step = int(sr * 1.5)
    for idx in range(int(dur / 1.5)):
        start = idx * step
        nt = np.linspace(0, 1.4, min(int(sr * 1.4), n - start), endpoint=False)
        f = notes[idx % len(notes)]
        env = np.exp(-3.2 * nt) * (1.0 - np.exp(-90.0 * nt))
        bell_track[start : start + len(nt)] += 0.16 * np.sin(2 * np.pi * f * nt) * env
    mono2 = drone + bell_track
    stereo2 = np.stack([mono2, np.roll(mono2, 450)], axis=1)
    tmp_wav2 = AUDIO_DIR / "_tmp_bgm2.wav"
    _write_wav(tmp_wav2, stereo2, sr)
    _wav_to_ogg(tmp_wav2, AUDIO_DIR / "bgm_sickroom_whisper.ogg", ffmpeg_exe)

    # 3. BGM: Storm Surge (24s tense low pulse + wind)
    pulse_env = 0.6 + 0.4 * np.sin(2 * np.pi * 1.5 * t)
    bass = 0.25 * _pad_tone(55.0, dur, sr) * pulse_env + 0.15 * _pad_tone(82.41, dur, sr)
    wind_noise = rng.normal(0, 0.07, n)
    wind = np.zeros(n)
    p = 0.0
    for i in range(n):
        p = 0.94 * p + 0.06 * wind_noise[i]
        wind[i] = p
    mono3 = bass + 1.4 * wind * (0.7 + 0.3 * np.sin(2 * np.pi * (1.0 / 6.0) * t))
    stereo3 = np.stack([mono3, np.roll(mono3, 512)], axis=1)
    tmp_wav3 = AUDIO_DIR / "_tmp_bgm3.wav"
    _write_wav(tmp_wav3, stereo3, sr)
    _wav_to_ogg(tmp_wav3, AUDIO_DIR / "bgm_storm_surge.ogg", ffmpeg_exe)

    # 4. SE: Thunderclap (2.4s)
    nd = int(sr * 2.4)
    tt = np.linspace(0, 2.4, nd, endpoint=False)
    burst = rng.normal(0, 1.0, nd)
    rumble = np.zeros(nd)
    acc = 0.0
    for i in range(nd):
        acc = 0.985 * acc + 0.015 * burst[i]
        rumble[i] = acc
    crack = np.exp(-1.5 * tt) * np.sin(2 * np.pi * 52.0 * tt) * 0.35 + rumble * np.exp(-0.9 * tt) * 2.8
    _write_wav(AUDIO_DIR / "se_thunder.wav", np.stack([crack, np.roll(crack, 240)], axis=1), sr)

    # 5. SE: Oak door knock (3 knocks over 1.2s)
    nk = int(sr * 1.2)
    knock = np.zeros(nk)
    for k_t in (0.08, 0.42, 0.76):
        s0 = int(k_t * sr)
        kt = np.linspace(0, 0.18, int(sr * 0.18), endpoint=False)
        thud = np.exp(-32.0 * kt) * (np.sin(2 * np.pi * 135 * kt) * 0.55 + np.sin(2 * np.pi * 290 * kt) * 0.25)
        knock[s0 : s0 + len(kt)] += thud
    _write_wav(AUDIO_DIR / "se_knock_door.wav", np.stack([knock, knock], axis=1), sr)

    # 6. SE: Dice rattle (0.9s)
    nr = int(sr * 0.9)
    dice = np.zeros(nr)
    for clack_t in (0.04, 0.13, 0.23, 0.34, 0.47, 0.62, 0.74):
        s0 = int(clack_t * sr)
        ct = np.linspace(0, 0.045, int(sr * 0.045), endpoint=False)
        cl = np.exp(-110.0 * ct) * (np.sin(2 * np.pi * 1450 * ct) * 0.35 + rng.normal(0, 0.2, len(ct)))
        dice[s0 : s0 + len(ct)] += cl
    _write_wav(AUDIO_DIR / "se_dice_roll.wav", np.stack([dice, dice], axis=1), sr)

    # 7. SE: Paper rustle (0.8s)
    npap = int(sr * 0.8)
    pt = np.linspace(0, 0.8, npap, endpoint=False)
    env_p = np.sin(np.pi * pt / 0.8) ** 0.7 * 0.22
    raw_p = rng.normal(0, 1.0, npap)
    hp = np.diff(raw_p, prepend=0.0) * env_p
    _write_wav(AUDIO_DIR / "se_paper_rustle.wav", np.stack([hp, np.roll(hp, 120)], axis=1), sr)

    # 8. SE: Ominous heavy knocking from downstairs (1.8s)
    nhk = int(sr * 1.8)
    hknock = np.zeros(nhk)
    for k_t in (0.12, 0.72, 1.32):
        s0 = int(k_t * sr)
        kt = np.linspace(0, 0.32, int(sr * 0.32), endpoint=False)
        thud = np.exp(-18.0 * kt) * (np.sin(2 * np.pi * 78 * kt) * 0.75 + np.sin(2 * np.pi * 155 * kt) * 0.25)
        hknock[s0 : s0 + len(kt)] += thud
    _write_wav(AUDIO_DIR / "se_heavy_knock.wav", np.stack([hknock, np.roll(hknock, 160)], axis=1), sr)


def build_mediadef() -> dict:
    return {
        "0": {"type": "comment", "content": "===== 定位点 Pos ====="},
        "左立绘位": {"type": "Pos", "pos": [140, 195]},
        "中立绘位": {"type": "Pos", "pos": [685, 195]},
        "右立绘位": {"type": "Pos", "pos": [1260, 195]},
        "线索展示位": {"type": "Pos", "pos": [740, 180]},

        "5": {"type": "comment", "content": "===== 字体样式 Text / StrokeText ====="},
        "正文黑体": {
            "type": "Text",
            "fontfile": "./assets/SourceHanSansCN-Regular.otf",
            "fontsize": 38,
            "color": [240, 244, 250, 255],
            "line_limit": 38,
            "label_color": "Lavender",
        },
        "旁白正文体": {
            "type": "Text",
            "fontfile": "./assets/SourceHanSerifSC-Heavy.otf",
            "fontsize": 35,
            "color": [224, 228, 236, 255],
            "line_limit": 39,
            "label_color": "Lavender",
        },
        "人名金边体": {
            "type": "StrokeText",
            "fontfile": "./assets/SourceHanSerifSC-Heavy.otf",
            "fontsize": 40,
            "color": [248, 224, 166, 255],
            "line_limit": 12,
            "edge_color": [20, 16, 12, 255],
            "edge_width": 2,
            "projection": "SE",
            "label_color": "Lavender",
        },
        "骰子播报体": {
            "type": "StrokeText",
            "fontfile": "./assets/SourceHanSansCN-Regular.otf",
            "fontsize": 36,
            "color": [255, 226, 138, 255],
            "line_limit": 33,
            "edge_color": [18, 12, 8, 255],
            "edge_width": 2,
            "projection": "C",
            "label_color": "Mango",
        },
        "标题白体": {
            "type": "StrokeText",
            "fontfile": "./assets/SourceHanSerifSC-Heavy.otf",
            "fontsize": 36,
            "color": [255, 255, 255, 255],
            "line_limit": 24,
            "edge_color": [10, 14, 22, 255],
            "edge_width": 2,
            "projection": "C",
            "label_color": "Lavender",
        },
        "时间副标题": {
            "type": "Text",
            "fontfile": "./assets/SourceHanSansCN-Regular.otf",
            "fontsize": 24,
            "color": [228, 196, 132, 255],
            "line_limit": 32,
            "label_color": "Lavender",
        },

        "12": {"type": "comment", "content": "===== 气泡与标题条 Bubble ====="},
        "标准AVG气泡": {
            "type": "Bubble",
            "filepath": "@/media/ui/bubble_dialog.png",
            "scale": 1.0,
            "Main_Text": "$正文黑体",
            "Header_Text": "$人名金边体",
            "pos": [120, 765],
            "mt_pos": [54, 86],
            "mt_rotate": 0,
            "ht_pos": [68, 10],
            "ht_rotate": 0,
            "ht_target": "Name",
            "align": "left",
            "vertical_align": "top",
            "head_align": "left",
            "line_distance": 1.45,
            "line_num_est": 4,
            "label_color": "Iris",
        },
        "旁白气泡": {
            "type": "Bubble",
            "filepath": "@/media/ui/bubble_narrator.png",
            "scale": 1.0,
            "Main_Text": "$旁白正文体",
            "Header_Text": "$时间副标题",
            "pos": [120, 795],
            "mt_pos": [54, 78],
            "mt_rotate": 0,
            "ht_pos": [54, 26],
            "ht_rotate": 0,
            "ht_target": "Name",
            "align": "left",
            "vertical_align": "top",
            "head_align": "left",
            "line_distance": 1.45,
            "line_num_est": 3,
            "label_color": "Iris",
        },
        "骰子播报条": {
            "type": "Bubble",
            "filepath": "@/media/ui/bubble_dice.png",
            "scale": 1.0,
            "Main_Text": "$骰子播报体",
            "Header_Text": "$时间副标题",
            "pos": [320, 420],
            "mt_pos": [46, 52],
            "mt_rotate": 0,
            "ht_pos": [34, 16],
            "ht_rotate": 0,
            "ht_target": "Name",
            "align": "center",
            "vertical_align": "center",
            "head_align": "left",
            "line_distance": 1.25,
            "line_num_est": 1,
            "label_color": "Mango",
        },
        "场景标题条": {
            "type": "Bubble",
            "filepath": "@/media/ui/bubble_title_bar.png",
            "scale": 1.0,
            "Main_Text": "$标题白体",
            "Header_Text": "$时间副标题",
            "pos": [44, 34],
            "mt_pos": [34, 48],
            "mt_rotate": 0,
            "ht_pos": [34, 14],
            "ht_rotate": 0,
            "ht_target": "Name",
            "align": "left",
            "vertical_align": "top",
            "head_align": "left",
            "line_distance": 1.2,
            "line_num_est": 2,
            "label_color": "Tan",
        },

        "17": {"type": "comment", "content": "===== 角色立绘与线索道具 Animation ====="},
        "艾琳_正常": {"type": "Animation", "filepath": "@/media/char/char_irene_normal.png", "scale": 1.0, "pos": "$左立绘位", "tick": 1, "loop": True, "label_color": "Rose"},
        "艾琳_思考": {"type": "Animation", "filepath": "@/media/char/char_irene_think.png", "scale": 1.0, "pos": "$左立绘位", "tick": 1, "loop": True, "label_color": "Rose"},
        "艾琳_惊讶": {"type": "Animation", "filepath": "@/media/char/char_irene_shock.png", "scale": 1.0, "pos": "$左立绘位", "tick": 1, "loop": True, "label_color": "Rose"},
        "马科斯_正常": {"type": "Animation", "filepath": "@/media/char/char_marcos_normal.png", "scale": 1.0, "pos": "$中立绘位", "tick": 1, "loop": True, "label_color": "Blue"},
        "卢卡斯_正常": {"type": "Animation", "filepath": "@/media/char/char_lucas_normal.png", "scale": 1.0, "pos": "$右立绘位", "tick": 1, "loop": True, "label_color": "Forest"},
        "博尔赫斯_虚弱": {"type": "Animation", "filepath": "@/media/char/char_borges_weak.png", "scale": 1.0, "pos": "$右立绘位", "tick": 1, "loop": True, "label_color": "Purple"},
        "博尔赫斯_狂乱": {"type": "Animation", "filepath": "@/media/char/char_borges_frantic.png", "scale": 1.0, "pos": "$右立绘位", "tick": 1, "loop": True, "label_color": "Purple"},
        "老管家_拘谨": {"type": "Animation", "filepath": "@/media/char/char_marta_stern.png", "scale": 1.0, "pos": "$右立绘位", "tick": 1, "loop": True, "label_color": "Tan"},
        "老管家_惊慌": {"type": "Animation", "filepath": "@/media/char/char_marta_panic.png", "scale": 1.0, "pos": "$右立绘位", "tick": 1, "loop": True, "label_color": "Tan"},
        "教授急信特写": {"type": "Animation", "filepath": "@/media/ui/prop_urgent_letter.png", "scale": 1.0, "pos": "$线索展示位", "tick": 1, "loop": True, "label_color": "Mango"},

        "28": {"type": "comment", "content": "===== 场景背景 Background ====="},
        "海岸悬崖公路": {"type": "Background", "filepath": "@/media/bg/bg_coastal_road.jpg", "scale": 1.0, "pos": [0, 0], "label_color": "Caribbean"},
        "庄园门厅": {"type": "Background", "filepath": "@/media/bg/bg_manor_foyer.jpg", "scale": 1.0, "pos": [0, 0], "label_color": "Caribbean"},
        "教授卧室": {"type": "Background", "filepath": "@/media/bg/bg_bedroom.jpg", "scale": 1.0, "pos": [0, 0], "label_color": "Caribbean"},
        "海洋学书房": {"type": "Background", "filepath": "@/media/bg/bg_study.jpg", "scale": 1.0, "pos": [0, 0], "label_color": "Caribbean"},

        "33": {"type": "comment", "content": "===== 音乐与音效 BGM / Audio ====="},
        "大西洋乌云BGM": {"type": "BGM", "filepath": "@/media/audio/bgm_atlantic_clouds.ogg", "volume": 38, "loop": True, "label_color": "Forest"},
        "病榻低语BGM": {"type": "BGM", "filepath": "@/media/audio/bgm_sickroom_whisper.ogg", "volume": 36, "loop": True, "label_color": "Forest"},
        "风暴压境BGM": {"type": "BGM", "filepath": "@/media/audio/bgm_storm_surge.ogg", "volume": 40, "loop": True, "label_color": "Forest"},
        "音效_雷声": {"type": "Audio", "filepath": "@/media/audio/se_thunder.wav", "volume": 85, "label_color": "Yellow"},
        "音效_敲门": {"type": "Audio", "filepath": "@/media/audio/se_knock_door.wav", "volume": 85, "label_color": "Yellow"},
        "音效_掷骰": {"type": "Audio", "filepath": "@/media/audio/se_dice_roll.wav", "volume": 85, "label_color": "Yellow"},
        "音效_纸张": {"type": "Audio", "filepath": "@/media/audio/se_paper_rustle.wav", "volume": 80, "label_color": "Yellow"},
        "音效_重敲门": {"type": "Audio", "filepath": "@/media/audio/se_heavy_knock.wav", "volume": 90, "label_color": "Yellow"},
    }


def build_chartab() -> dict:
    return {
        "旁白.default": {
            "Name": "旁白",
            "Subtype": "default",
            "Animation": "NA",
            "Bubble": "旁白气泡",
            "Voice": "Local::indextts2:kp_calm:neutral",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        "骰子.default": {
            "Name": "骰子",
            "Subtype": "default",
            "Animation": "NA",
            "Bubble": "骰子播报条",
            "Voice": "NA",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        # 艾琳（有 正常/思考/惊讶 三套实绘表情差分）
        "艾琳.default": {
            "Name": "艾琳",
            "Subtype": "default",
            "Animation": "艾琳_正常",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:lady_cool:neutral",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        "艾琳.正常": {
            "Name": "艾琳",
            "Subtype": "正常",
            "Animation": "艾琳_正常",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:lady_cool:neutral",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        "艾琳.思考": {
            "Name": "艾琳",
            "Subtype": "思考",
            "Animation": "艾琳_思考",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:lady_cool:neutral",
            "SpeechRate": -20,
            "PitchRate": 0,
        },
        "艾琳.惊讶": {
            "Name": "艾琳",
            "Subtype": "惊讶",
            "Animation": "艾琳_惊讶",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:lady_cool:surprise",
            "SpeechRate": 30,
            "PitchRate": 0,
        },
        # 马科斯（单套立绘，保持裸名 [马科斯] 并搭配行内 #情绪 TTS 标记）
        "马科斯.default": {
            "Name": "马科斯",
            "Subtype": "default",
            "Animation": "马科斯_正常",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:detective_uncle:neutral",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        # 卢卡斯（单套立绘，保持裸名 [卢卡斯] 并搭配行内 #情绪 TTS 标记）
        "卢卡斯.default": {
            "Name": "卢卡斯",
            "Subtype": "default",
            "Animation": "卢卡斯_正常",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:youth_scholar:neutral",
            "SpeechRate": 0,
            "PitchRate": 0,
        },
        # 博尔赫斯教授（有 虚弱/狂乱 两套实绘表情差分）
        "博尔赫斯教授.default": {
            "Name": "博尔赫斯教授",
            "Subtype": "default",
            "Animation": "博尔赫斯_虚弱",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldman:sad",
            "SpeechRate": -40,
            "PitchRate": 0,
        },
        "博尔赫斯教授.虚弱": {
            "Name": "博尔赫斯教授",
            "Subtype": "虚弱",
            "Animation": "博尔赫斯_虚弱",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldman:sad",
            "SpeechRate": -40,
            "PitchRate": 0,
        },
        "博尔赫斯教授.狂乱": {
            "Name": "博尔赫斯教授",
            "Subtype": "狂乱",
            "Animation": "博尔赫斯_狂乱",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldman:fear",
            "SpeechRate": 20,
            "PitchRate": 0,
        },
        # 老管家（有 拘谨/惊慌 两套实绘表情差分）
        "老管家.default": {
            "Name": "老管家",
            "Subtype": "default",
            "Animation": "老管家_拘谨",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldwoman:neutral",
            "SpeechRate": -20,
            "PitchRate": 0,
        },
        "老管家.拘谨": {
            "Name": "老管家",
            "Subtype": "拘谨",
            "Animation": "老管家_拘谨",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldwoman:neutral",
            "SpeechRate": -20,
            "PitchRate": 0,
        },
        "老管家.惊慌": {
            "Name": "老管家",
            "Subtype": "惊慌",
            "Animation": "老管家_惊慌",
            "Bubble": "标准AVG气泡",
            "Voice": "Local::indextts2:npc_oldwoman:fear",
            "SpeechRate": 25,
            "PitchRate": 0,
        },
    }


def build_script_lines() -> List[str]:
    """Build ~100 dialogue/narration lines strictly adhering to rplgen-studio + rplgen-polish specs."""
    lines = [
        "# ============================================================",
        "# 内置示例剧本：CoC 7版模组《坏消息 / Bad Tidings》开场篇（约100句对白）",
        "# 背景参考：1937年秋，葡萄牙沿海村庄圣克里斯托旺的崖顶庄园与博尔赫斯教授急信",
        "# 所需媒体清单：背景（海岸悬崖公路/庄园门厅/教授卧室/海洋学书房）、BGM（大西洋乌云BGM/病榻低语BGM/风暴压境BGM）、音效（音效_雷声/音效_敲门/音效_掷骰/音效_纸张/音效_重敲门）",
        "# 角色差分清单：艾琳（正常/思考/惊讶）、博尔赫斯教授（虚弱/狂乱）、老管家（拘谨/惊慌）；马科斯与卢卡斯保持单立绘裸名配行内#情绪",
        "# ============================================================",
        "<set:tx_method_default>:<w2w=2>",
        "<set:speech_speed>:600",
        "<set:asterisk_pause>:30",
        "<set:secondary_alpha>:100",
        "<set:secondary_brightness>:45",
        "<set:inline_method_apply>:animation",
        "<set:method_protocol>:charactor",
        "<set:am_method_default>:<cross=12>",
        "",
        "#备注：【序幕：大西洋海岸悬崖公路，切海岸背景与乌云BGM】",
        "<background><black=30>:海岸悬崖公路",
        "<BGM>:大西洋乌云BGM",
        '<bubble><cross=15>:场景标题条("1937年秋 / 葡萄牙圣克里斯托旺海岸","序幕 暴风雨前夜",<all=0>)',
        "[旁白]:一九三七年深秋，战争的阴云已经笼罩欧罗巴上空，大西洋沿岸的海风也带着刺骨的寒意。{*}",
        "[旁白]:连日未散的铅灰色积雨云压在里斯本以北的崖壁上，把整片海域衬得像一块随时会坠落的铁板。{*}",
        "[旁白]:老爷车的前灯劈开越来越密的冷雨，顺着泥泞起伏的海岸石子路一路盘旋向上。{*}",
        "[旁白,卢卡斯]:坐在副驾驶上的卢卡斯推了推圆框眼镜，第十次低头确认怀里那封被海风熏得微潮的急信。{*}",
        "#备注：【常驻图层展示关键道具：教授急信特写】",
        "<animation><cross=15>:教授急信特写",
        "[卢卡斯]:这封信是三天前从圣克里斯托旺寄出的，邮戳几乎都被海水泡花了一半。{音效_纸张}{*}",
        "[卢卡斯#sad]:而且你们看落款，博尔赫斯教授平时写信工整得像印刷体，这次却连姓氏都划断了。{*}",
        "[旁白,艾琳.思考]:后座的艾琳摘下玳瑁眼镜，把提包里的医疗听诊器往里压实了些，眉头一直没有松开。{*}",
        "[艾琳.思考]:信里甚至没提具体症状，只说当地医生全都束手无策，催我们务必在涨潮前赶到。{*}",
        "[艾琳.正常]:但教授不是那种会为了普通风寒动用紧急联络暗号的人。{*}",
        "[艾琳.思考]:去年他在医学院做讲座时身子骨还很硬朗，总不至于几天之内就卧床不起。{*}",
        "[卢卡斯#sad]:可他寄信那天正好赶上里斯本港发布异常低气压警报，谁也不知道海边这两天发生了什么。{*}",
        "[旁白,马科斯]:开车的马科斯单手扶着方向盘，嘴角咬着半截熄灭的烟卷，目光扫过漆黑的海湾。{*}",
        "[马科斯]:最古怪的是末尾那句警告，不要相信村里的医生，也不要在日落之后独自靠近海岸线。{*}",
        "[马科斯#serious]:我在报社跑了十年社会版，从没见过学者写求救信会用上躲避眼线一样的措辞。{*}",
        "[卢卡斯]:会不会是因为最近葡西边境的风声太紧，教授担心被人盯上呢？{*}",
        "[马科斯]:要是政局敏感，他写封普通电报让我们回母校碰头就好，何必把人专程叫到海边来。{*}",
        "<animation>:NA",
        "[旁白]:仿佛为了印证他的话，悬崖前方的乌云深处忽然滚过一道闷雷，海浪砸在礁石上溅起白沫。{音效_雷声}{*}",
        "[卢卡斯#fear]:前面就是圣克里斯托旺角了，山顶那座亮着一点黄灯的石头房子，应该就是教授的宅邸吧？{*}",
        "[艾琳.惊讶]:等等，整座宅子只有二楼一扇窗户亮着光，底下村落里的渔灯居然全熄了。{*}",
        "[旁白,卢卡斯]:卢卡斯凑近起雾的车窗往下望去，半山腰那些原本该晾着渔网的木棚黑洞洞一片，连一条狗吠都听不见。{*}",
        "[卢卡斯#sad]:这才刚过傍晚七点，圣克里斯托旺村的渔民平时不会睡得这么早。{*}",
        "[马科斯]:先别多想，雨势马上就要封路了，趁轮胎还没陷进泥沟前冲上坡去。{*}",
        "[旁白,艾琳.正常]:艾琳点了点头，抓紧扶手，车灯终于照亮了宅邸外爬满盐霜的石砌门廊。{*}",
        "<wait>:20",
        "",
        "#备注：【第一幕：进入崖顶庄园门厅】",
        "<background><black=24>:庄园门厅",
        '<bubble><cross=15>:场景标题条("圣克里斯托旺庄园 / 一楼门厅","第一幕 崖顶孤宅",<all=0>)',
        "[旁白]:三人顶着狂风跑进门廊，沉重的橡木大门上挂着一把锈蚀严重的老式黄铜门环。{*}",
        "[马科斯]:有人吗？我们是博尔赫斯教授从里斯本请来的客人！{音效_敲门}{*}",
        "[旁白]:门内静了足有十来秒，才响起缓慢拖沓的脚步声，随后铁闩沉重地滑开一条缝隙。{*}",
        "#备注：【老管家出场，神情拘谨防备】",
        "[老管家.拘谨]:深夜冒昧造访，请问几位先生小姐有什么贵干？{*}",
        "[艾琳.正常]:你好，我是艾琳医生，这两位是教授在大学时的学生与旧友。{*}",
        "[艾琳.正常]:我们收到教授的亲笔急信，连夜驱车赶来为他诊病。{*}",
        "[旁白,老管家.拘谨]:老管家的目光逐一扫过三人淋湿的外套，握着门把的指节却没有丝毫放松。{*}",
        "[老管家.拘谨]:实在抱歉，老爷这几天病情反复，大夫叮嘱过谁都不能上去打扰休息。{*}",
        "[老管家.拘谨]:几位不如先回镇上的旅馆歇脚，等明早雨停了我再替各位通传。{*}",
        "[卢卡斯]:可外面这场暴风雨把山路都快冲垮了，教授信上也亲自指名要我们今晚务必见到他。{*}",
        "[老管家.拘谨]:庄园里既没有空余客房，老爷也不太认得旧人了，留在这里只会添乱。{*}",
        "[旁白,马科斯]:马科斯没有立刻接话，只是看似随意地踩进门槛半步，借着壁灯打量门厅地面。{*}",
        "[骰子,马科斯]<cross=10>:【马科斯进行心理学检定：D100=31/60 成功】<all=0>{NA;*0.9}{音效_掷骰}",
        "[马科斯]:等等，大妈，这间门厅的棋盘石砖上，怎么积着一摊刚滴落不久的混浊海水？{*}",
        "[马科斯#serious]:而且您虽然嘴上让我们去镇里住，手指却一直在发抖，刚才还往楼梯上方偷瞥了两眼。{*}",
        "[旁白,艾琳.思考]:顺着马科斯的视线望过去，艾琳也注意到门内伞架旁摆着一双沾满黑泥与碎海草的高筒水靴。{*}",
        "[老管家.惊慌]:那……那是风把窗缝吹松了，雨水顺着窗台渗进来的，跟老爷没有关系！{*}",
        "[卢卡斯]:可外面连石阶都没有湿透到那种程度，更何况刚才我们从村口一路上来，连半盏亮灯的屋子都没看见。{*}",
        "[艾琳.思考]:玛尔塔女士，请让我们见教授一面。如果真是急症拖过今晚，后果谁都担不起。{*}",
        "[旁白,老管家.惊慌]:楼梯二楼忽然传出一声含糊沙哑的低咳，老管家的脸色瞬间刷白，嘴唇抿紧了好一会儿。{*}",
        "[老管家.惊慌#whisper]:既然你们执意要上去……那就跟紧我，千万别随意推开别的房间门。{*}",
        "[马科斯]:先说清楚，二楼还有谁住在宅子里？当地那位医生现在还在吗？{*}",
        "[老管家.惊慌]:大夫天黑前就回镇上了，可二楼东侧的资料室锁了三天，连我都不准进去打扫。{*}",
        "[旁白]:众人沿着狭窄的红木扶梯拾级而上，木板在脚下发出干涩的呻吟，空气中浮着一股浓郁的海腥气。{*}",
        "[艾琳.思考]:奇怪的不是潮气，而是这股气味里混着浓重的石炭酸，还有说不上来的苦杏仁与海藻腐味。{*}",
        "[卢卡斯#fear]:壁龛里的蜡烛火苗全往同一个方向歪着，门厅下方的风口明明已经关严了啊。{*}",
        "[马科斯]:都留点神，记住老太婆刚才没敢正眼看的，除了卧室还有二楼最里面的那间屋子。{*}",
        "[旁白,艾琳.正常]:众人走到走廊尽头的雕花房门前，里面隐约透出一线微弱摇曳的烛火。{*}",
        "<wait>:15",
        "",
        "#备注：【第二幕：教授卧室，切换病榻低语BGM与卧室背景】",
        "<BGM>:病榻低语BGM",
        "<background><black=24>:教授卧室",
        '<bubble><cross=15>:场景标题条("庄园二楼 / 博尔赫斯教授卧室","第二幕 不可名状的病症",<all=0>)',
        "[旁白]:卧室厚重的天鹅绒窗帘拉了一半，壁炉早已熄灭，床头银托盘上凌乱地摆着十几个琥珀色药瓶。{*}",
        "[旁白,博尔赫斯教授.虚弱]:博尔赫斯教授裹着深色毛呢披肩半倚在雕花四柱床上，昔日清癯儒雅的学者如今瘦得只剩一把骨头。{*}",
        "[艾琳.惊讶]:教授……您的面色怎么苍白成这样？{*}",
        "[博尔赫斯教授.虚弱]:艾琳……马科斯……卢卡斯，你们终究还是赶在雷暴合拢前来了。{*}",
        "[卢卡斯#sad]:导师，究竟发生什么事了？信里为什么说不能相信当地的医生？{*}",
        "[艾琳.思考]:先别急着开口说话，教授，请允许我为您检查一下脉搏和体温。{*}",
        "#备注：【执行艾琳医学检定：原版动画骰子】",
        "<dice>:(艾琳 医学检定,100,75,18)",
        "[旁白,艾琳.思考]:艾琳掀开毯子一角，戴上听诊器仔细听诊，又借着床头烛光察看教授冰冷发灰的颈侧。{*}",
        "[艾琳.思考]:体温低得异常，脉搏一分钟不到四十下，听诊器里却没有寻常肺部积液或心脏衰竭的杂音。{*}",
        "[艾琳.惊讶#fear]:不对……您锁骨下方这片皮肤为什么发硬发凉，还浮着一层擦不掉的细碎盐霜？{*}",
        "[旁白,马科斯]:马科斯端起银托盘里的药瓶闻了闻，里面装的根本不是什么退烧镇痛剂，而是混着不知名草渣的浓咸苦水。{*}",
        "[艾琳.思考]:等等，床头柜抽屉没锁严，里面还塞着两张被海水洇湿的海关气象电报。{*}",
        "[卢卡斯]:上面写着「圣克里斯托旺渔港连续三天退潮低于海图基准线」，连潮汐表都紊乱了？{*}",
        "[马科斯#angry]:老太婆！你们找来的那位本地大夫，到底在给教授灌什么鬼东西？{*}",
        "[老管家.惊慌]:我不知道啊！镇长派来的人每天黄昏送一次药，说如果不按时喝下去，潮声就不会放过这座宅子！{*}",
        "[卢卡斯]:什么叫潮声不会放过这座宅子？玛尔塔女士，镇长和医生平时都对您说了什么？{*}",
        "[老管家.惊慌#sad]:他们说前阵子退潮时海里露出了不该碰的东西，凡是被它点过名的人，都得乖乖喝药安分守己。{*}",
        "[博尔赫斯教授.虚弱]:别责怪玛尔塔，她也是在用自己的笨法子拖延时间。{*}",
        "[博尔赫斯教授.狂乱#fear,seed=19]:可拖不住了！那根本不是病，是从海底漫上来的某种变化！{*}",
        "[卢卡斯#fear]:导师，您冷静一点，先靠回枕头上！{*}",
        "<hitpoint>:(卢卡斯 SAN,65,65,62)",
        "[旁白,博尔赫斯教授.狂乱]:教授猛地攥住卢卡斯的手腕，冰冷的指腹力道大得吓人，浑浊的瞳孔死死盯着雨夜窗外。{*}",
        "[博尔赫斯教授.狂乱#whisper]:三天前，村里的渔船在礁盘外捞起了一块刻着六边形星纹的湿润玄武岩。{*}",
        "[博尔赫斯教授.狂乱]:从那天夜里起，只要海雾顺着悬崖漫进窗户，整座村子就能听见水下传来沉闷的钟响。{*}",
        "[艾琳.思考]:幻听和感觉异常也可能是重金属或海岸藻毒引起的，我们先查看他写的笔记。{*}",
        "[旁白,博尔赫斯教授.虚弱]:教授颤抖着指向矮桌上的铜制浑天仪与一叠被海水浸皱的皮革笔记本，声音忽然低了下去。{*}",
        "[博尔赫斯教授.虚弱]:村里人害怕教廷、害怕海岸警备队，更害怕海底下那些睁开眼睛的东西找上岸来。{*}",
        "[博尔赫斯教授.虚弱]:不，真相全都锁在隔壁书房那本航海日记与测绘草图里。{*}",
        "[博尔赫斯教授.虚弱#sad]:记住，今天午夜大潮到达顶点之前，千万不要让任何人把那份手稿带出宅邸！{*}",
        "[旁白,博尔赫斯教授.虚弱]:说完这句，博尔赫斯教授仿佛耗尽了全部气力，呼吸急促地跌回枕席，陷入半昏迷状态。{*}",
        "[艾琳.正常]:我先替他注射一支强心安神针剂，卢卡斯和马科斯，你们现在立刻跟我去隔壁书房核对线索。{*}",
        "[老管家.拘谨#whisper]:我守在床边照顾老爷，门从里面替你们插上，听到三短两长的敲门声再开。{*}",
        "<wait>:15",
        "",
        "#备注：【第三幕：海洋学书房，切换风暴压境BGM，揭开风暴孤岛与尾随者危机】",
        "<BGM>:风暴压境BGM",
        "<background><black=24>:海洋学书房",
        '<bubble><cross=15>:场景标题条("庄园二楼 / 博尔赫斯书房","第三幕 断绝退路的坏消息",<all=0>)',
        "[旁白]:三人推开书房厚木门，绿色玻璃台灯孤零零亮在宽大的胡桃木书桌一角，照出满墙泛黄的大西洋海图。{*}",
        "[旁白]:整面落地玻璃阳台门外雷电交加，海浪几乎要沿着崖壁拍上二楼露台，狂风撞得门框吱嘎作响。{*}",
        "[卢卡斯]:你们快看桌面上，手稿果然被人翻乱过，旁边还有一只摔裂的六分仪！{*}",
        "[马科斯]:别动台灯底下的泥印！有人刚从阳台上闯进来过，脚印从玻璃门一直踩到书桌前。{*}",
        "[艾琳.思考]:奇怪，可刚才我们在门厅问路时，老管家明明一直守在楼下啊。{*}",
        "[旁白,马科斯]:马科斯蹲下身掏出火柴盒凑近地板比量，借着台灯绿光仔细核对每一枚泥脚印的深浅与弧度。{*}",
        "[马科斯#serious]:来的人只停在书桌前翻了不到两分钟，而且离开时顺手把阳台玻璃门从外面带严了。{*}",
        "#备注：【进行线索检定：卢卡斯图书馆使用 + 马科斯侦查】",
        "<dice>:(卢卡斯 图书馆使用,100,70,22)",
        "[骰子,马科斯]<cross=10>:【马科斯进行侦查检定：D100=44/65 成功】<all=0>{NA;*0.9}{音效_掷骰}",
        "[卢卡斯]:这本航海志夹层里缺了最后三页！剩下的记录写着「一九三七年十月十四日，海底钟声指向圣克里斯托旺暗礁」。{音效_纸张}{*}",
        "[卢卡斯#sad]:而且墙上这几张海图还用红铅笔圈出了一连串潮汐时刻，今晚正好是年内罕见的特大朔望潮！{*}",
        "[马科斯#serious]:而我检查过落地门锁舌了，门栓根本没有被外力撬坏，脚印却比正常男人军靴还要宽出一寸。{*}",
        "[艾琳.惊讶]:快听，那是什么声音？{*}",
        "[旁白]:众人屏住呼吸，暴风雨的呼啸间隙里，楼下突然响起沉重缓慢、却绝非一人发出的咚咚撞门声。{音效_重敲门}{*}",
        "[老管家.惊慌]:先生！小姐！快把书房的门顶死，千万别开灯靠近窗边！{*}",
        "[旁白,老管家.惊慌]:老管家提着灯跌跌撞撞冲进书房，花白发髻几乎散落，双手死死抓着门框喘不过气。{*}",
        "[马科斯]:冷静点，楼下到底是谁在撞门？难道是刚才那群送假药的人？{*}",
        "[老管家.惊慌#fear]:是……是前几天失踪在礁石湾里的那几艘渔船水手！他们披着湿透的油布雨衣站在院子铁门外头！{*}",
        "[旁白,卢卡斯]:卢卡斯耳膜一阵发紧，风声之外果然夹着一丝低沉闷响，仿佛海底真有人正在一下一下敲动铜钟。{*}",
        "[马科斯#serious]:不可能，礁石湾沉船的事我出发前刚看过报社简讯，船上七个人明明早已全员失踪。{*}",
        "[卢卡斯#fear]:什么？我们赶紧顺着后坡公路开车撤回里斯本报警！{*}",
        "[艾琳.惊讶]:糟了，我刚才经过楼梯窗台的时候往悬崖外看了一眼。{*}",
        "[艾琳.惊讶#fear]:进村的那段海岸土坡已经彻底塌进大西洋里了，电话线也早在半小时前就被狂风扯断！{*}",
        "[旁白]:书桌上的台灯随着电流骤然闪烁了两下，玻璃窗外一道刺目闪电映亮了院墙下缓缓逼近的黑影轮廓。{音效_雷声}{*}",
        "[马科斯#angry]:退路断了，求救信也已经到了咱们手里，今晚看来是躲不过这场风暴了。{*}",
        "[艾琳.正常]:那就先把这扇窗闩死，检查好医药箱和手电。我们要弄清楚教授究竟在这片海域撞见了什么。{*}",
        "[旁白,艾琳.正常]:艾琳冷静地扣紧医疗箱铜扣，回身望向并肩而立的两位同伴。{*}",
        "[卢卡斯]:如果真是那些本该沉在海底的渔船找上了岸，教授缺的那三页航海志一定就藏在庄园某处。{*}",
        "[旁白]:暴雨彻夜拍打着孤立无援的崖顶庄园，而真正的坏消息，此刻才在午夜钟声敲响前正式拉开序幕。{*}",
        '<bubble>:NA',
        "<wait>:30",
        "#备注：【示例剧本第一幕开场演示结束，可通过一键合成体验全本地离线配音】",
    ]
    return lines


def main() -> int:
    print("[bad_news] Verifying source generated images...")
    for key, path in GENERATED_IMAGES.items():
        if not path.is_file():
            raise FileNotFoundError(f"Missing generated artwork for {key}: {path}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    BG_DIR.mkdir(parents=True, exist_ok=True)
    CHAR_DIR.mkdir(parents=True, exist_ok=True)
    UI_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    print("[bad_news] Processing 4 backgrounds (1920x1080) + cover.jpg (960x540)...")
    cover_resize(GENERATED_IMAGES["bg_coastal_road"], BG_DIR / "bg_coastal_road.jpg", (1920, 1080))
    cover_resize(GENERATED_IMAGES["bg_coastal_road"], OUT_DIR / "cover.jpg", (960, 540), quality=90)
    cover_resize(GENERATED_IMAGES["bg_manor_foyer"], BG_DIR / "bg_manor_foyer.jpg", (1920, 1080))
    cover_resize(GENERATED_IMAGES["bg_bedroom"], BG_DIR / "bg_bedroom.jpg", (1920, 1080))
    cover_resize(GENERATED_IMAGES["bg_study"], BG_DIR / "bg_study.jpg", (1920, 1080))

    print("[bad_news] Cutting out transparent RGBA character sprites (height=760px) & prop (height=440px)...")
    for key in (
        "char_irene_normal",
        "char_irene_think",
        "char_irene_shock",
        "char_marcos_normal",
        "char_lucas_normal",
        "char_borges_weak",
        "char_borges_frantic",
        "char_marta_stern",
        "char_marta_panic",
    ):
        cutout_white_background(GENERATED_IMAGES[key], CHAR_DIR / f"{key}.png", 760)
    cutout_white_background(GENERATED_IMAGES["prop_urgent_letter"], UI_DIR / "prop_urgent_letter.png", 440)

    print("[bad_news] Drawing 1937 Atlantic Gothic UI bubbles...")
    build_ui_bubbles()

    print("[bad_news] Synthesizing atmospheric BGMs and sound effects...")
    build_audio_assets()

    print("[bad_news] Parsing RGL script & assembling .rgpj project...")
    sys.path.insert(0, str(REPLAY_APP_DIR))
    orig_cwd = os.getcwd()
    os.chdir(str(REPLAY_APP_DIR))
    try:
        from core.ScriptParser import CharTable, MediaDef, RplGenLog
        from core.FilePaths import Filepath

        Filepath.Mediapath = str(OUT_DIR).replace("\\", "/")

        mediadef_dict = build_mediadef()
        chartab_dict = build_chartab()
        script_lines_tts = build_script_lines()
        script_lines_preview = [ln.replace("{*}", "") for ln in script_lines_tts]

        script_text_preview = "\n".join(script_lines_preview) + "\n"
        script_text_tts = "\n".join(script_lines_tts) + "\n"

        # Validate with RplGenLog parser & full execution
        medef_obj = MediaDef(dict_input=mediadef_dict)
        chartab_obj = CharTable(dict_input=chartab_dict)
        rgl_preview = RplGenLog(string_input=script_text_preview)
        rgl_tts = RplGenLog(string_input=script_text_tts)

        proj_struct = {
            "config": {
                "Name": "坏消息_暴风雨前夜",
                "Cover": "@/cover.jpg",
                "Width": 1920,
                "Height": 1080,
                "frame_rate": 30,
                "Zorder": ["BG2", "BG1", "Am3", "Am2", "Am1", "AmS", "Bb", "BbS"],
            },
            "mediadef": medef_obj.struct,
            "chartab": chartab_obj.struct,
            "logfile": {
                "01_暴风雨前夜_直接预览": rgl_preview.struct,
                "02_暴风雨前夜_待配音版": rgl_tts.struct,
            },
        }

        rgpj_path = OUT_DIR / "坏消息_暴风雨前夜.rgpj"
        rgpj_path.write_text(json.dumps(proj_struct, ensure_ascii=False, indent=4), encoding="utf-8")

        stale_rgl = SCRIPTS_DIR / "01_暴风雨前夜.rgl"
        if stale_rgl.exists():
            stale_rgl.unlink()

        (SCRIPTS_DIR / "01_暴风雨前夜_直接预览.rgl").write_text(rgl_preview.export(), encoding="utf-8")
        (SCRIPTS_DIR / "02_暴风雨前夜_待配音版.rgl").write_text(rgl_tts.export(), encoding="utf-8")

        readme_text = """# 《坏消息 · 暴风雨前夜》内置示例工程

改编自 Call of Cthulhu 7e 经典短篇模组《坏消息 / Bad Tidings》开场部分（1937 年秋，葡萄牙圣克里斯托旺海岸悬崖庄园）。

## 剧本说明（双版本）
1. **`01_暴风雨前夜_直接预览`**：已移除 `{*}` 占位符，保留全部 `{se_...}` 音效与 `#情绪` 标记，无需合成语音即可直接单帧预览、实时播放与导出 1080p 视频。
2. **`02_暴风雨前夜_待配音版`**：完整保留 `{*}` 待配音标记，启用本地 TTS 服务后可一键体验按角色与行内 `#情绪` 批量语音合成与抽卡重抽。

## 工程亮点
- **约 100 句完整对白与旁白**：严格遵循 `rplgen-studio` 与 `rplgen-polish` 技能包规范编写（标准全局设置块、独立 `#备注`、情景表情差分、主体关联 `[旁白,角色.表情]`、播报与 `<dice>` 双轨骰子）。
- **全套自定义视觉与音效素材**：4 张 1080p 氛围场景背景、9 张透明立绘（含多套表情差分）、急信特写道具、3 首循环氛围 BGM 与 5 组音效。
"""
        (OUT_DIR / "README.md").write_text(readme_text, encoding="utf-8")

        dlg_count = sum(1 for ln in script_lines_tts if ln.startswith("["))
        print(f"[bad_news] Saved project: {rgpj_path}")
        print(f"[bad_news] Scripts: 01_暴风雨前夜_直接预览 & 02_暴风雨前夜_待配音版 | Lines={len(script_lines_tts)}, dialogue/narration/dice_banner lines={dlg_count}")
    finally:
        os.chdir(orig_cwd)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
