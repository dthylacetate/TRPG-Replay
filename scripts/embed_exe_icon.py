#!/usr/bin/env python
# coding: utf-8
"""Embed a multi-size Windows .ico into a PE executable via kernel32 UpdateResourceW."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import struct
import sys
from pathlib import Path

RT_ICON = 3
RT_GROUP_ICON = 14


def embed_exe_icon(exe_path: Path, ico_path: Path) -> int:
    """Embed all icon images from `ico_path` into `exe_path` as icon group ID=1."""
    exe_path = Path(exe_path).resolve()
    ico_path = Path(ico_path).resolve()
    data = ico_path.read_bytes()
    if len(data) < 6:
        raise ValueError(f"Invalid .ico file (too small): {ico_path}")

    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or ico_type != 1 or count < 1:
        raise ValueError(f"Invalid .ico header ({reserved}, {ico_type}, {count}): {ico_path}")

    entries = []
    grp_bytes = bytearray(struct.pack("<HHH", 0, 1, count))
    offset = 6
    for idx in range(count):
        bWidth, bHeight, bColorCount, bReserved, wPlanes, wBitCount, dwBytesInRes, dwImageOffset = struct.unpack_from(
            "<BBBBHHII", data, offset
        )
        offset += 16
        img_bytes = data[dwImageOffset : dwImageOffset + dwBytesInRes]
        if len(img_bytes) != dwBytesInRes:
            raise ValueError(f"Corrupt .ico entry #{idx + 1} in {ico_path}")
        icon_id = idx + 1
        entries.append((icon_id, img_bytes))
        grp_bytes.extend(
            struct.pack(
                "<BBBBHHIH",
                bWidth,
                bHeight,
                bColorCount,
                bReserved,
                wPlanes if wPlanes else 1,
                wBitCount if wBitCount else 32,
                dwBytesInRes,
                icon_id,
            )
        )

    kernel32 = ctypes.windll.kernel32
    kernel32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
    kernel32.BeginUpdateResourceW.restype = wintypes.HANDLE
    kernel32.UpdateResourceW.argtypes = [
        wintypes.HANDLE,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.WORD,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.UpdateResourceW.restype = wintypes.BOOL
    kernel32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
    kernel32.EndUpdateResourceW.restype = wintypes.BOOL

    h_update = kernel32.BeginUpdateResourceW(str(exe_path), False)
    if not h_update:
        raise OSError(f"BeginUpdateResourceW failed for {exe_path} (err={ctypes.GetLastError()})")

    success = False
    try:
        lang_neutral = 0
        for icon_id, img_bytes in entries:
            buf = ctypes.create_string_buffer(img_bytes)
            ok = kernel32.UpdateResourceW(
                h_update,
                ctypes.cast(RT_ICON, wintypes.LPCWSTR),
                ctypes.cast(icon_id, wintypes.LPCWSTR),
                lang_neutral,
                buf,
                len(img_bytes),
            )
            if not ok:
                raise OSError(f"UpdateResourceW(RT_ICON, {icon_id}) failed (err={ctypes.GetLastError()})")

        grp_buf = ctypes.create_string_buffer(bytes(grp_bytes))
        ok = kernel32.UpdateResourceW(
            h_update,
            ctypes.cast(RT_GROUP_ICON, wintypes.LPCWSTR),
            ctypes.cast(1, wintypes.LPCWSTR),
            lang_neutral,
            grp_buf,
            len(grp_bytes),
        )
        if not ok:
            raise OSError(f"UpdateResourceW(RT_GROUP_ICON) failed (err={ctypes.GetLastError()})")
        success = True
    finally:
        if not kernel32.EndUpdateResourceW(h_update, not success):
            if success:
                raise OSError(f"EndUpdateResourceW failed (err={ctypes.GetLastError()})")

    return count


def count_exe_icons(exe_path: Path) -> int:
    shell32 = ctypes.windll.shell32
    shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    shell32.ExtractIconExW.restype = wintypes.UINT
    return int(shell32.ExtractIconExW(str(Path(exe_path).resolve()), -1, None, None, 0))


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed .ico into Windows .exe")
    parser.add_argument("exe", type=Path)
    parser.add_argument("ico", type=Path)
    args = parser.parse_args()
    n = embed_exe_icon(args.exe, args.ico)
    found = count_exe_icons(args.exe)
    print(f"Embedded {n} icon frames into {args.exe} (ExtractIconExW reports {found})")


if __name__ == "__main__":
    main()
