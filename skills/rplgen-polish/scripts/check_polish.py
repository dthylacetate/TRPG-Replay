#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_polish.py — 回声工坊剧本润色结果自检

用法:
  python check_polish.py 润色结果.txt
  cat 结果.txt | python check_polish.py

检查级别: ERROR（必须修）/ WARN（需逐条判断）/ HINT（建议）。
退出码: 有 ERROR 时为 1，否则 0。
只做结构性检查；病句、的地得等语义问题仍需人工/AI 判断。
"""
import re
import sys

# 只读区内部不允许出现的全角符号
FULLWIDTH = set('：；，。！？…—·《》（）【】“”‘’、')

ROLE_LINE = re.compile(r'^\[(?P<tag>[^\[\]]*)\]:(?P<rest>.*)$')
EFFECT_TOKEN = re.compile(r'<[^<>]*>')
SFX_TOKEN = re.compile(r'\{[^{}]*\}')
COMMENT_HEAD = re.compile(r'^\s*#')
END_PUNCT = set('。？！…～」』"）】"')


def is_fullwidth(ch: str) -> bool:
    return ch in FULLWIDTH


def check_line(ln: int, line: str, issues: list) -> str | None:
    """返回该行的角色名（供连发统计），并把问题追加进 issues。"""
    stripped = line.strip()
    if not stripped:
        return None

    # 1) 备注行不得与正文挤在同一行
    if COMMENT_HEAD.match(stripped):
        if re.search(r'\]:', stripped):
            issues.append((ln, 'ERROR', '备注与正文挤在同一行，请把正文另起一行'))
        return None

    # 1.5) 命令行（以 < 开头）内部禁止任何全角符号
    if stripped.startswith('<'):
        bad = [ch for ch in stripped if is_fullwidth(ch)]
        if bad:
            issues.append((ln, 'ERROR', f'命令行含全角符号 {"".join(bad)}（命令、冒号、分号必须半角）：{stripped[:30]}'))
        return None

    m = ROLE_LINE.match(stripped)
    if not m:
        return None
    tag, rest = m.group('tag'), m.group('rest')

    # 2) 角色框内不许出现全角符号
    bad = [ch for ch in tag if is_fullwidth(ch)]
    if bad:
        issues.append((ln, 'ERROR', f'角色框含全角符号 {"".join(bad)}：[{tag}]'))

    # 3) 切换/文字效果 <…> 内不许全角
    for tok in EFFECT_TOKEN.findall(rest):
        bad = [ch for ch in tok if is_fullwidth(ch)]
        if bad:
            issues.append((ln, 'ERROR', f'效果标签含全角符号 {"".join(bad)}：{tok}'))
        if tok.startswith('<set:') and not re.match(r'^<set:[\w_]+>\s*:\s*', tok) \
                and tok not in ('<set>',):
            pass  # set 行整体结构由调用方肉眼确认
    if rest.count('<') != rest.count('>'):
        issues.append((ln, 'WARN', '尖括号疑似不配对，请检查效果标签'))

    # 4) 音效/语音框 {…} 内不许全角（含中文引号）
    for tok in SFX_TOKEN.findall(rest):
        bad = [ch for ch in tok if is_fullwidth(ch)]
        if bad:
            issues.append((ln, 'ERROR', f'音效/语音框含全角符号 {"".join(bad)}：{tok}（分隔符应为半角 ; ，语音路径引号应为半角 \' ）'))
    if rest.count('{') != rest.count('}'):
        issues.append((ln, 'WARN', '花括号疑似不配对，请检查音效框'))

    # 5) 自然语言部分的句末标点
    text_part = SFX_TOKEN.sub('', rest)
    text_part = EFFECT_TOKEN.sub('', text_part).strip()
    if text_part:
        if text_part.endswith(('……',)):
            pass
        elif text_part[-1] not in END_PUNCT:
            issues.append((ln, 'WARN', f'句末缺少标点（。？！…）："…{text_part[-8:]}"'))
        if '。。' in text_part:
            issues.append((ln, 'WARN', '出现连续句号（。。。应统一为 ……）'))

    # 6) 对话行句号过多（>2 个）
    if tag != '旁白' and text_part.count('。') > 2:
        issues.append((ln, 'WARN', '同一句对话内句号过多，应拆成多行或改逗号（同角色连句需每句独立成行）'))
    if tag == '旁白' and text_part.count('。') > 4:
        issues.append((ln, 'HINT', '旁白行句号较多，确认是否需要按语义分段'))

    # 7) 连接词堆砌提示
    if text_part.count('然后') >= 2:
        issues.append((ln, 'HINT', '"然后"出现多次，考虑删减连接词'))

    return tag


def main() -> int:
    if len(sys.argv) > 1:
        data = None
        for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
            try:
                with open(sys.argv[1], 'r', encoding=enc) as f:
                    data = f.read()
                break
            except UnicodeDecodeError:
                continue
        if data is None:
            print('无法识别文件编码', file=sys.stderr)
            return 1
    else:
        data = sys.stdin.read()

    issues: list = []
    prev_role = None
    consecutive = []
    for i, line in enumerate(data.splitlines(), 1):
        role = check_line(i, line, issues)
        if role and role == prev_role:
            consecutive.append(i)
        prev_role = role if role else None
    if consecutive and 'method_protocol' not in data:
        issues.append((consecutive[0], 'HINT',
                       f'存在同角色连续对话行（如第 {consecutive[0]} 行起），'
                       '建议剧本开头加 <set:method_protocol>:identical 避免切换效果闪烁'))

    if not issues:
        print('✓ 未发现结构性问题（病句与的地得仍需人工确认）')
        return 0

    order = {'ERROR': 0, 'WARN': 1, 'HINT': 2}
    for ln, level, msg in sorted(issues, key=lambda x: (order[x[1]], x[0])):
        print(f'[行{ln}] {level}: {msg}')
    n_err = sum(1 for x in issues if x[1] == 'ERROR')
    print(f'共 {n_err} 个 ERROR、'
          f'{sum(1 for x in issues if x[1] == "WARN")} 个 WARN、'
          f'{sum(1 for x in issues if x[1] == "HINT")} 个 HINT')
    return 1 if n_err else 0


if __name__ == '__main__':
    sys.exit(main())
