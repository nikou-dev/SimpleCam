from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QToolButton, QWidget

from modules.ui.theme import icon as load_icon, styled

ICON_BUTTONS = """
QToolButton { border: none; border-radius: 6px; padding: 7px; }
QToolButton:hover { background: {hover}; }
QToolButton:pressed { background: {pressed}; }
"""
TEXT_BUTTON = """
QToolButton#text { background: {button}; color: {icon}; padding: 7px 12px; }
QToolButton#text:hover { background: {hover}; }
QToolButton#text:pressed { background: {pressed}; }
QToolButton#text:disabled { color: {dim}; }
"""


class Buttons(QWidget):
    """Icon buttons for actions, with the key in the tooltip."""
    style_sheet = ICON_BUTTONS

    def __init__(self, actions):
        super().__init__()
        self.actions_by_name = actions
        self.buttons = {}
        self.icons = {}

    def apply_theme(self):
        self.setStyleSheet(styled(self.style_sheet))
        for name, (icon, on) in self.icons.items():
            self.set_icon(name, icon, on)

    def button(self, name, icon):
        button = self.buttons[name] = QToolButton()
        button.setIconSize(QSize(20, 20))
        button.setAccessibleName(name)
        # A focused button would react to Space on top of the shortcut.
        button.setFocusPolicy(Qt.NoFocus)
        button.clicked.connect(lambda: self.actions_by_name[name]())
        self.set_icon(name, icon)
        return button

    def set_icon(self, name, icon, on=False):
        self.icons[name] = icon, on
        self.buttons[name].setIcon(load_icon(icon, on))

    def show_keys(self, keys):
        for name, button in self.buttons.items():
            key = QKeySequence(keys.get(name, "")).toString(QKeySequence.NativeText)
            button.setToolTip(f"{name} ({key})" if key else name)


class Choice(QFrame):
    """A few options next to each other, one of them chosen."""
    picked = Signal(str)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("choice")
        self.group = QButtonGroup(self)
        self.buttons = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        for value, text in options.items():
            button = self.buttons[value] = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(lambda _, value=value: self.picked.emit(value))
            self.group.addButton(button)
            layout.addWidget(button)

    def choose(self, value):
        if value in self.buttons:
            self.buttons[value].setChecked(True)
