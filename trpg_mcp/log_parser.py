#!/usr/bin/env python
# coding: utf-8
"""Dedicated TRPG Raw Log Parser for QQ Chat Exports & SealDice (海豹骰).

Design rules:
1. OOC messages wrapped in brackets (), （）, 【】, [] are COMMENTED OUT (`# [OOC] ...`), never deleted.
2. SealDice commands (`.ra`, `.rc`, `.sc`, `.r`, etc.) are COMMENTED OUT (`# [CMD] ...`), never deleted.
3. SealDice bot replies are parsed into native RplGenLog `<dice>:(label,max,check,face)` animation lines,
   while the original bot text is COMMENTED OUT (`# [DICE] ...`) instead of spoken by TTS.
4. Media placeholders like `[图:https://...]` or `[图片]` are split out as `# [MEDIA] ...` comments.
5. Speaker names are cleaned (stripping HP/SAN/MP suffixes) and merged by user ID when present.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# Header formats:
# 1) QQ export: "希亚(QQ:1707642) 2026/10/31 23:52:12" or "希亚(1707642) 2026-10-31 23:52:12"
RE_QQ_HEADER = re.compile(
    r"^(?P<name>.+?)\s*[\(（<](?P<uid>[^\)）>]+)[\)）>]\s+"
    r"(?P<time>\d{4}[/-]\d{1,2}[/-]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\s*$"
)

# 2) SealDice bracketed log: "[2026-10-31 23:52:12] <希亚>(1707642): 内容" or "[23:52:12] 希亚: 内容"
RE_SEAL_LINE = re.compile(
    r"^\[(?P<time>[^\]]+)\]\s*<?(?P<name>[^<>()（）:：]+?)>?"
    r"(?:[\(（](?P<uid>[^\)）]+)[\)）])?\s*[:：]\s*(?P<content>.*)$"
)

# 3) Simple "角色: 内容" fallback
RE_SIMPLE_LINE = re.compile(r"^(?P<name>[^:：\s]{1,20})\s*[:：]\s*(?P<content>.+)$")

# Media placeholders (QQ NT / legacy)
RE_MEDIA_TAG = re.compile(r"\[(?:图|图片|表情|语音|视频|文件)(?::[^\]]+)?\]")

# SealDice command prefix
RE_DICE_CMD = re.compile(r"^[\.。/!！](?:ra|rc|rd|rh|r|sc|st|ti|li|en|coc|dnd|setcoc|nn|pc|log)\b", re.IGNORECASE)

# SealDice check patterns:
# e.g. "沈砚进行锁匠检定：D100=27/45 成功"
# e.g. "由于...，沈砚的「侦查」检定结果为：1D100=88/60 失败"
# e.g. "沈砚 进行理智检定：1D100=72/60 失败，理智损失 1D4=3"
RE_CHECK_RESULT = re.compile(
    r"(?:(?P<actor>[^\s，,：:「」【】<>]{1,16})\s*(?:进行|的))?"
    r"[「『【]?(?P<skill>[^「」『』【】：:\s，,]{1,18}?)[」』】]?(?:检定|属性检定|技能检定)?\s*"
    r"(?:结果(?:为)?\s*)?[:：]?\s*"
    r"(?:\d*)?[dD](?P<dmax>\d+)\s*=\s*(?P<face>\d+)\s*/\s*(?P<check>\d+)"
    r"(?:\s*(?P<outcome>大成功|大失败|极难成功|困难成功|成功|失败))?"
)

# Standalone dice roll without check target, e.g. "损失理智 1D6=4" or "1D100=53"
RE_PLAIN_ROLL = re.compile(
    r"(?P<label>[^\s，,：:=]{1,12})?\s*(?:\d+)?[dD](?P<dmax>\d+)\s*=\s*(?P<face>\d+)(?!\s*/)"
)

# Status suffixes often attached to QQ group nicknames: "林晚 HP11/12 SAN65", "林晚-侦探"
RE_NICK_STATUS = re.compile(
    r"(?:\s*(?:HP|MP|SAN|San|hp|mp|san|体|理|血|蓝)\s*[:：=]?\s*\d+(?:/\d+)?)+$",
    re.IGNORECASE,
)
RE_NICK_TAG = re.compile(r"^(?:【[^】]+】|\[[^\]]+\])\s*")

BOT_KEYWORDS = ("骰娘", "骰子", "海豹", "sealdice", "dice", "bot", "kokona", "溯洄")


@dataclass
class LogEntry:
    raw_name: str
    user_id: Optional[str]
    timestamp: str
    content: str
    clean_name: str = ""


def _clean_nickname(raw_name: str) -> str:
    name = raw_name.strip()
    name = RE_NICK_TAG.sub("", name)
    name = RE_NICK_STATUS.sub("", name)
    name = name.strip(" -_|/")
    return name or raw_name.strip()


def _is_bot(name: str, content: str) -> bool:
    low = name.lower()
    if any(k in low for k in BOT_KEYWORDS):
        return True
    if RE_CHECK_RESULT.search(content):
        return True
    return False


def _is_ooc_bracketed(text: str) -> bool:
    s = text.strip()
    if len(s) < 2:
        return False
    pairs = [("(", ")"), ("（", "）"), ("【", "】"), ("[", "]")]
    for left, right in pairs:
        if s.startswith(left) and s.endswith(right):
            # Make sure the opening bracket isn't closed before the end (e.g. "(笑) 你好啊")
            depth = 0
            closed_early = False
            for idx, ch in enumerate(s):
                if ch == left:
                    depth += 1
                elif ch == right:
                    depth -= 1
                    if depth == 0 and idx < len(s) - 1:
                        closed_early = True
                        break
            if not closed_early:
                return True
    return False


def _sanitize_dice_label(label: str) -> str:
    # RE_dice parses (content,dicemax,check,face) separated by commas/parens
    cleaned = re.sub(r"[,，()（）<>:\s]+", "", label or "检定")
    return cleaned[:16] or "检定"


def _parse_raw_entries(raw_text: str) -> List[LogEntry]:
    text = raw_text.strip()
    if not text:
        return []

    # Optional SealDice JSON export support
    if text.startswith("{") or text.startswith("["):
        try:
            obj = json.loads(text)
            items = obj.get("items", []) if isinstance(obj, dict) else obj
            if isinstance(items, list) and items and isinstance(items[0], dict):
                entries: List[LogEntry] = []
                for it in items:
                    nm = str(it.get("nickname") or it.get("name") or it.get("sender") or "未知")
                    uid = str(it.get("IMUserId") or it.get("user_id") or it.get("uid") or "") or None
                    ts = str(it.get("time") or "")
                    msg = str(it.get("message") or it.get("content") or "").strip()
                    if msg:
                        entries.append(LogEntry(raw_name=nm, user_id=uid, timestamp=ts, content=msg))
                if entries:
                    return entries
        except Exception:
            pass

    lines = text.splitlines()
    entries: List[LogEntry] = []
    cur: Optional[LogEntry] = None

    for raw_line in lines:
        line = raw_line.rstrip()
        if not line.strip():
            continue

        m_qq = RE_QQ_HEADER.match(line.strip())
        if m_qq:
            if cur is not None and cur.content.strip():
                entries.append(cur)
            cur = LogEntry(
                raw_name=m_qq.group("name").strip(),
                user_id=m_qq.group("uid").strip(),
                timestamp=m_qq.group("time").strip(),
                content="",
            )
            continue

        m_seal = RE_SEAL_LINE.match(line.strip())
        if m_seal:
            if cur is not None and cur.content.strip():
                entries.append(cur)
            cur = LogEntry(
                raw_name=m_seal.group("name").strip(),
                user_id=(m_seal.group("uid") or "").strip() or None,
                timestamp=m_seal.group("time").strip(),
                content=m_seal.group("content").strip(),
            )
            continue

        if cur is not None:
            cur.content = (cur.content + "\n" + line.strip()).strip()
        else:
            m_simple = RE_SIMPLE_LINE.match(line.strip())
            if m_simple:
                entries.append(
                    LogEntry(
                        raw_name=m_simple.group("name").strip(),
                        user_id=None,
                        timestamp="",
                        content=m_simple.group("content").strip(),
                    )
                )

    if cur is not None and cur.content.strip():
        entries.append(cur)

    return entries


def _split_long_dialogue(text: str, max_len: int = 65) -> List[str]:
    text = text.strip()
    if len(text) <= max_len:
        return [text]
    # Split on Chinese sentence-ending punctuation
    parts = re.split(r"(?<=[。！？!?…])", text)
    chunks: List[str] = []
    buf = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if buf and len(buf) + len(p) > max_len:
            chunks.append(buf)
            buf = p
        else:
            buf += p
    if buf:
        chunks.append(buf)
    return chunks or [text]


def _extract_dice_directives(content: str, default_actor: str = "") -> List[Tuple[str, Optional[str]]]:
    """Return list of (`<dice>:(label,max,check,face)`, optional outcome note)."""
    results: List[Tuple[str, Optional[str]]] = []
    used_spans: List[Tuple[int, int]] = []

    for m in RE_CHECK_RESULT.finditer(content):
        used_spans.append(m.span())
        actor = (m.group("actor") or default_actor or "").strip()
        skill = (m.group("skill") or "检定").strip()
        dmax = int(m.group("dmax"))
        face = int(m.group("face"))
        check = int(m.group("check"))
        outcome = (m.group("outcome") or "").strip() or None
        label_raw = f"{actor}·{skill}" if actor and actor not in skill else skill
        label = _sanitize_dice_label(label_raw)
        results.append((f"<dice>:({label},{dmax},{check},{face})", outcome))

    for m in RE_PLAIN_ROLL.finditer(content):
        s, e = m.span()
        if any(not (e <= us or s >= ue) for us, ue in used_spans):
            continue
        dmax = int(m.group("dmax"))
        face = int(m.group("face"))
        lbl = _sanitize_dice_label(m.group("label") or "掷骰")
        results.append((f"<dice>:({lbl},{dmax},NA,{face})", None))

    return results


def parse_trpg_log(
    raw_text: str,
    add_tts_marker: bool = True,
    split_long_lines: bool = True,
    max_line_chars: int = 65,
    speaker_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Parse raw QQ / SealDice TRPG log into clean RplGenLog script text + structured stats."""
    entries = _parse_raw_entries(raw_text)
    overrides = speaker_overrides or {}

    # 1) Normalize & merge speaker names by user_id
    uid_to_canonical: Dict[str, str] = {}
    speaker_stats: Dict[str, Dict[str, Any]] = {}
    for ent in entries:
        cleaned = _clean_nickname(ent.raw_name)
        if ent.user_id and ent.user_id in overrides:
            canonical = overrides[ent.user_id]
        elif cleaned in overrides:
            canonical = overrides[cleaned]
        elif ent.user_id and ent.user_id in uid_to_canonical:
            canonical = uid_to_canonical[ent.user_id]
        else:
            canonical = cleaned
            if ent.user_id:
                uid_to_canonical[ent.user_id] = canonical
        ent.clean_name = canonical
        st = speaker_stats.setdefault(canonical, {"user_ids": set(), "raw_names": set(), "lines": 0})
        if ent.user_id:
            st["user_ids"].add(ent.user_id)
        st["raw_names"].add(ent.raw_name)
        st["lines"] += 1

    # 2) Convert entries to RGL lines
    rgl_lines: List[str] = [
        "# 由 TRPG-Replay 海豹/QQ 跑团日志解析器自动生成",
        "# 说明：括号场外([OOC])、骰子指令([CMD])、骰娘原话([DICE])、媒体标签([MEDIA]) 均已注释保留，未删除。",
        "",
    ]

    counts = {
        "total_entries": len(entries),
        "dialogue_lines": 0,
        "dice_animations": 0,
        "ooc_commented": 0,
        "cmd_commented": 0,
        "dice_text_commented": 0,
        "media_commented": 0,
    }
    last_actor = ""
    suffix = "{*}" if add_tts_marker else ""

    for ent in entries:
        # Process paragraph by paragraph inside a multi-line message
        paragraphs = [p.strip() for p in ent.content.splitlines() if p.strip()]
        is_bot_sender = _is_bot(ent.clean_name, ent.content)

        for para in paragraphs:
            # Extract media tags first
            media_tags = RE_MEDIA_TAG.findall(para)
            for tag in media_tags:
                rgl_lines.append(f"# [MEDIA] {ent.clean_name}: {tag}")
                counts["media_commented"] += 1
            para_clean = RE_MEDIA_TAG.sub("", para).strip()
            if not para_clean:
                continue

            # Rule 1: OOC wrapped in brackets -> comment out, never delete
            if _is_ooc_bracketed(para_clean):
                rgl_lines.append(f"# [OOC] {ent.clean_name}: {para_clean}")
                counts["ooc_commented"] += 1
                continue

            # Rule 2: SealDice command (e.g. .ra 锁匠) -> comment out, never delete
            if RE_DICE_CMD.match(para_clean):
                rgl_lines.append(f"# [CMD] {ent.clean_name}: {para_clean}")
                counts["cmd_commented"] += 1
                last_actor = ent.clean_name
                continue

            # Rule 3: SealDice bot reply -> native <dice> animation + comment out bot text
            if is_bot_sender:
                dice_cmds = _extract_dice_directives(para_clean, default_actor=last_actor)
                for dcmd, outcome in dice_cmds:
                    if outcome in ("大成功", "大失败"):
                        rgl_lines.append(f"# [{outcome}]")
                    rgl_lines.append(dcmd)
                    counts["dice_animations"] += 1
                rgl_lines.append(f"# [DICE] {ent.clean_name}: {para_clean}")
                counts["dice_text_commented"] += 1
                continue

            # Rule 4: Regular RP dialogue
            last_actor = ent.clean_name
            chunks = _split_long_dialogue(para_clean, max_len=max_line_chars) if split_long_lines else [para_clean]
            for ch in chunks:
                rgl_lines.append(f"[{ent.clean_name}]:{ch}{suffix}")
                counts["dialogue_lines"] += 1

    speakers_summary = {
        name: {
            "user_ids": sorted(list(info["user_ids"])),
            "raw_names": sorted(list(info["raw_names"])),
            "lines": info["lines"],
        }
        for name, info in speaker_stats.items()
    }

    return {
        "ok": True,
        "rgl_text": "\n".join(rgl_lines) + "\n",
        "counts": counts,
        "speakers": speakers_summary,
    }
