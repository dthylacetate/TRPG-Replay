#!/usr/bin/env python
# coding: utf-8
"""Thread-safe real-time console log hub for TRPG-Replay Studio IDE.

Captures stdout/stderr output and structured backend events into a bounded ring
buffer so the IDE bottom Console panel can stream logs and errors in real time.
"""

from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

_ANSI_RE = re.compile(r"\x1B\[[0-9;]*[A-Za-z]")

_NOISE_PATTERNS = (
    "FutureWarning: Downcasting object dtype arrays",
    "pd.set_option('future.no_silent_downcasting'",
    "Series.__getitem__ treating keys as positions is deprecated",
    "chartab = pd.DataFrame(self.struct).T.fillna",
    "self.main_timeline = self.main_timeline.dropna",
    "this_timeline[self.render_arg[1:-3]] = wait_frame",
)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _infer_level(text: str, default_level: str = "INFO") -> str:
    low = text.lower()
    if (
        "[localtts error]" in low
        or "[解析错误]" in low
        or "[合成错误]" in low
        or "[RenderError]" in text
        or "[SyntaxsError]" in text
        or "[MediaError]" in text
        or "[ParserError]" in text
        or "[SynthesisError]" in text
        or "traceback (most recent call last)" in low
        or "exception" in low
        or "error" in low
        or "failed" in low
        or "失败" in low
        or "404 not found" in low
        or "500 internal server error" in low
    ):
        return "ERROR"
    if (
        "[警告]" in text
        or "warning" in low
        or "warn" in low
        or "[warningprint]" in low
    ):
        return "WARN"
    return default_level


def _infer_source(text: str, default_source: str = "System") -> str:
    if "[LocalTTS" in text or "tts" in text.lower():
        return "LocalTTS"
    if "[导出PR工程]" in text or "pr_xml" in text.lower():
        return "PR-XML"
    if "[导出视频]" in text or "ffmpeg" in text.lower() or "mp4" in text.lower():
        return "Export"
    if "[Preview" in text or "[播放预览]" in text:
        return "Preview"
    if "[Agent" in text:
        return "Agent"
    if "[QA" in text or "audit" in text.lower():
        return "AudioQA"
    return default_source


def _is_noise_line(text: str) -> bool:
    for pat in _NOISE_PATTERNS:
        if pat in text:
            return True
    return False


class LogHub:
    """Thread-safe bounded ring buffer of log lines."""

    def __init__(self, maxlen: int = 2000) -> None:
        self._lock = threading.Lock()
        self._entries: Deque[Dict[str, Any]] = deque(maxlen=maxlen)
        self._seq: int = 0
        self._installed: bool = False
        self._orig_stdout = None
        self._orig_stderr = None

    def emit(
        self,
        message: str,
        level: Optional[str] = None,
        source: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        clean = _strip_ansi(str(message)).rstrip("\r\n")
        if not clean.strip():
            return None
        if _is_noise_line(clean):
            return None

        lvl = (level or _infer_level(clean)).upper()
        src = source or _infer_source(clean)
        now = time.time()
        lt = time.localtime(now)
        ms = int((now - int(now)) * 1000)
        ts = f"{lt.tm_hour:02d}:{lt.tm_min:02d}:{lt.tm_sec:02d}.{ms:03d}"

        with self._lock:
            self._seq += 1
            entry = {
                "seq": self._seq,
                "ts": ts,
                "level": lvl,
                "source": src,
                "message": clean,
            }
            self._entries.append(entry)
            return entry

    def get_entries(self, since_seq: int = 0, limit: int = 500) -> Dict[str, Any]:
        with self._lock:
            entries = [e for e in self._entries if e["seq"] > since_seq]
            if limit > 0 and len(entries) > limit:
                entries = entries[-limit:]
            return {
                "entries": entries,
                "latest_seq": self._seq,
            }

    def clear(self) -> int:
        with self._lock:
            self._entries.clear()
            return self._seq

    def install_stdio_capture(self) -> None:
        """Idempotently wrap sys.stdout and sys.stderr without recursion."""
        if self._installed:
            return
        self._orig_stdout = sys.stdout
        self._orig_stderr = sys.stderr
        if not isinstance(sys.stdout, _StreamTee):
            sys.stdout = _StreamTee(sys.stdout, self, default_level="INFO", default_source="Studio")
        if not isinstance(sys.stderr, _StreamTee):
            sys.stderr = _StreamTee(sys.stderr, self, default_level="INFO", default_source="Stderr")
        self._installed = True

    def tail_subprocess(self, proc: subprocess.Popen, source: str = "Preview") -> None:
        """Stream stdout & stderr from a child process into LogHub on daemon threads."""

        def _reader(stream, default_level: str) -> None:
            if stream is None:
                return
            try:
                for raw_line in iter(stream.readline, ""):
                    if not raw_line:
                        break
                    line = raw_line.rstrip("\r\n")
                    if line.strip():
                        self.emit(line, level=_infer_level(line, default_level), source=source)
            except Exception:
                pass
            finally:
                try:
                    stream.close()
                except Exception:
                    pass

        if proc.stdout is not None:
            threading.Thread(
                target=_reader, args=(proc.stdout, "INFO"), daemon=True
            ).start()
        if proc.stderr is not None:
            threading.Thread(
                target=_reader, args=(proc.stderr, "INFO"), daemon=True
            ).start()


class _StreamTee:
    """Line-buffered tee wrapper around stdout/stderr (never calls print())."""

    def __init__(self, orig, hub: LogHub, default_level: str = "INFO", default_source: str = "Studio") -> None:
        self._orig = orig
        self._hub = hub
        self._default_level = default_level
        self._default_source = default_source
        self._buf = ""
        self._buf_lock = threading.Lock()

    def write(self, s: Any) -> int:
        text = s if isinstance(s, str) else str(s)
        n = 0
        if self._orig is not None:
            try:
                n = self._orig.write(text)
            except Exception:
                n = len(text)
        else:
            n = len(text)

        try:
            lines_to_emit: List[str] = []
            with self._buf_lock:
                self._buf += text.replace("\r\n", "\n")
                while "\n" in self._buf:
                    line, self._buf = self._buf.split("\n", 1)
                    if line.strip():
                        lines_to_emit.append(line)
            for line in lines_to_emit:
                self._hub.emit(
                    line,
                    level=_infer_level(line, self._default_level),
                    source=self._default_source,
                )
        except Exception:
            pass
        return n

    def flush(self) -> None:
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass
        try:
            rem = ""
            with self._buf_lock:
                if self._buf.strip():
                    rem = self._buf
                    self._buf = ""
            if rem:
                self._hub.emit(
                    rem,
                    level=_infer_level(rem, self._default_level),
                    source=self._default_source,
                )
        except Exception:
            pass

    @property
    def encoding(self) -> str:
        return getattr(self._orig, "encoding", "utf-8")

    def isatty(self) -> bool:
        try:
            return bool(self._orig and self._orig.isatty())
        except Exception:
            return False

    def fileno(self) -> int:
        if self._orig is not None and hasattr(self._orig, "fileno"):
            return self._orig.fileno()
        raise OSError("StreamTee has no underlying fileno")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._orig, name)


log_hub = LogHub()
