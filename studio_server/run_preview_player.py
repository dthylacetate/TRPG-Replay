#!/usr/bin/env python
# coding: utf-8
"""Standalone subprocess runner for original 回声工坊 PreviewDisplay (pygame).

Runs in its own main thread & process so pygame's event loop, audio mixer,
and teardown (`pygame.quit()`) never collide with pywebview or FastAPI's
single-frame preview renderer.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_APP_DIR = REPO_ROOT / "replay_app"

for _p in (str(REPO_ROOT), str(REPLAY_APP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.chdir(REPLAY_APP_DIR)

import pygame  # noqa: E402
from core.FilePaths import Filepath  # noqa: E402
from core.OutputType import PreviewDisplay  # noqa: E402
from core.ProjConfig import Config, preference  # noqa: E402
from core.ScriptParser import CharTable, MediaDef, RplGenLog  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run original PreviewDisplay window")
    parser.add_argument("--project", required=True, help="Path to .rgpj file")
    parser.add_argument("--script", required=True, help="Script name inside logfile")
    args = parser.parse_args()

    proj_file = Path(args.project).expanduser().resolve()
    if not proj_file.is_file():
        print(f"[PreviewPlayer] Project not found: {proj_file}", file=sys.stderr)
        return 2

    data = json.loads(proj_file.read_text(encoding="utf-8"))
    logfile = data.get("logfile") or {}
    if args.script not in logfile:
        print(f"[PreviewPlayer] Script not found: {args.script}", file=sys.stderr)
        return 3

    # Ensure relative @/ paths resolve to the project directory
    Filepath.Mediapath = str(proj_file.parent)

    # Apply user preferences (progress bar style, BIA dice rules, fps counter, etc.)
    try:
        preference.execute()
    except Exception:
        pass

    pygame.init()
    pygame.font.init()
    pygame.mixer.init()

    pconfig = Config(dict_input=data.get("config") or {})
    medef = MediaDef(dict_input=data.get("mediadef") or {})
    chartab = CharTable(dict_input=data.get("chartab") or {})
    rplgenlog = RplGenLog(dict_input=logfile[args.script])

    pconfig.execute()
    medef.execute()
    chartab.execute()
    rplgenlog.execute(media_define=medef, char_table=chartab, config=pconfig)

    player = PreviewDisplay(
        rplgenlog=rplgenlog,
        config=pconfig,
        title=f"播放预览 - {args.script}",
    )
    return int(player.main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
