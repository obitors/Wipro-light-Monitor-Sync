"""The capture -> colour -> light loop, shared by the command line and the app."""

from __future__ import annotations

import threading
import time
from typing import Callable

from .capture import ScreenCapture
from .color import RGB, Smoother, distance, dominant_colour, shape
from .config import Config
from .light import Light, LightError

MAX_FAILURES = 5


class SyncEngine:
    """Runs until `stop` is set. Settings in cfg.sync are re-read on every frame,
    so they can be changed while it runs."""

    def __init__(
        self,
        cfg: Config,
        dry_run: bool = False,
        on_colour: Callable[[RGB], None] | None = None,
        on_message: Callable[[str], None] | None = None,
    ):
        self.cfg = cfg
        self.dry_run = dry_run
        self.on_colour = on_colour or (lambda rgb: None)
        self.on_message = on_message or (lambda text: None)

    def run(self, stop: threading.Event | None = None) -> None:
        stop = stop or threading.Event()
        s = self.cfg.sync
        monitor = s.monitor
        screen = ScreenCapture(monitor)
        light = None
        try:
            if not self.dry_run:
                light = Light(self.cfg.device, method=s.method)
                self.on_message(f"Connected: {light.describe()}")
                if s.restore_on_exit:
                    light.remember()
                light.start()

            smoother = Smoother(s.smoothing)
            last_sent: RGB | None = None
            last_time = time.monotonic()
            failures = 0
            while not stop.is_set():
                tick = time.monotonic()
                if s.monitor != monitor:
                    screen.close()
                    screen = ScreenCapture(s.monitor)
                    monitor = s.monitor
                smoother.seconds = s.smoothing

                target = dominant_colour(screen.frame(), s.mode)
                target = shape(target, s.saturation, s.min_brightness, s.max_brightness, s.gamma)
                rgb = smoother.update(target, tick - last_time)
                last_time = tick

                if last_sent is None or distance(rgb, last_sent) >= s.threshold:
                    if light:
                        try:
                            light.set(rgb)
                            failures = 0
                        except LightError as exc:
                            failures += 1
                            if failures >= MAX_FAILURES:
                                raise
                            self.on_message(f"{exc} Retrying...")
                            stop.wait(1)
                            continue
                    last_sent = rgb
                    self.on_colour(rgb)

                stop.wait(max(0.0, 1.0 / max(s.fps, 1.0) - (time.monotonic() - tick)))
        finally:
            screen.close()
            if light:
                if s.restore_on_exit:
                    try:
                        light.restore()
                    except Exception as exc:  # the light may already be unreachable
                        self.on_message(f"Could not restore the light's previous state: {exc}")
                light.close()
