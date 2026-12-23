import os
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

from modules.core.decoder import Decoder, View
from modules.core.driver import Driver, installed
from modules.core.network import Server
from modules.core.version import VERSION
from modules.ui.buttons import ICON_BUTTONS, TEXT_BUTTON
from modules.ui.connect import ConnectScreen
from modules.ui.controls import QUALITIES, PhoneControls, Toolbar
from modules.ui.preview import Preview
from modules.ui.settings import SettingsDialog, load_keys, load_options, new_code, remember
from modules.ui.theme import icon, set_theme, styled, tint_title_bar

INSTALLER = Path(__file__).resolve().parents[3] / "driver" / "install.bat"
STYLE = ICON_BUTTONS + TEXT_BUTTON + """
QLabel#about, QLabel#battery { color: {faint text}; }
QLabel#dot { color: {good}; }
QFrame#notice { background: {card}; border: 1px solid {accent}; border-radius: 8px; }
"""


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SimpleCam")
        self.options = load_options()
        self.setMinimumSize(780, 560)
        self.resize(1000, 740)
        self.restoreGeometry(QByteArray.fromBase64(self.options["window"].encode()))
        self.view = View(*(self.options[name] for name in View._fields))
        self.full_screen = self.was_maximized = False

        self.decoder = Decoder(Driver())
        self.decoder.view = self.view
        self.server = Server(self.options["code"], self)
        port = self.server.listen()

        self.actions_by_name = {
            "Start / Stop": lambda: self.set_live(not self.decoder.live),
            "Rotate left": lambda: self.change_view(turns=(self.view.turns + 3) % 4),
            "Rotate right": lambda: self.change_view(turns=(self.view.turns + 1) % 4),
            "Lock rotation": lambda: self.change_view(lock=-1 if self.view.lock >= 0 else self.decoder.phone_turns),
            "Mirror": lambda: self.change_view(mirror=not self.view.mirror),
            "Flip": lambda: self.change_view(flip=not self.view.flip),
            "Fill the frame": lambda: self.change_view(fill=not self.view.fill),
            "Switch camera": lambda: self.controls.switch_camera(),
            "Light on / off": lambda: self.controls.switch_light(),
            "Full screen": lambda: self.set_full_screen(not self.full_screen),
            "Settings": self.open_settings,
        }
        self.shortcuts = {}
        for name in self.actions_by_name:
            shortcut = self.shortcuts[name] = QShortcut(self)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(lambda name=name: self.pressed(name))
        self.escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self.escape.activated.connect(lambda: self.set_full_screen(False))
        self.escape.setEnabled(False)

        self.connect_screen = ConnectScreen(port, self.options["code"])
        self.connect_screen.new_code.connect(self.renew_code)
        if not port:
            self.connect_screen.set_status("Windows doesn't let SimpleCam use the network")
        self.preview = Preview()
        self.preview.set_ambient(self.options["ambient"])
        self.toolbar = Toolbar(self.actions_by_name)
        self.toolbar.show_view(self.view)
        self.controls = PhoneControls(self.options["quality"])
        self.camera_screen = QWidget()
        camera = QVBoxLayout(self.camera_screen)
        camera.setContentsMargins(0, 0, 0, 0)
        camera.setSpacing(9)
        camera.addWidget(self.preview, 1)
        camera.addWidget(self.toolbar)
        camera.addWidget(self.controls)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.connect_screen)
        self.pages.addWidget(self.camera_screen)

        self.notice = self.make_notice()
        self.bottom = self.make_bottom()
        layout = QVBoxLayout(self)
        layout.addWidget(self.notice)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.bottom)
        self.normal_margins = layout.contentsMargins()

        self.server.connected.connect(self.phone_connected)
        self.server.disconnected.connect(self.phone_gone)
        self.server.state.connect(self.phone_state)
        self.server.video.connect(self.decoder.push)
        self.decoder.lost.connect(lambda: self.server.say({"type": "keyframe"}))
        self.decoder.pictures.connect(self.show_picture)
        self.decoder.stats.connect(self.show_stats)
        self.controls.changed.connect(lambda changes: self.server.set(**changes))
        self.controls.quality_picked.connect(self.set_quality)
        self.preview.double_clicked.connect(self.actions_by_name["Full screen"])

        self.keys = load_keys()
        self.apply_keys()
        self.apply_theme()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        self.show_phone(False)

    def make_notice(self):
        """The bar that says the camera driver is missing."""
        notice = QFrame()
        notice.setObjectName("notice")
        text = QLabel("The camera driver is not installed, so other apps can't see SimpleCam yet.")
        install = self.text_button("Install driver", self.install_driver)
        layout = QHBoxLayout(notice)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.addWidget(text, 1)
        layout.addWidget(install)
        notice.setHidden(installed())
        return notice

    def make_bottom(self):
        bottom = QWidget()
        self.dot = QLabel("●")
        self.dot.setObjectName("dot")
        self.phone_name = QLabel()
        self.phone_name.setTextFormat(Qt.PlainText)
        self.battery = QLabel()
        self.battery.setObjectName("battery")
        status = QHBoxLayout()
        for part in (self.dot, self.phone_name, self.battery):
            status.addWidget(part)
        about = QLabel(f"SimpleCam {VERSION}")
        about.setObjectName("about")
        self.disconnect_button = self.text_button("  Disconnect", self.server.disconnect_phone)
        self.disconnect_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.settings_button = QToolButton()
        self.settings_button.setIconSize(QSize(20, 20))
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setFocusPolicy(Qt.NoFocus)
        self.settings_button.clicked.connect(self.open_settings)
        right = QHBoxLayout()
        right.addWidget(self.disconnect_button)
        right.addWidget(self.settings_button)
        # Equal sides keep the version in the middle.
        layout = QGridLayout(bottom)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.addLayout(status, 0, 0, Qt.AlignLeft)
        layout.addWidget(about, 0, 1)
        layout.addLayout(right, 0, 2, Qt.AlignRight)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(2, 1)
        return bottom

    @staticmethod
    def text_button(text, action):
        button = QToolButton()
        button.setObjectName("text")
        button.setText(text)
        button.setFocusPolicy(Qt.NoFocus)
        button.clicked.connect(lambda: action())
        return button

    # The phone

    def show_phone(self, there):
        self.pages.setCurrentWidget(self.camera_screen if there else self.connect_screen)
        for part in (self.dot, self.phone_name, self.battery, self.disconnect_button):
            part.setVisible(there)
        self.settings_button.setVisible(not there)

    def phone_connected(self, hello):
        name = " ".join(str(hello.get("name") or "phone").split())[:40]
        self.phone_name.setText(f"Connected to {name}")
        self.battery.clear()
        self.toolbar.stats.clear()
        self.preview.clear()
        self.controls.show_state({})
        self.show_phone(True)
        self.set_live(self.options["start"])
        self.set_quality(self.options["quality"])

    def phone_state(self, state):
        self.controls.show_state(state)
        battery = state.get("battery")
        fine = type(battery) in (int, float) and 0 <= battery <= 100
        self.battery.setText(f"Battery {battery:.0f}%" if fine else "")

    def phone_gone(self, on_purpose):
        self.set_full_screen(False)
        self.decoder.live = False
        self.decoder.reset()
        self.preview.clear()
        if on_purpose:
            self.connect_screen.set_status()
        else:
            self.connect_screen.set_status("Lost the phone. Waiting for it to come back")
        self.show_phone(False)

    def set_quality(self, quality):
        self.options["quality"] = quality
        remember(quality=quality)
        width, height, fps = QUALITIES[quality]
        self.server.set(width=width, height=height, fps=fps)

    # The picture

    def show_picture(self):
        self.decoder.preview_size = self.preview.pixels()
        picture = self.decoder.take()
        if picture and self.server.phone:
            self.preview.show_picture(picture)

    def show_stats(self, width, height, fps):
        self.toolbar.stats.setText(f"{width} x {height}, {fps} fps")

    def set_live(self, live):
        self.decoder.live = live
        if not live:
            self.decoder.driver.stop()
        self.toolbar.set_live(live)
        self.preview.set_live(live)

    def change_view(self, **changes):
        self.view = self.decoder.view = self.view._replace(**changes)
        self.toolbar.show_view(self.view)
        remember(**self.view._asdict())

    def set_full_screen(self, full):
        if full == self.full_screen or full and not self.server.phone:
            return
        self.full_screen = full
        self.escape.setEnabled(full)
        for part in (self.toolbar, self.controls, self.bottom):
            part.setHidden(full)
        self.notice.setHidden(full or installed())
        if full:
            self.was_maximized = self.isMaximized()
            self.layout().setContentsMargins(0, 0, 0, 0)
            self.showFullScreen()
        else:
            self.layout().setContentsMargins(self.normal_margins)
            self.showMaximized() if self.was_maximized else self.showNormal()

    # The window

    def pressed(self, name):
        if self.server.phone or name == "Settings":
            self.actions_by_name[name]()

    def install_driver(self):
        if INSTALLER.exists():
            os.startfile(INSTALLER)
        else:
            QMessageBox.warning(self, "SimpleCam", "The driver installer is missing. Run SimpleCam-Setup again.")

    def renew_code(self):
        self.server.code = self.options["code"] = new_code()
        remember(code=self.server.code)
        self.connect_screen.set_code(self.server.code)

    def open_settings(self):
        self.set_full_screen(False)
        dialog = SettingsDialog(self.keys, self.options, self)
        if not dialog.exec():
            return
        self.options.update(dialog.options())
        self.keys = dialog.keys()
        self.preview.set_ambient(self.options["ambient"])
        self.apply_keys()
        set_theme(self.options["theme"])
        self.apply_theme()

    def apply_keys(self):
        for name, key in self.keys.items():
            self.shortcuts[name].setKey(QKeySequence(key))
        self.toolbar.show_keys(self.keys)
        for name, part in (("Switch camera", self.controls.camera), ("Light on / off", self.controls.light)):
            key = QKeySequence(self.keys[name]).toString(QKeySequence.NativeText)
            part.setToolTip(f"{name} ({key})" if key else name)

    def apply_theme(self):
        self.setStyleSheet(styled(STYLE))
        for part in (self.toolbar, self.controls, self.connect_screen):
            part.apply_theme()
        self.disconnect_button.setIcon(icon("disconnect"))
        self.settings_button.setIcon(icon("settings"))
        tint_title_bar(self)

    def come_forward(self):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and not self.full_screen:
            self.notice.setHidden(installed())  # maybe it was just installed

    def showEvent(self, event):
        super().showEvent(event)
        tint_title_bar(self)

    def closeEvent(self, event):
        self.set_full_screen(False)
        remember(window=bytes(self.saveGeometry().toBase64()).decode())
        self.server.close()
        self.decoder.close()
        super().closeEvent(event)
