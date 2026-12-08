"""macOS Screen Recording permission. Without it, captures contain only the wallpaper."""

from __future__ import annotations

import ctypes
import ctypes.util
import subprocess
import sys

SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def _core_graphics():
    path = ctypes.util.find_library("CoreGraphics")
    return ctypes.cdll.LoadLibrary(path) if path else None


def screen_capture_allowed() -> bool:
    """True if we may capture the screen (always True off macOS)."""
    if sys.platform != "darwin":
        return True
    try:
        cg = _core_graphics()
        cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        return bool(cg.CGPreflightScreenCaptureAccess())
    except Exception:
        return True  # cannot tell; do not nag


def request_screen_capture() -> None:
    """Show the system prompt (first time only) and open the settings pane."""
    if sys.platform != "darwin":
        return
    try:
        cg = _core_graphics()
        cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        cg.CGRequestScreenCaptureAccess()
    except Exception:
        pass
    subprocess.run(["open", SETTINGS_URL], check=False)
