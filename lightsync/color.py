"""Turn a screen frame into one light colour. Pure numpy, no I/O."""

from __future__ import annotations

import colorsys
import math

import numpy as np

RGB = tuple[float, float, float]  # each channel 0..255


def dominant_colour(frame: np.ndarray, mode: str = "vivid") -> RGB:
    """Reduce an (H, W, 3) uint8 RGB frame to a single colour.

    "average" is the plain mean, which drifts toward grey on busy screens.
    "vivid" weights each pixel by how saturated and bright it is, so the
    colourful parts of the picture decide the hue.
    """
    px = frame.reshape(-1, 3).astype(np.float32)
    if mode == "average":
        r, g, b = px.mean(axis=0)
        return float(r), float(g), float(b)
    if mode != "vivid":
        raise ValueError(f"unknown colour mode {mode!r} (use 'vivid' or 'average')")

    mx = px.max(axis=1)
    mn = px.min(axis=1)
    weight = (mx - mn) * mx / 255.0 + 1.0  # +1 keeps grey/black frames defined
    r, g, b = (px * weight[:, None]).sum(axis=0) / weight.sum()
    # Hue comes from the vivid pixels, brightness from the whole frame, so a
    # small bright logo on a dark screen does not light the room up.
    target_v = float(mx.mean())
    current_v = max(r, g, b)
    if current_v > 0:
        scale = target_v / current_v
        r, g, b = r * scale, g * scale, b * scale
    return float(r), float(g), float(b)


def shape(
    rgb: RGB,
    saturation: float,
    min_brightness: float,
    max_brightness: float,
    gamma: float = 1.0,
) -> RGB:
    """Boost saturation and fit brightness into [min_brightness, max_brightness] (0..1).

    gamma below 1 lifts dark and mid-level scenes without clipping bright ones.
    """
    h, s, v = colorsys.rgb_to_hsv(*(min(max(c, 0.0), 255.0) / 255.0 for c in rgb))
    s = min(1.0, s * saturation)
    v = min_brightness + (max_brightness - min_brightness) * v**gamma
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return r * 255.0, g * 255.0, b * 255.0


def to_white(rgb: RGB) -> tuple[int, int]:
    """For lights without RGB: map a colour to (brightness %, colour temperature %).

    Temperature is 0 for warm and 100 for cool, judged from the red/blue balance.
    """
    r, g, b = rgb
    brightness = int(round(max(r, g, b) / 255.0 * 100))
    total = r + b
    warmth = 50 if total < 1 else int(round(b / total * 100))
    return max(1, min(100, brightness)), max(0, min(100, warmth))


class Smoother:
    """Time-based exponential smoothing, so the fade speed does not depend on fps."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.value: RGB | None = None

    def update(self, target: RGB, dt: float) -> RGB:
        if self.value is None or self.seconds <= 0:
            self.value = target
        else:
            alpha = 1.0 - math.exp(-dt / self.seconds)
            self.value = tuple(c + (t - c) * alpha for c, t in zip(self.value, target))  # type: ignore[assignment]
        return self.value


def distance(a: RGB, b: RGB) -> float:
    return max(abs(x - y) for x, y in zip(a, b))
