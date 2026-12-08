from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

DEFAULT_PATH = Path("config.toml")


class ConfigError(Exception):
    pass


@dataclass
class DeviceConfig:
    id: str = ""
    ip: str = ""
    local_key: str = ""
    version: float = 3.5


@dataclass
class SyncConfig:
    monitor: int = 1
    fps: float = 20.0
    mode: str = "vivid"  # "vivid" or "average"
    smoothing: float = 0.15  # seconds to fade most of the way to a new colour
    saturation: float = 1.2
    min_brightness: float = 0.2
    max_brightness: float = 1.0
    gamma: float = 0.5  # below 1 brightens dark and mid-level scenes
    threshold: float = 2.0  # skip updates smaller than this (0..255 scale)
    method: str = "colour"  # "colour" or "music"
    restore_on_exit: bool = True


@dataclass
class Config:
    device: DeviceConfig = field(default_factory=DeviceConfig)
    sync: SyncConfig = field(default_factory=SyncConfig)


def _fill(cls, data: dict, section: str):
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"unknown key(s) in [{section}]: {', '.join(sorted(unknown))}")
    return cls(**data)


def load(path: Path = DEFAULT_PATH, need_device: bool = True) -> Config:
    if not path.exists():
        if need_device:
            raise ConfigError(
                f"{path} not found. Copy config.example.toml to {path} and fill it in."
            )
        return Config()
    try:
        raw = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc

    cfg = Config(
        device=_fill(DeviceConfig, raw.get("device", {}), "device"),
        sync=_fill(SyncConfig, raw.get("sync", {}), "sync"),
    )
    if need_device:
        missing = [k for k in ("id", "ip", "local_key") if not getattr(cfg.device, k)]
        if missing:
            raise ConfigError(
                f"[device] in {path} is missing: {', '.join(missing)}. "
                "See README.md, 'Getting the local key'."
            )
    if cfg.sync.method not in ("colour", "music"):
        raise ConfigError("[sync] method must be 'colour' or 'music'")
    if cfg.sync.mode not in ("vivid", "average"):
        raise ConfigError("[sync] mode must be 'vivid' or 'average'")
    if cfg.sync.fps <= 0:
        raise ConfigError("[sync] fps must be greater than 0")
    return cfg


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def save(cfg: Config, path: Path = DEFAULT_PATH) -> None:
    lines = []
    for section in ("device", "sync"):
        lines.append(f"[{section}]")
        part = getattr(cfg, section)
        lines += [f"{f.name} = {_toml_value(getattr(part, f.name))}" for f in fields(part)]
        lines.append("")
    path.write_text("\n".join(lines))
    try:
        path.chmod(0o600)  # holds the light's local key
    except OSError:
        pass
