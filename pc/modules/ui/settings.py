"""Keybinds and options: the defaults, the saved file and the window to change them."""
import json
import os
import re
import secrets
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QKeySequenceEdit,
                               QLabel, QLineEdit, QMessageBox, QVBoxLayout)

from modules.ui.controls import QUALITIES
from modules.ui.theme import THEMES, styled, tint_title_bar

SETTINGS = Path(os.environ["LOCALAPPDATA"]) / "SimpleCam" / "settings.json"
OLD_SETTINGS = SETTINGS.parent.parent / "PhoneWebcam" / "settings.json"  # from before 1.1
DEFAULT_KEYS = {
    "Start / Stop": "Space",
    "Rotate left": "Shift+R",
    "Rotate right": "R",
    "Lock rotation": "L",
    "Mirror": "M",
    "Flip": "V",
    "Fill the frame": "C",
    "Switch camera": "S",
    "Light on / off": "T",
    "Full screen": "F",
    "Settings": "Ctrl+,",
}
DEFAULT_OPTIONS = {"theme": "System", "ambient": True, "start": True, "quality": "720p, 30 fps",
                   "turns": 0, "lock": -1, "mirror": False, "flip": False, "fill": False,
                   "code": "",  # what a phone has to know to connect
                   "window": ""}  # its size and place
COLUMNS = (
    {
        "Appearance": ["Theme", "Ambient mode"],
        "Webcam": ["Start when a phone connects", "Start / Stop", "Switch camera", "Light on / off"],
    },
    {
        "Picture": ["Rotate left", "Rotate right", "Lock rotation", "Mirror", "Flip", "Fill the frame"],
        "General": ["Full screen", "Settings"],
    },
)
STYLE = """
QLabel#heading { font-size: 15px; font-weight: 600; }
QLabel#hint { color: {faint text}; }
QFrame#card { background: {card}; border: 1px solid {card edge}; border-radius: 8px; }
QFrame#line { background: {card edge}; border: none; }
QKeySequenceEdit QLineEdit { background: {field}; border: 1px solid {card edge}; border-radius: 5px; padding: 4px 8px; }
QKeySequenceEdit QLineEdit:hover { border-color: {dim}; }
QKeySequenceEdit QLineEdit:focus { border-color: {accent}; }
"""


def read():
    """What is in the file; a missing or broken one counts as empty."""
    try:
        file = SETTINGS if SETTINGS.exists() else OLD_SETTINGS
        saved = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def load_keys():
    saved = read().get("keybinds")
    if not isinstance(saved, dict):
        saved = {}
    # An action added since the file was saved gets no key if its default is already taken.
    return {name: saved[name] if isinstance(saved.get(name), str) else "" if key in saved.values() else key
            for name, key in DEFAULT_KEYS.items()}


def load_options():
    saved = read()
    options = {name: saved[name] if type(saved.get(name)) is type(default) else default
               for name, default in DEFAULT_OPTIONS.items()}
    if options["theme"] not in THEMES:
        options["theme"] = "System"
    if options["quality"] not in QUALITIES:
        options["quality"] = DEFAULT_OPTIONS["quality"]
    options["turns"] %= 4
    options["lock"] = max(-1, min(options["lock"], 3))
    if not re.fullmatch(r"\d{6}", options["code"], re.ASCII):
        options["code"] = new_code()
        remember(code=options["code"])
    return options


def new_code():
    return f"{secrets.randbelow(1000000):06}"


def remember(**changes):
    """Save something the user didn't ask to save, so a problem is not worth a message."""
    try:
        save(**changes)
    except OSError:
        pass


def save(**changes):
    """Everything else in the file stays."""
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps({**read(), **changes}, indent=2), encoding="utf-8")


class KeyEdit(QKeySequenceEdit):
    def __init__(self, key):
        super().__init__(QKeySequence(key))
        self.setMaximumSequenceLength(1)
        self.setFixedWidth(140)
        self.findChild(QLineEdit).setPlaceholderText("None")

    # A clear button in every box all the time would be a lot to look at.
    def enterEvent(self, event):
        self.setClearButtonEnabled(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setClearButtonEnabled(False)
        super().leaveEvent(event)


class SettingsDialog(QDialog):
    def __init__(self, keys, options, parent):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setFocusPolicy(Qt.ClickFocus)
        self.setStyleSheet(styled(STYLE))
        self.theme = QComboBox()
        self.theme.addItems(THEMES)
        self.theme.setFixedWidth(140)
        self.ambient = QCheckBox()
        self.ambient.setToolTip("Fills the space around the video with a soft glow of its colors")
        self.start = QCheckBox()
        self.start.setToolTip("Otherwise the webcam stays off until you press Start")
        for check in (self.ambient, self.start):
            check.setFocusPolicy(Qt.NoFocus)
        self.show_options(options)
        self.edits = {name: KeyEdit(key) for name, key in keys.items()}
        self.controls = {"Theme": self.theme, "Ambient mode": self.ambient,
                         "Start when a phone connects": self.start, **self.edits}

        columns = QHBoxLayout()
        columns.setSpacing(28)
        for sections in COLUMNS:
            column = QVBoxLayout()
            column.setSpacing(8)
            for title, names in sections.items():
                heading = QLabel(title)
                heading.setObjectName("heading")
                column.addWidget(heading)
                column.addWidget(self.card(names))
                column.addSpacing(14)
            column.addStretch()
            columns.addLayout(column, 1)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel
                               | QDialogButtonBox.RestoreDefaults)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        box.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self.restore_defaults)
        for button in box.buttons():
            button.setFocusPolicy(Qt.NoFocus)

        hint = QLabel("To change a key, click its box and press the new one.")
        hint.setObjectName("hint")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.addWidget(hint)
        layout.addSpacing(14)
        layout.addLayout(columns)
        layout.addWidget(box)
        self.setMinimumWidth(780)
        self.setFocus()  # so a stray key press doesn't rebind the first action

    def showEvent(self, event):
        super().showEvent(event)
        tint_title_bar(self)

    def card(self, names):
        """The settings of one section, with a line between them."""
        card = QFrame()
        card.setObjectName("card")
        rows = QVBoxLayout(card)
        rows.setContentsMargins(16, 6, 12, 6)
        rows.setSpacing(6)
        for name in names:
            if rows.count():
                line = QFrame()
                line.setObjectName("line")
                line.setFixedHeight(1)
                rows.addWidget(line)
            row = QHBoxLayout()
            row.addWidget(QLabel(name))
            row.addStretch()
            row.addWidget(self.controls[name])
            rows.addLayout(row)
        return card

    def keys(self):
        return {name: edit.keySequence().toString() for name, edit in self.edits.items()}

    def options(self):
        return {"theme": self.theme.currentText(), "ambient": self.ambient.isChecked(),
                "start": self.start.isChecked()}

    def show_options(self, options):
        self.theme.setCurrentText(options["theme"])
        self.ambient.setChecked(options["ambient"])
        self.start.setChecked(options["start"])

    def restore_defaults(self):
        self.show_options(DEFAULT_OPTIONS)
        for name, key in DEFAULT_KEYS.items():
            self.edits[name].setKeySequence(QKeySequence(key))

    def accept(self):
        used = {}
        for name, key in self.keys().items():
            if key and key in used:
                QMessageBox.warning(self, "Settings", f"{key} is used by both {used[key]} and {name}.")
                return
            used[key] = name
        try:
            save(keybinds=self.keys(), **self.options())
        except OSError as problem:
            QMessageBox.critical(self, "Settings", f"Couldn't save the settings:\n{problem}")
            return
        super().accept()
