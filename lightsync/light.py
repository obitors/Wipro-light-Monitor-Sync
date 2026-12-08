"""Local (LAN) control of a Tuya-based light such as a Wipro smart batten."""

from __future__ import annotations

import tinytuya

from .color import RGB, to_white
from .config import DeviceConfig


class LightError(Exception):
    pass


def _check(result, action: str):
    if isinstance(result, dict) and "Error" in result:
        code = str(result.get("Err", ""))
        hint = ""
        if code in ("914", "904"):
            hint = " This usually means the local key or protocol version is wrong."
        elif code in ("901", "905"):
            hint = (
                " Is the light powered on, on this Wi-Fi, and is the ip correct?"
                " Close the Wipro/Smart Life app too: many lights accept one local connection."
            )
        raise LightError(f"{action} failed: {result['Error']} (code {code}).{hint}")
    return result


class Light:
    def __init__(self, cfg: DeviceConfig, method: str = "colour"):
        self._dev = tinytuya.BulbDevice(
            cfg.id,
            address=cfg.ip,
            local_key=cfg.local_key,
            version=float(cfg.version),
            connection_timeout=3,
            connection_retry_limit=2,
            persist=True,
        )
        self.method = method
        self._saved: dict | None = None
        self.raw_status = _check(self._dev.status(), "Connecting to the light")
        if not self._dev.bulb_configured:
            raise LightError(
                f"Connected, but this does not look like a light. Status: {self.raw_status}"
            )
        self.has_colour = self._dev.bulb_has_capability("colour")
        self.has_music = self._dev.bulb_has_capability("music")
        if method == "music" and not (self.has_colour and self.has_music):
            self.method = "colour"

    def describe(self) -> str:
        kind = "RGB" if self.has_colour else "white only (brightness + warm/cool)"
        return f"type {self._dev.bulb_type}, {kind}, protocol {self._dev.version}"

    def remember(self) -> None:
        """Save the current state so restore() can put it back."""
        dps = self.raw_status.get("dps", {})
        keep = ("switch", "mode", "brightness", "colourtemp", "colour")
        self._saved = {
            self._dev.dpset[k]: dps[self._dev.dpset[k]]
            for k in keep
            if self._dev.dpset.get(k) and self._dev.dpset[k] in dps
        }

    def restore(self) -> None:
        if self._saved:
            self._dev.set_multiple_values(self._saved)

    def start(self) -> None:
        if self.method == "music":
            _check(self._dev.set_mode("music"), "Switching to music mode")
        else:
            self._dev.turn_on()

    def set(self, rgb: RGB) -> None:
        r, g, b = (min(255.0, max(0.0, c)) for c in rgb)
        if not self.has_colour:
            brightness, temp = to_white((r, g, b))
            result = self._dev.set_white_percentage(brightness, temp)
        elif self.method == "music":
            # The light does not acknowledge music-mode updates, so waiting for
            # a reply would stall every update until the socket times out.
            result = self._dev.set_music_colour(
                self._dev.MUSIC_TRANSITION_FADE, r, g, b, nowait=True
            )
        else:
            result = self._dev.set_colour(r, g, b)
        _check(result, "Updating the light")

    def close(self) -> None:
        self._dev.close()


def scan(seconds: int = 8) -> list[dict]:
    """Listen for Tuya devices announcing themselves on the local network."""
    found = tinytuya.deviceScan(verbose=False, maxretry=seconds, color=False, poll=False)
    return list(found.values())


REGIONS = {
    "India": "in",
    "Central Europe": "eu",
    "Western Europe": "eu-w",
    "Western America": "us",
    "Eastern America": "us-e",
    "China": "cn",
    "Singapore": "sg",
}


def fetch_cloud_devices(region: str, access_id: str, access_secret: str, device_id: str) -> list[dict]:
    """Ask the Tuya cloud for the devices (and their local keys) on a linked app account."""
    cloud = tinytuya.Cloud(
        apiRegion=region,
        apiKey=access_id.strip(),
        apiSecret=access_secret.strip(),
        apiDeviceID=device_id.strip() or None,
        configFile="",  # never read or write credentials on disk
    )
    if getattr(cloud, "error", None):
        raise LightError(_cloud_message(cloud.error))
    devices = cloud.getdevices()
    if isinstance(devices, dict):
        raise LightError(_cloud_message(devices))
    return [d for d in devices or [] if isinstance(d, dict) and d.get("id")]


def _cloud_message(err: dict) -> str:
    detail = str(err.get("Payload") or err.get("Error") or err)
    hint = ""
    lowered = detail.lower()
    if "sign invalid" in lowered or "clientid is invalid" in lowered or "secret" in lowered:
        hint = " Check the Access ID and Access Secret."
    elif "data center" in lowered or "cross-region" in lowered or "region" in lowered:
        hint = " Pick the region that matches your Tuya project's data centre."
    elif "permission" in lowered or "subscri" in lowered:
        hint = " Enable the IoT Core service in your Tuya project (Service API tab)."
    return f"Tuya cloud said: {detail}.{hint}"
