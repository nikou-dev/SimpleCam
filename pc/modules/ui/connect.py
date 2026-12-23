from pathlib import Path

import segno
from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from modules.core.network import addresses
from modules.ui.buttons import ICON_BUTTONS
from modules.ui.theme import icon, styled

STYLE = ICON_BUTTONS + """
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#step { color: {faint text}; font-size: 13px; }
QLabel#number { background: {button}; color: {icon}; border-radius: 12px; font-weight: 600; }
QLabel#name { color: {faint text}; }
QLabel#value { font-size: 17px; font-weight: 600; }
QLabel#manual { font-size: 15px; font-weight: 600; }
QToolButton { padding: 4px; }
QLabel#status { color: {faint text}; }
QLabel#problem { color: {accent}; }
QFrame#card { background: {card}; border: 1px solid {card edge}; border-radius: 12px; }
QFrame#line { background: {card edge}; border: none; }
"""
STEPS = ("Open SimpleCam on your phone", "Connect the phone to the same Wi-Fi as this PC", "Scan this code")
QR_SIZE = 272
ICON = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"


class QrCode(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(QR_SIZE, QR_SIZE)
        self.setAccessibleName("QR code to connect the phone")
        self.rows = []

    def show_text(self, text):
        self.rows = [bytes(row) for row in segno.make(text, error="m", micro=False).matrix]
        self.update()

    def paintEvent(self, _):
        # Always dark on white, because some scanners can't read it the other way around.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(Qt.white)
        painter.drawRoundedRect(self.rect(), 10, 10)
        if not self.rows:
            return
        painter.setRenderHint(QPainter.Antialiasing, False)
        # Whole pixels keep the squares sharp.
        scale = self.devicePixelRatioF()
        side = int(self.width() * scale)
        square = side // (len(self.rows) + 8)
        margin = (side - square * len(self.rows)) // 2
        painter.scale(1 / scale, 1 / scale)
        for y, row in enumerate(self.rows):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(QRect(margin + x * square, margin + y * square, square, square),
                                     QColor("#17171d"))


class Dots(QWidget):
    """Shows that the app is waiting."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(30, 10)
        self.step = 0
        self.timer = QTimer(self, interval=400)
        self.timer.timeout.connect(self.next)

    def showEvent(self, _):
        self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def next(self):
        self.step = (self.step + 1) % 3
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        for i in range(3):
            color = QColor("#ffc21a")
            color.setAlphaF(1 if i == self.step else 0.3)
            painter.setBrush(color)
            painter.drawEllipse(2 + i * 10, 2, 6, 6)


class ConnectScreen(QWidget):
    new_code = Signal()

    def __init__(self, port, code):
        super().__init__()
        self.port, self.code = port, code
        self.hosts = None
        self.qr = QrCode()

        title = self.text("Connect your phone", "title")
        steps = QGridLayout()
        steps.setHorizontalSpacing(12)
        steps.setVerticalSpacing(12)
        for row, step in enumerate(STEPS):
            number = self.text(str(row + 1), "number")
            number.setFixedSize(24, 24)
            number.setAlignment(Qt.AlignCenter)
            steps.addWidget(number, row, 0)
            steps.addWidget(self.text(step, "step"), row, 1)
        steps.setColumnStretch(1, 1)

        line = QFrame()
        line.setObjectName("line")
        line.setFixedHeight(1)
        self.address = self.text("", "value")
        self.address.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.code_label = self.text("", "value")
        self.code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        manual = QGridLayout()
        manual.setHorizontalSpacing(12)
        manual.setVerticalSpacing(2)
        for column, (name, value) in enumerate((("Address", self.address), ("Code", self.code_label))):
            manual.addWidget(self.text(name, "name"), 0, column)
            manual.addWidget(value, 1, column)
        manual.setColumnMinimumWidth(0, 150)
        self.renew = QToolButton()
        self.renew.setIconSize(QSize(18, 18))
        self.renew.setFocusPolicy(Qt.NoFocus)
        self.renew.setAccessibleName("New code")
        self.renew.setToolTip("New code\nPhones that connected before have to scan the QR code again")
        self.renew.clicked.connect(self.new_code)
        manual.addWidget(self.renew, 1, 2)
        manual.setColumnStretch(3, 1)

        side = QVBoxLayout()
        side.setSpacing(0)
        side.addWidget(title)
        side.addSpacing(18)
        side.addLayout(steps)
        side.addSpacing(20)
        side.addWidget(line)
        side.addSpacing(14)
        side.addWidget(self.text("Manual connection", "manual"))
        side.addSpacing(8)
        side.addLayout(manual)
        side.addStretch()

        card = QFrame()
        card.setObjectName("card")
        inside = QHBoxLayout(card)
        inside.setContentsMargins(28, 28, 32, 28)
        inside.setSpacing(32)
        inside.addWidget(self.qr, 0, Qt.AlignTop)
        inside.addLayout(side, 1)
        card.setFixedWidth(700)

        self.status = self.text("", "status")
        waiting = QHBoxLayout()
        waiting.addStretch()
        waiting.addWidget(Dots())
        waiting.addWidget(self.status)
        waiting.addStretch()

        layout = QVBoxLayout(self)
        logo = QLabel()
        logo.setPixmap(QIcon(str(ICON)).pixmap(QSize(64, 64), self.devicePixelRatioF()))
        layout.addStretch()
        layout.addWidget(logo, 0, Qt.AlignHCenter)
        layout.addSpacing(18)
        layout.addWidget(card, 0, Qt.AlignHCenter)
        layout.addSpacing(18)
        layout.addLayout(waiting)
        layout.addStretch()

        self.timer = QTimer(self, interval=4000)  # the network can change while this is open
        self.timer.timeout.connect(self.refresh)
        self.set_status()
        self.apply_theme()

    @staticmethod
    def text(text, name):
        label = QLabel(text)
        label.setObjectName(name)
        return label

    def showEvent(self, _):
        self.refresh()
        self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def apply_theme(self):
        self.setStyleSheet(styled(STYLE))
        self.renew.setIcon(icon("refresh"))

    def set_status(self, text="Waiting for the phone"):
        self.status.setText(text)

    def set_code(self, code):
        self.code = code
        self.hosts = None
        self.refresh()

    def refresh(self):
        hosts = addresses()
        if hosts == self.hosts:
            return
        self.hosts = hosts
        self.code_label.setText(f"{self.code[:3]} {self.code[3:]}")
        if hosts and self.port:
            self.address.setText(f"{hosts[0]}:{self.port}")
            self.address.setToolTip("Other addresses of this PC: " + ", ".join(hosts[1:]) if hosts[1:] else "")
            self.qr.show_text(f"simplecam://connect?hosts={','.join(hosts)}&port={self.port}&code={self.code}")
        else:
            self.address.setText("No network" if self.port else "Not available")
            self.qr.rows = []
            self.qr.update()
