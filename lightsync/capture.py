"""Grab a small RGB thumbnail of a monitor."""

from __future__ import annotations

import mss
import numpy as np

TARGET_PIXELS_WIDE = 96  # plenty for one average colour, and cheap to process


class ScreenCapture:
    def __init__(self, monitor: int = 1):
        self._sct = mss.mss()
        monitors = self._sct.monitors  # [0] is all monitors combined
        if not 1 <= monitor < len(monitors):
            raise ValueError(
                f"monitor {monitor} does not exist; found {len(monitors) - 1} "
                f"(numbered from 1)"
            )
        self.region = monitors[monitor]

    def frame(self) -> np.ndarray:
        """Return the monitor as an (H, W, 3) uint8 RGB array, downsampled."""
        shot = self._sct.grab(self.region)
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        step = max(1, shot.width // TARGET_PIXELS_WIDE)
        return bgra[::step, ::step, 2::-1]

    def close(self) -> None:
        self._sct.close()


def list_monitors() -> list[dict]:
    with mss.mss() as sct:
        return list(sct.monitors[1:])
