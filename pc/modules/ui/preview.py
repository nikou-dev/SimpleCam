from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

GLOW_EVERY = 3  # pictures between updates of the glow
SPOTS = 10  # colors along a side of the video; fewer means more blur


class Preview(QWidget):
    """What the webcam shows, with a glow of its border colors in the space around it."""
    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 180)
        self.ambient = True
        self.live = False
        self.picture = None
        self.glow = []  # the colors of the two sides that have space next to them
        self.count = 0

    def set_ambient(self, ambient):
        self.ambient = ambient
        self.glow = []
        self.update()

    def set_live(self, live):
        self.live = live
        self.update()

    def clear(self):
        self.picture = None
        self.glow = []
        self.update()

    def pixels(self):
        """The size in real pixels, which is what the picture should be made for."""
        return self.size() * self.devicePixelRatioF()

    def show_picture(self, picture):
        if self.picture and self.picture.size() != picture.size():
            self.glow = []
        self.picture = picture
        self.count += 1
        if self.ambient and (not self.glow or self.count % GLOW_EVERY == 0):
            self.update_glow()
        self.update()

    def place(self):
        area = QRect(self.rect())
        area.setSize(self.picture.size().scaled(self.size(), Qt.KeepAspectRatio))
        area.moveCenter(self.rect().center())
        return area

    def spaces(self, area):
        """The empty areas next to the video: left and right, or above and below."""
        width, height = self.width(), self.height()
        if area.left() > 0:
            return [QRect(0, 0, area.left(), height), QRect(area.right() + 1, 0, width - area.right() - 1, height)]
        return [QRect(0, 0, width, area.top()), QRect(0, area.bottom() + 1, width, height - area.bottom() - 1)]

    def update_glow(self):
        small = self.picture.scaled(160, 160).scaled(SPOTS, SPOTS, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        last = SPOTS - 1
        if self.place().left() > 0:
            self.glow = [small.copy(0, 0, 1, SPOTS), small.copy(last, 0, 1, SPOTS)]
        else:
            self.glow = [small.copy(0, 0, SPOTS, 1), small.copy(0, last, SPOTS, 1)]

    def resizeEvent(self, _):
        self.glow = []

    def mouseDoubleClickEvent(self, _):
        self.double_clicked.emit()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.black)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.picture:
            painter.setPen(QColor("#8a8a96"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Waiting for video from the phone")
            return
        area = self.place()
        for i, (space, colors) in enumerate(zip(self.spaces(area), self.glow)):
            painter.drawImage(space, colors)
            # Fades out away from the video.
            start, end = ((space.topLeft(), space.topRight()) if area.left() > 0
                          else (space.topLeft(), space.bottomLeft()))
            fade = QLinearGradient(start, end)
            fade.setColorAt(1 - i, QColor(0, 0, 0, 90))
            fade.setColorAt(i, QColor(0, 0, 0, 235))
            painter.fillRect(space, fade)
        painter.drawImage(area, self.picture)
        if not self.live:
            self.label(painter, "Stopped: apps don't see this")

    def label(self, painter, text):
        size = painter.fontMetrics().size(0, text) + QSize(28, 14)
        box = QRect((self.width() - size.width()) // 2, 16, size.width(), size.height())
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 20, 26, 215))
        painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        painter.setPen(QColor("#e4e4ec"))
        painter.drawText(box, Qt.AlignCenter, text)
