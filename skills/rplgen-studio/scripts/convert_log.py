#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""convert_log.py — 原始聊天记录 / 跑团 log → 回声工坊剧本（[角色]:内容）转换器

典型用法:
  python convert_log.py 原始log.txt --map "折流=kp折流,pc001=彰穗" --merge --header -o 第一期.rgl
  python convert_log.py log.txt --format qq --keep-dice -o 第一期.rgl
  python convert_log.py log.txt --drop-regex "场外|闲聊" -o 第一期.rgl

只依赖标准库；输出 UTF-8（无 BOM）。统计信息输出到 stderr，剧本输出到 stdout 或 -o 文件。
"""
import argparse
import re
import sys

# ---------- 正则 ----------

# QQ 导出消息头：【头衔】昵称2024/8/5 1:50:56 / 昵称 2024-08-05 01:50:56 / 昵称 1:50:56
QQ_HEADER = re.compile(
    r'^\s*(?:【[^】]*】)?\s*(?P<nick>.+?)\s*'
    r'(?:20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}(?:\s*[星期周][一二三四五六日天])?\s*'
    r'|\d{4}-\d{2}-\d{2}\s*)?'
    r'(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s*$'
)
# 独立时间戳行
STAMP_ONLY = re.compile(
    r'^\s*(?:20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*)?'
    r'\d{1,2}:\d{2}(?::\d{2})?\s*(?:[APap][Mm])?\s*$'
)
# 昵称: 内容 / 昵称：内容（昵称不含空格、长度≤20、无剧本语法符号）
NICK_COLON = re.compile(r'^(?P<nick>[^:\s：\[\]{}<>#]{1,20})\s*[：:]\s*(?P<rest>.*)$')
# 骰娘指令 / 掷骰行
DICE_CMD = re.compile(
    r'^\s*[\.。]\s*(r|rd|ra|rc|ri|st|sc|en|ti|li|ob|set|bot|help|nn|coc|dnd|dx)\b',
    re.I,
)
DICE_HINT = re.compile(r'(1[dD]100|\d*d\d+|掷骰|骰娘|骰子结果|检定结果)')

CJK_TAIL = re.compile(r'[\u4e00-\u9fff，。！？…：；、"』」）]$')
CJK_HEAD = re.compile(r'^[\u4e00-\u9fff，。！？…：；、"『「（]')

PRESET_HEADER = (
    '<set:tx_method_default>:<w2w=2>\n'
    '<set:speech_speed>:600\n'
    '<set:asterisk_pause>:30\n'
)


def join_text(a: str, b: str) -> str:
    """按中英文语境拼接两段文本（中文直接连，英文单词间补空格）。"""
    if not a:
        return b
    if not b:
        return a
    if CJK_TAIL.search(a) or CJK_HEAD.match(b):
        return a + b
    if a.endswith((' ', '\t')) or b.startswith((' ', '\t')):
        return a + b
    return a + ' ' + b


def sanitize_name(name: str) -> str:
    """角色名不能含空格；去掉首尾空白与内部空格。"""
    return re.sub(r'\s+', '', name.strip())


def looks_like_dice(line: str) -> bool:
    return bool(DICE_CMD.match(line) or DICE_HINT.search(line))


def detect_format(text: str, fmt: str) -> str:
    """auto 时全局统计特征行数，判定按 qq 还是 nick 规则解析。"""
    if fmt != 'auto':
        return fmt
    qq_hits = sum(1 for ln in text.splitlines() if QQ_HEADER.match(ln))
    nick_hits = sum(
        1 for ln in text.splitlines()
        if (m := NICK_COLON.match(ln)) and m.group('rest').strip()
    )
    if qq_hits >= max(2, nick_hits):
        return 'qq'
    if nick_hits >= 2:
        return 'nick'
    return 'qq'


def parse_lines(text: str, fmt: str):
    """解析为 [(speaker, content), ...]；speaker=None 表示注释行。"""
    messages = []
    cur_nick, cur_text = None, ''

    def flush():
        nonlocal cur_nick, cur_text
        if cur_nick is not None and cur_text.strip():
            messages.append((cur_nick, cur_text.strip()))
        cur_nick, cur_text = None, ''

    mode = detect_format(text, fmt)
    for raw in text.splitlines():
        line = raw.rstrip('\u3000 \t')
        if not line.strip():
            continue  # 空行
        if line.lstrip().startswith('#'):
            flush()
            messages.append((None, line.strip()))  # 注释原样保留
            continue

        if mode == 'qq':
            header = QQ_HEADER.match(line)
            if header:
                flush()
                cur_nick, cur_text = header.group('nick').strip(), ''
            elif STAMP_ONLY.match(line):
                continue  # 独立时间戳行：跳过，当前发言人继续
            else:
                cur_text = join_text(cur_text, line.strip())
        else:  # nick 格式：每行"昵称: 内容"为新消息；空内容则作为后续行的头
            nickcol = NICK_COLON.match(line)
            if nickcol and nickcol.group('rest').strip():
                flush()
                cur_nick, cur_text = nickcol.group('nick').strip(), nickcol.group('rest').strip()
                flush()
            elif nickcol:
                flush()
                cur_nick, cur_text = nickcol.group('nick').strip(), ''
            else:
                cur_text = join_text(cur_text, line.strip())
    flush()
    return messages


def main() -> int:
    ap = argparse.ArgumentParser(description='原始聊天记录 → 回声工坊剧本转换器')
    ap.add_argument('input', help='输入的 txt / log 文件')
    ap.add_argument('-o', '--output', help='输出文件（缺省打印到 stdout）')
    ap.add_argument('--format', choices=['auto', 'qq', 'nick'], default='auto',
                    help='输入格式：auto 自动识别 / qq QQ导出(头衔+昵称+时间戳) / nick 昵称: 内容')
    ap.add_argument('--map', dest='mapping', default='',
                    help='昵称→角色名映射，逗号分隔，如 "折流=kp折流,pc001=彰穗"')
    ap.add_argument('--merge', action='store_true', help='合并同一角色连续发言')
    ap.add_argument('--header', action='store_true',
                    help='剧本开头追加逐字效果+语速 preset（三行 set）')
    ap.add_argument('--keep-dice', action='store_true',
                    help='保留骰娘/掷骰行（转为 [骰子]:… 行）；缺省丢弃')
    ap.add_argument('--drop-regex', default='', help='丢弃匹配该正则的发言行（如 "场外|闲聊"）')
    args = ap.parse_args()

    # 读取输入（UTF-8 优先，回退 GBK）
    data = None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with open(args.input, 'r', encoding=enc) as f:
                data = f.read()
            break
        except UnicodeDecodeError:
            continue
    if data is None:
        print('错误：无法识别输入文件编码', file=sys.stderr)
        return 1

    mapping = {}
    for pair in args.mapping.split(','):
        pair = pair.strip()
        if pair and '=' in pair:
            k, v = pair.split('=', 1)
            mapping[k.strip()] = sanitize_name(v)

    drop_re = re.compile(args.drop_regex) if args.drop_regex else None

    messages = parse_lines(data, args.format)

    out_lines, dropped, dropped_re, dice_kept = [], 0, 0, 0
    counts = {}
    last_role = None
    for speaker, content in messages:
        if speaker is None:  # 注释
            out_lines.append(content)
            last_role = None
            continue
        role = mapping.get(speaker, sanitize_name(speaker) or speaker)
        if drop_re and drop_re.search(content):
            dropped_re += 1
            continue
        if looks_like_dice(content) and role not in mapping:
            # 未映射且像骰娘行
            if args.keep_dice:
                role = '骰子'
                dice_kept += 1
            else:
                dropped += 1
                continue
        if any(ch in role for ch in '[]{}'):
            print(f'警告：角色名含剧本保留符号，已跳过：{role}', file=sys.stderr)
            dropped += 1
            continue
        counts[(speaker, role)] = counts.get((speaker, role), 0) + 1

        if args.merge and last_role == role and out_lines and out_lines[-1].startswith('['):
            prev = out_lines[-1]
            idx = prev.find(']:')
            out_lines[-1] = prev[: idx + 2] + join_text(prev[idx + 2:], content)
        else:
            out_lines.append(f'[{role}]:{content}')
        last_role = role

    body = '\n\n'.join(out_lines) if out_lines else ''
    result = (PRESET_HEADER if args.header else '') + body + '\n'

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(result)
        dest = args.output
    else:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stdout.write(result)
        dest = 'stdout'

    # 统计（stderr）
    print(f'已写出 {len(out_lines)} 行剧本 → {dest}', file=sys.stderr)
    if dropped:
        print(f'丢弃疑似骰娘/指令行 {dropped} 行（--keep-dice 可保留）', file=sys.stderr)
    if dropped_re:
        print(f'按 --drop-regex 丢弃 {dropped_re} 行', file=sys.stderr)
    if dice_kept:
        print(f'掷骰行已转为 [骰子]: {dice_kept} 行', file=sys.stderr)
    unmapped = sorted({n for (n, r), c in counts.items() if n not in mapping})
    if unmapped:
        print('以下昵称未在 --map 中映射，已按昵称原名使用，请核对：', file=sys.stderr)
        for n in unmapped:
            total = sum(c for (nick, _), c in counts.items() if nick == n)
            role = next(r for (nick, r) in counts if nick == n)
            print(f'  {n} → [{role}]（{total} 句）', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
