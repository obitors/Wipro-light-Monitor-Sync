from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import config as config_mod
from .capture import list_monitors
from .config import ConfigError
from .light import Light, LightError, scan
from .sync import SyncEngine


def _swatch(rgb) -> str:
    r, g, b = (int(round(c)) for c in rgb)
    return f"\x1b[48;2;{r};{g};{b}m      \x1b[0m #{r:02x}{g:02x}{b:02x}"


def cmd_scan(args) -> int:
    print(f"Listening for Tuya devices for {args.seconds}s...")
    devices = scan(args.seconds)
    if not devices:
        print("No devices found. Check the light is on and on the same Wi-Fi network.")
        return 1
    for d in devices:
        print(f"  ip = {d.get('ip')}   id = {d.get('gwId')}   version = {d.get('version')}")
    print("Put these in the [device] section of config.toml.")
    return 0


def cmd_monitors(args) -> int:
    for i, m in enumerate(list_monitors(), start=1):
        print(f"  {i}: {m['width']}x{m['height']} at ({m['left']}, {m['top']})")
    return 0


def cmd_status(args) -> int:
    cfg = config_mod.load(args.config)
    light = Light(cfg.device)
    print(light.describe())
    print(light.raw_status)
    light.close()
    return 0


def cmd_test(args) -> int:
    cfg = config_mod.load(args.config)
    light = Light(cfg.device)
    print(f"Connected: {light.describe()}")
    light.remember()
    try:
        for name, rgb in [
            ("red", (255, 0, 0)),
            ("green", (0, 255, 0)),
            ("blue", (0, 0, 255)),
            ("white", (255, 255, 255)),
        ]:
            print(f"  {name}")
            light.set(rgb)
            time.sleep(1.2)
    finally:
        light.restore()
        light.close()
    print("Done. If the light changed colour, you are ready for `lightsync run`.")
    return 0


def cmd_run(args) -> int:
    cfg = config_mod.load(args.config, need_device=not args.dry_run)
    s = cfg.sync
    if args.monitor is not None:
        s.monitor = args.monitor
    if args.fps is not None:
        s.fps = args.fps

    show = args.dry_run or args.verbose
    engine = SyncEngine(
        cfg,
        dry_run=args.dry_run,
        on_colour=(lambda rgb: print(f"\r{_swatch(rgb)}", end="", flush=True)) if show else None,
        on_message=lambda text: print(f"\n{text}", file=sys.stderr),
    )
    print(f"Syncing monitor {s.monitor} at up to {s.fps:g} fps. Ctrl-C to stop.")
    try:
        engine.run()
    except KeyboardInterrupt:
        print("\nStopping.")
    return 0


def cmd_app(args) -> int:
    from .gui import run_app

    return run_app(args.config)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m lightsync", description="Sync a Wipro/Tuya Wi-Fi light with your monitor."
    )
    parser.add_argument("--config", type=Path, default=config_mod.DEFAULT_PATH)
    sub = parser.add_subparsers(dest="command")
    parser.set_defaults(func=cmd_app)

    p = sub.add_parser("app", help="open the app (the default)")
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("scan", help="find Tuya lights on the local network")
    p.add_argument("--seconds", type=int, default=8)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("monitors", help="list monitors and their numbers")
    p.set_defaults(func=cmd_monitors)

    p = sub.add_parser("status", help="connect and print the light's raw state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("test", help="cycle red, green, blue, white to check control")
    p.set_defaults(func=cmd_test)

    p = sub.add_parser("run", help="start syncing")
    p.add_argument("--monitor", type=int, help="monitor number (see `lightsync monitors`)")
    p.add_argument("--fps", type=float)
    p.add_argument("--dry-run", action="store_true", help="show colours without a light")
    p.add_argument("-v", "--verbose", action="store_true", help="show the colour being sent")
    p.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, LightError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
