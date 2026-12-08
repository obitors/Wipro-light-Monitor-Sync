"""Desktop app: a three-step setup guide, then a screen to run and tune the sync."""

from __future__ import annotations

import os
import signal
import stat
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import config as config_mod
from .capture import list_monitors
from .config import Config, ConfigError
from .light import REGIONS, Light, fetch_cloud_devices, scan
from .permissions import request_screen_capture, screen_capture_allowed
from .sync import SyncEngine

TUYA_SITE = "https://iot.tuya.com"
SCAN_SECONDS = 8
VERSIONS = ["3.5", "3.4", "3.3", "3.1"]
TEST_COLOURS = [("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)), ("white", (255, 255, 255))]


class Task(QThread):
    """Run one blocking function off the UI thread."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self._fn = fn
        self.finished.connect(self.deleteLater)

    def run(self):
        try:
            self.succeeded.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)


class SyncThread(QThread):
    colour = Signal(object)
    message = Signal(str)
    failed = Signal(str)

    def __init__(self, cfg: Config, parent):
        super().__init__(parent)
        self._cfg = cfg
        self._stop = threading.Event()

    def run(self):
        engine = SyncEngine(self._cfg, on_colour=self.colour.emit, on_message=self.message.emit)
        try:
            engine.run(self._stop)
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)

    def stop(self):
        self._stop.set()


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPointSize(font.pointSize() + 6)
    font.setBold(True)
    label.setFont(font)
    return label


def _text(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.RichText)
    label.setOpenExternalLinks(True)
    return label


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
    form.setVerticalSpacing(10)
    return form


STYLE = """
QPushButton#primary {
    background: #2f6fed; color: white; border: none; border-radius: 8px;
    padding: 9px 22px; font-weight: 600;
}
QPushButton#primary:hover { background: #2a62d1; }
QPushButton#primary:disabled { background: #9bb5ea; }
QListWidget, QLineEdit { padding: 3px; }
QComboBox { padding: 3px 8px; min-height: 22px; }
"""


def apply_style(app: QApplication) -> None:
    """Fusion looks the same on every platform and follows light/dark mode."""
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)


def _status() -> QLabel:
    label = QLabel("")
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def _say(label: QLabel, text: str, kind: str = "info") -> None:
    colour = {"ok": "#1a7f37", "error": "#c62828"}.get(kind)
    label.setStyleSheet(f"color: {colour};" if colour else "")
    label.setText(text)


class SetupWizard(QWidget):
    """Find the light, get its key, test it."""

    finished = Signal()

    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._tested = False

        self.step_label = QLabel()
        self.pages = QStackedWidget()
        self.pages.addWidget(self._find_page())
        self.pages.addWidget(self._key_page())
        self.pages.addWidget(self._test_page())

        self.back = QPushButton("Back")
        self.next = QPushButton("Next")
        self.next.setObjectName("primary")
        self.next.setDefault(True)
        self.back.clicked.connect(lambda: self._go(self.pages.currentIndex() - 1))
        self.next.clicked.connect(self._on_next)
        nav = QHBoxLayout()
        nav.addWidget(self.back)
        nav.addStretch()
        nav.addWidget(self.next)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(self.step_label)
        layout.addWidget(self.pages, 1)
        layout.addLayout(nav)
        self._go(0)

    # -- step 1: find ------------------------------------------------------
    def _find_page(self) -> QWidget:
        page = QWidget()
        self.scan_button = QPushButton("Scan for lights")
        self.scan_button.clicked.connect(self._scan)
        self.scan_status = _status()
        self.found = QListWidget()
        self.found.setMaximumHeight(110)
        self.found.currentItemChanged.connect(self._pick_found)

        self.ip = QLineEdit(self.cfg.device.ip)
        self.ip.setPlaceholderText("192.168.1.20")
        self.dev_id = QLineEdit(self.cfg.device.id)
        self.version = QComboBox()
        self.version.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.version.addItems(VERSIONS)
        current = f"{float(self.cfg.device.version):g}"
        if current in VERSIONS:
            self.version.setCurrentText(current)
        for field in (self.ip, self.dev_id):
            field.textChanged.connect(self._details_changed)
        self.version.currentTextChanged.connect(self._details_changed)

        form = _form()
        form.addRow("IP address", self.ip)
        form.addRow("Device ID", self.dev_id)
        form.addRow("Protocol version", self.version)

        layout = QVBoxLayout(page)
        layout.addWidget(_heading("Find your light"))
        layout.addWidget(_text(
            "Switch the light on and make sure this computer is on the same Wi-Fi network, "
            "then scan. Pick your light from the list and its details fill in below."
        ))
        row = QHBoxLayout()
        row.addWidget(self.scan_button)
        row.addWidget(self.scan_status, 1)
        layout.addLayout(row)
        layout.addWidget(self.found)
        layout.addWidget(_text("Nothing found? You can type the details in yourself."))
        layout.addLayout(form)
        layout.addStretch()
        return page

    def _scan(self):
        self.scan_button.setEnabled(False)
        self.found.clear()
        _say(self.scan_status, f"Listening for lights, about {SCAN_SECONDS} seconds...")
        task = Task(lambda: scan(SCAN_SECONDS), self)
        task.succeeded.connect(self._scan_done)
        task.failed.connect(lambda err: self._scan_done([], err))
        task.start()

    def _scan_done(self, devices, error: str = ""):
        self.scan_button.setEnabled(True)
        if error:
            _say(self.scan_status, f"Scan failed: {error}", "error")
            return
        for d in devices:
            item = QListWidgetItem(f"{d.get('ip')}   ·   protocol {d.get('version')}   ·   id {d.get('gwId')}")
            item.setData(Qt.UserRole, d)
            self.found.addItem(item)
        if devices:
            _say(self.scan_status, f"Found {len(devices)}.", "ok")
            self.found.setCurrentRow(0)
        else:
            _say(
                self.scan_status,
                "No lights found. Check it is on, set up in the Wipro app, and on this Wi-Fi.",
                "error",
            )

    def _pick_found(self, item):
        if not item:
            return
        d = item.data(Qt.UserRole)
        self.ip.setText(str(d.get("ip") or ""))
        self.dev_id.setText(str(d.get("gwId") or ""))
        if str(d.get("version")) in VERSIONS:
            self.version.setCurrentText(str(d.get("version")))

    # -- step 2: key -------------------------------------------------------
    def _key_page(self) -> QWidget:
        page = QWidget()
        self.access_id = QLineEdit()
        self.access_secret = QLineEdit()
        self.access_secret.setEchoMode(QLineEdit.Password)
        self.region = QComboBox()
        self.region.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.region.addItems(list(REGIONS))
        self.fetch_button = QPushButton("Fetch key")
        self.fetch_button.clicked.connect(self._fetch)
        self.fetch_status = _status()

        self.local_key = QLineEdit(self.cfg.device.local_key)
        self.local_key.setEchoMode(QLineEdit.Password)
        self.local_key.textChanged.connect(self._details_changed)
        show = QCheckBox("Show")
        show.toggled.connect(
            lambda on: self.local_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        key_row = QHBoxLayout()
        key_row.addWidget(self.local_key, 1)
        key_row.addWidget(show)

        open_site = QPushButton("Open the Tuya developer site")
        open_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TUYA_SITE)))

        cloud = _form()
        cloud.addRow("Access ID", self.access_id)
        cloud.addRow("Access Secret", self.access_secret)
        cloud.addRow("Data centre", self.region)
        key_form = _form()
        key_form.addRow("Local key", key_row)

        layout = QVBoxLayout(page)
        layout.addWidget(_heading("Get the light's key"))
        layout.addWidget(_text(
            "Every light has a secret key that only Tuya, the platform behind Wipro smart "
            "lights, can hand out. You do this once:"
        ))
        for step in (
            "<b>1.</b> On the Tuya developer site, sign up and create a <b>Cloud project</b> "
            "(industry: Smart Home). Choose the data centre for your country.",
            "<b>2.</b> In the project, open <b>Devices &gt; Link App Account</b> and scan the "
            "QR code with the Wipro app (Profile tab, scan icon in the top corner).",
            "<b>3.</b> Copy the <b>Access ID</b> and <b>Access Secret</b> from the project's "
            "Overview tab into the boxes below.",
        ):
            layout.addWidget(_text(step))
        layout.addWidget(open_site, 0, Qt.AlignLeft)
        layout.addLayout(cloud)
        row = QHBoxLayout()
        row.addWidget(self.fetch_button)
        row.addWidget(self.fetch_status, 1)
        layout.addLayout(row)
        layout.addWidget(_text(
            "The Access ID and Secret are used once and not saved. "
            "Already have the key? Paste it here and skip the steps above."
        ))
        layout.addLayout(key_form)
        layout.addStretch()
        return page

    def _fetch(self):
        access_id, secret = self.access_id.text().strip(), self.access_secret.text().strip()
        if not access_id or not secret:
            _say(self.fetch_status, "Enter the Access ID and Access Secret first.", "error")
            return
        region = REGIONS[self.region.currentText()]
        device_id = self.dev_id.text().strip()
        self.fetch_button.setEnabled(False)
        _say(self.fetch_status, "Asking Tuya...")
        task = Task(lambda: fetch_cloud_devices(region, access_id, secret, device_id), self)
        task.succeeded.connect(self._fetch_done)
        task.failed.connect(lambda err: self._fetch_done([], err))
        task.start()

    def _fetch_done(self, devices, error: str = ""):
        self.fetch_button.setEnabled(True)
        if error:
            _say(self.fetch_status, error, "error")
            return
        wanted = self.dev_id.text().strip()
        match = next((d for d in devices if d.get("id") == wanted and d.get("key")), None)
        if match:
            self.local_key.setText(match["key"])
            _say(self.fetch_status, f"Got the key for \"{match.get('name') or wanted}\".", "ok")
        elif devices:
            names = ", ".join(str(d.get("name") or d.get("id")) for d in devices)
            _say(
                self.fetch_status,
                f"That account has no light with the ID from step 1. It has: {names}. "
                "Go back and check you picked the right light.",
                "error",
            )
        else:
            _say(
                self.fetch_status,
                "No devices on that account. Link the app account in the Tuya project, "
                "and check the data centre matches.",
                "error",
            )

    # -- step 3: test ------------------------------------------------------
    def _test_page(self) -> QWidget:
        page = QWidget()
        self.test_button = QPushButton("Test the light")
        self.test_button.clicked.connect(self._test)
        self.test_status = _status()
        layout = QVBoxLayout(page)
        layout.addWidget(_heading("Test the light"))
        layout.addWidget(_text(
            "This connects to the light and turns it red, green, blue, then white, "
            "and then puts it back how it was. Close the Wipro app on your phone first: "
            "many lights accept only one connection at a time."
        ))
        layout.addWidget(self.test_button, 0, Qt.AlignLeft)
        layout.addWidget(self.test_status)
        layout.addStretch()
        return page

    def _test(self):
        self._apply()
        device = self.cfg.device

        def run():
            light = Light(device)
            light.remember()
            try:
                for _, rgb in TEST_COLOURS:
                    light.set(rgb)
                    time.sleep(1.0)
            finally:
                light.restore()
                light.close()
            return light.describe()

        self.test_button.setEnabled(False)
        _say(self.test_status, "Connecting and cycling colours...")
        task = Task(run, self)
        task.succeeded.connect(self._test_done)
        task.failed.connect(lambda err: self._test_done("", err))
        task.start()

    def _test_done(self, description: str, error: str = ""):
        self.test_button.setEnabled(True)
        if error:
            _say(self.test_status, error, "error")
            return
        self._tested = True
        _say(
            self.test_status,
            f"Connected ({description}). If the light changed colour, press Finish.",
            "ok",
        )
        self._refresh_nav()

    # -- navigation --------------------------------------------------------
    def _apply(self):
        d = self.cfg.device
        d.ip = self.ip.text().strip()
        d.id = self.dev_id.text().strip()
        d.version = float(self.version.currentText())
        d.local_key = self.local_key.text().strip()

    def _details_changed(self, *_):
        self._tested = False
        self._refresh_nav()

    def _go(self, index: int):
        self.pages.setCurrentIndex(index)
        self._refresh_nav()

    def _refresh_nav(self):
        index = self.pages.currentIndex()
        self.step_label.setText(f"Step {index + 1} of {self.pages.count()}")
        self.back.setVisible(index > 0)
        self.next.setText("Finish" if index == 2 else "Next")
        ready = [
            bool(self.ip.text().strip() and self.dev_id.text().strip()),
            bool(self.local_key.text().strip()),
            self._tested,
        ][index]
        self.next.setEnabled(ready)

    def _on_next(self):
        index = self.pages.currentIndex()
        if index < 2:
            self._go(index + 1)
        else:
            self._apply()
            self.finished.emit()


class SyncPage(QWidget):
    setup_requested = Signal()

    def __init__(self, cfg: Config, save, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._save = save
        self._thread: SyncThread | None = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._save)

        self.swatch = QFrame()
        self.swatch.setMinimumHeight(110)
        self.swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._paint((40, 40, 40))
        self.status = _status()
        self.toggle = QPushButton("Start syncing")
        self.toggle.setObjectName("primary")
        self.toggle.setDefault(True)
        self.toggle.clicked.connect(self._toggle)

        self.permission = QFrame()
        banner = QHBoxLayout(self.permission)
        banner.setContentsMargins(0, 0, 0, 0)
        banner.addWidget(_text(
            "<b>Screen Recording permission is off.</b> Without it macOS only shows this app "
            "your wallpaper, so the light will not follow the screen. Allow it for the app "
            "you launched this from (for example Terminal), then reopen."
        ), 1)
        allow = QPushButton("Open settings")
        allow.clicked.connect(request_screen_capture)
        banner.addWidget(allow)
        self.permission.setVisible(not screen_capture_allowed())

        s = cfg.sync
        form = _form()
        self.monitor = QComboBox()
        self.monitor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for i, m in enumerate(list_monitors(), start=1):
            self.monitor.addItem(f"Monitor {i} ({m['width']} x {m['height']})", i)
        self.monitor.setCurrentIndex(max(0, self.monitor.findData(s.monitor)))
        self.monitor.currentIndexChanged.connect(
            lambda _: self._set("monitor", self.monitor.currentData())
        )
        form.addRow("Screen", self.monitor)

        self.mode = QComboBox()
        self.mode.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.mode.addItem("Vivid: follow the colourful parts", "vivid")
        self.mode.addItem("Average: calmer, greyer", "average")
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.mode)))
        self.mode.currentIndexChanged.connect(lambda _: self._set("mode", self.mode.currentData()))
        form.addRow("Colour", self.mode)

        # (label, setting, slider position -> value, value -> slider position)
        form.addRow("Brightness", self._slider(
            "gamma", lambda x: 1.0 - 0.8 * x / 100, lambda v: (1.0 - v) / 0.8 * 100))
        form.addRow("Dark screen level", self._slider(
            "min_brightness", lambda x: 0.6 * x / 100, lambda v: v / 0.6 * 100))
        form.addRow("Colour strength", self._slider(
            "saturation", lambda x: 0.5 + 1.5 * x / 100, lambda v: (v - 0.5) / 1.5 * 100))
        form.addRow("Smoothness", self._slider(
            "smoothing", lambda x: x / 100, lambda v: v * 100))
        form.addRow("Speed", self._slider(
            "fps", lambda x: 5 + 25 * x / 100, lambda v: (v - 5) / 25 * 100))

        other = QPushButton("Set up a different light")
        other.setFlat(True)
        other.clicked.connect(self.setup_requested.emit)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.addWidget(self.permission)
        layout.addWidget(self.swatch, 1)
        layout.addWidget(self.toggle)
        layout.addWidget(self.status)
        layout.addSpacing(8)
        layout.addLayout(form)
        layout.addSpacing(8)
        layout.addWidget(other, 0, Qt.AlignRight)

    def _slider(self, key: str, to_value, to_position) -> QSlider:
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(int(round(min(100, max(0, to_position(getattr(self.cfg.sync, key)))))))
        slider.valueChanged.connect(lambda x: self._set(key, round(to_value(x), 3)))
        return slider

    def _set(self, key: str, value):
        setattr(self.cfg.sync, key, value)  # the running engine reads this on its next frame
        self._save_timer.start()

    def _paint(self, rgb):
        r, g, b = (int(round(c)) for c in rgb)
        self.swatch.setStyleSheet(f"background: rgb({r},{g},{b}); border-radius: 12px;")

    def running(self) -> bool:
        return self._thread is not None

    def _toggle(self):
        if self.running():
            self.stop()
        else:
            self.start()

    def start(self):
        if self.running():
            return
        self.permission.setVisible(not screen_capture_allowed())
        _say(self.status, "Connecting to the light...")
        self.toggle.setText("Stop")
        thread = SyncThread(self.cfg, self)
        thread.colour.connect(self._paint)
        thread.message.connect(lambda text: _say(self.status, text))
        thread.failed.connect(lambda text: _say(self.status, text, "error"))
        thread.finished.connect(lambda: self._stopped(thread))
        self._thread = thread
        thread.start()

    def stop(self, wait: bool = False):
        thread = self._thread
        if not thread:
            return
        self.toggle.setEnabled(False)
        thread.stop()
        if wait:
            thread.wait(8000)

    def _stopped(self, thread: SyncThread):
        if self._thread is thread:
            self._thread = None
        thread.deleteLater()
        self.toggle.setEnabled(True)
        self.toggle.setText("Start syncing")
        if "color: #c62828" not in self.status.styleSheet():
            _say(self.status, "Stopped. The light is back to how it was.")


class MainWindow(QMainWindow):
    def __init__(self, cfg: Config, path: Path, notice: str = ""):
        super().__init__()
        self.cfg = cfg
        self.path = path
        self.setWindowTitle("Wipro Light Sync")
        self.resize(560, 620)

        self.wizard = SetupWizard(cfg)
        self.sync_page = SyncPage(cfg, self.save)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.wizard)
        self.stack.addWidget(self.sync_page)
        self.setCentralWidget(self.stack)

        self.wizard.finished.connect(self._setup_done)
        self.sync_page.setup_requested.connect(self._show_setup)

        d = cfg.device
        if d.id and d.ip and d.local_key:
            self.stack.setCurrentWidget(self.sync_page)
            _say(self.sync_page.status, notice or "Ready.")
        elif notice:
            _say(self.wizard.scan_status, notice, "error")

    def save(self):
        try:
            config_mod.save(self.cfg, self.path)
        except OSError as exc:
            _say(self.sync_page.status, f"Could not save settings: {exc}", "error")

    def _setup_done(self):
        self.save()
        self.stack.setCurrentWidget(self.sync_page)
        self.sync_page.start()

    def _show_setup(self):
        self.sync_page.stop(wait=True)
        self.wizard._go(0)
        self.stack.setCurrentWidget(self.wizard)

    def closeEvent(self, event):
        self.sync_page.stop(wait=True)  # lets the light be restored before we exit
        if self.sync_page._save_timer.isActive():
            self.save()
        super().closeEvent(event)


def _check_qt_plugins() -> None:
    """Qt silently skips plugin files that carry the macOS "hidden" flag, then
    aborts with an unhelpful message. Some Macs apply that flag to everything
    inside dot-folders such as .venv, which is why start.sh keeps the
    environment in a plain `venv` folder. Explain that instead of crashing."""
    if sys.platform != "darwin":
        return
    import PySide6

    plugin = Path(PySide6.__file__).parent / "Qt" / "plugins" / "platforms" / "libqcocoa.dylib"
    try:
        hidden = bool(os.lstat(plugin).st_flags & stat.UF_HIDDEN)
    except OSError:
        return
    if hidden:
        raise ConfigError(
            "macOS has hidden the files of this Python environment, so the window "
            "cannot open. Start the app with ./start.sh, which keeps its environment "
            "in a folder macOS leaves alone."
        )


def run_app(path: Path = config_mod.DEFAULT_PATH) -> int:
    _check_qt_plugins()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Wipro Light Sync")
    apply_style(app)
    notice = ""
    try:
        cfg = config_mod.load(path, need_device=False)
    except ConfigError as exc:
        cfg = Config()
        notice = f"Ignoring the saved settings: {exc}"
    window = MainWindow(cfg, path, notice)
    window.show()

    # Ctrl-C in the terminal should close the window properly, so the light is
    # restored. Python only sees signals while its own code runs, hence the timer.
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: app.closeAllWindows())
    wake = QTimer()
    wake.timeout.connect(lambda: None)
    wake.start(200)
    return app.exec()
