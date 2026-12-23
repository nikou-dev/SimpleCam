from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from modules.ui.buttons import ICON_BUTTONS, Buttons, Choice
from modules.ui.theme import styled

SLIDER = """
QSlider { height: 20px; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: {pressed}; }
QSlider::sub-page:horizontal { height: 4px; border-radius: 2px; background: {icon}; }
QSlider::sub-page:horizontal:disabled { background: {dim}; }
QSlider::handle:horizontal { width: 12px; margin: -4px 0; border-radius: 6px; background: {icon}; }
QSlider::handle:horizontal:disabled { background: {dim}; }
"""
CARD = SLIDER + """
QFrame#card { background: {card}; border: 1px solid {card edge}; border-radius: 8px; }
QLabel { color: {faint text}; }
QLabel:disabled { color: {dim}; }
QFrame#choice { background: {field}; border: 1px solid {card edge}; border-radius: 7px; }
QToolButton { color: {faint text}; border: none; border-radius: 5px; padding: 4px 12px; }
QToolButton:hover { color: {icon}; }
QToolButton:checked { background: {pressed}; color: {icon}; }
QToolButton:disabled { color: {dim}; }
"""
QUALITIES = {"720p, 30 fps": (1280, 720, 30), "720p, 60 fps": (1280, 720, 60),
             "1080p, 30 fps": (1920, 1080, 30), "1080p, 60 fps": (1920, 1080, 60)}


class Toolbar(Buttons):
    """How the picture is turned, and the start / stop button."""
    style_sheet = ICON_BUTTONS + """
    QToolButton#play { background: {play}; border-radius: 20px; padding: 9px; }
    QToolButton#play:hover { background: {play hover}; }
    QLabel#live { color: {good}; font-weight: 600; }
    QLabel#stopped { color: {faint text}; font-weight: 600; }
    QLabel#stats { color: {faint text}; }
    """

    def __init__(self, actions):
        super().__init__(actions)
        tools = QHBoxLayout()
        for name, icon in (("Rotate left", "rotate-left"), ("Rotate right", "rotate-right"),
                           ("Lock rotation", "unlock"), ("Mirror", "mirror"), ("Flip", "flip"),
                           ("Fill the frame", "fill")):
            tools.addWidget(self.button(name, icon))
        tools.addStretch()

        play = self.button("Start / Stop", "start")
        play.setObjectName("play")

        self.live = QLabel()
        self.stats = QLabel()
        self.stats.setObjectName("stats")
        right = QHBoxLayout()
        right.addSpacing(12)
        right.addWidget(self.live)
        right.addSpacing(6)
        right.addWidget(self.stats)
        right.addStretch()
        right.addWidget(self.button("Settings", "settings"))
        right.addWidget(self.button("Full screen", "full-screen"))

        # Equal sides keep the button in the middle.
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(tools, 0, 0)
        layout.addWidget(play, 0, 1)
        layout.addLayout(right, 0, 2)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(2, 1)
        self.set_live(False)
        self.apply_theme()

    def set_live(self, live):
        self.set_icon("Start / Stop", "stop" if live else "start")
        self.live.setText("● Live" if live else "Stopped")
        self.live.setObjectName("live" if live else "stopped")
        self.apply_theme()  # the color goes by the name

    def show_view(self, view):
        locked = view.lock >= 0
        self.set_icon("Lock rotation", "lock" if locked else "unlock", locked)
        self.set_icon("Mirror", "mirror", view.mirror)
        self.set_icon("Flip", "flip", view.flip)
        self.set_icon("Fill the frame", "fill", view.fill)


class PhoneControls(QFrame):
    """The camera of the phone. What the phone doesn't have is switched off."""
    changed = Signal(dict)
    quality_picked = Signal(str)

    def __init__(self, quality):
        super().__init__()
        self.setObjectName("card")
        self.state = {}
        self.camera = Choice({"back": "Back", "front": "Front"})
        self.camera.picked.connect(lambda camera: self.changed.emit({"camera": camera}))
        self.light = Choice({"off": "Off", "on": "On"})
        self.light.picked.connect(lambda light: self.changed.emit({"light": light == "on"}))
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setMinimumWidth(120)
        self.zoom.setFocusPolicy(Qt.NoFocus)
        self.zoom.setAccessibleName("Zoom")
        self.zoom.valueChanged.connect(self.zoomed)
        self.zoom_label = QLabel("1.0x")
        self.zoom_label.setFixedWidth(38)
        self.zoom_timer = QTimer(self, singleShot=True, interval=40)  # dragging would send a lot
        self.zoom_timer.timeout.connect(lambda: self.changed.emit({"zoom": self.zoom.value() / 100}))
        self.settling = QTimer(self, singleShot=True, interval=500)  # older answers would pull the slider back
        self.quality = QComboBox()
        self.quality.addItems(QUALITIES)
        self.quality.setCurrentText(quality)
        self.quality.setFocusPolicy(Qt.NoFocus)
        self.quality.textActivated.connect(self.quality_picked)

        zoom = QWidget()
        inside = QHBoxLayout(zoom)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.zoom, 1)
        inside.addWidget(self.zoom_label)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(28)
        self.parts = {}
        for name, control, stretch in (("Camera", self.camera, 0), ("Light", self.light, 0), ("Zoom", zoom, 1),
                                       ("Quality", self.quality, 0)):
            part = self.parts[name] = QWidget()
            column = QVBoxLayout(part)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(6)
            column.addWidget(QLabel(name))
            column.addWidget(control, 1, Qt.AlignVCenter)
            layout.addWidget(part, stretch)
        self.show_state({})
        self.apply_theme()

    def apply_theme(self):
        self.setStyleSheet(styled(CARD))

    def show_state(self, state):
        self.state = state
        cameras = state.get("cameras")
        self.parts["Camera"].setEnabled(isinstance(cameras, list) and len(cameras) > 1)
        self.camera.choose(state.get("camera") if isinstance(state.get("camera"), str) else "")
        self.parts["Light"].setEnabled(isinstance(state.get("light"), bool))
        self.light.choose("on" if state.get("light") is True else "off")
        zoom, low, high = (number(state.get(name)) for name in ("zoom", "zoom_min", "zoom_max"))
        possible = bool(zoom and low and high and high > low)
        self.parts["Zoom"].setEnabled(possible)
        if possible and not (self.zoom.isSliderDown() or self.zoom_timer.isActive() or self.settling.isActive()):
            self.zoom.blockSignals(True)
            self.zoom.setRange(round(low * 100), round(high * 100))
            self.zoom.setValue(round(zoom * 100))
            self.zoom.blockSignals(False)
            self.zoom_label.setText(f"{self.zoom.value() / 100:.1f}x")

    def zoomed(self, value):
        self.zoom_label.setText(f"{value / 100:.1f}x")
        self.settling.start()
        if not self.zoom_timer.isActive():
            self.zoom_timer.start()

    def switch_camera(self):
        if self.parts["Camera"].isEnabled():
            self.changed.emit({"camera": "back" if self.state.get("camera") == "front" else "front"})

    def switch_light(self):
        if self.parts["Light"].isEnabled():
            self.changed.emit({"light": not self.state["light"]})


def number(value):
    """A sensible number from the phone, or None."""
    fine = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= 1000
    return value if fine else None
