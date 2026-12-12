"""Identify desktop windows (Windows only) for the safety gate.

Uses read-only Win32 calls via ctypes: enumerate visible top-level windows in
z-order and read their titles and owning process names. Nothing is injected
into any window and no browser content is read.
On other platforms the probe reports itself unavailable, which makes the
safety gate fail closed for screen-captured positions.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    pid: int
    process_name: str | None
    rect: tuple[int, int, int, int]  # left, top, right, bottom (physical pixels)

    def contains(self, x: int, y: int) -> bool:
        l, t, r, b = self.rect
        return l <= x < r and t <= y < b


def available() -> bool:
    return sys.platform == "win32"


if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        dwmapi = None

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DWMWA_CLOAKED = 14

    def _title(hwnd) -> str:
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def _pid(hwnd) -> int:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def _process_name(pid: int) -> str | None:
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return None
        try:
            size = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value).lower()
            return None
        finally:
            kernel32.CloseHandle(h)

    def _cloaked(hwnd) -> bool:
        if dwmapi is None:
            return False
        val = wintypes.DWORD()
        res = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
        return res == 0 and val.value != 0

    def list_visible_windows() -> list[WindowInfo]:
        out: list[WindowInfo] = []
        names: dict[int, str | None] = {}

        def cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or _cloaked(hwnd):
                    return True
                rect = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return True
                if rect.right - rect.left < 50 or rect.bottom - rect.top < 50:
                    return True
                title = _title(hwnd)
                pid = _pid(hwnd)
                if pid not in names:
                    names[pid] = _process_name(pid)
                out.append(WindowInfo(int(hwnd), title, pid, names[pid], (rect.left, rect.top, rect.right, rect.bottom)))
            except Exception:  # noqa: BLE001
                log.debug("window enumeration error", exc_info=True)
            return True

        user32.EnumWindows(EnumWindowsProc(cb), 0)
        return out  # EnumWindows yields top-level windows in z-order (topmost first)

    def foreground_window() -> WindowInfo | None:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        pid = _pid(hwnd)
        return WindowInfo(int(hwnd), _title(hwnd), pid, _process_name(pid), (rect.left, rect.top, rect.right, rect.bottom))

else:

    def list_visible_windows() -> list[WindowInfo]:
        return []

    def foreground_window() -> WindowInfo | None:
        return None


def window_at_point(x: int, y: int, exclude_pids: set[int] | None = None) -> WindowInfo | None:
    """Top-most visible window containing the point, skipping our own windows."""
    exclude = set(exclude_pids or set())
    exclude.add(os.getpid())
    for w in list_visible_windows():
        if w.pid in exclude:
            continue
        if w.title.strip().startswith("ChessVision AI"):
            continue
        if w.contains(x, y):
            return w
    return None
