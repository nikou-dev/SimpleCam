"""Pretends to be the phone, to try the PC app without one.

    python fake_phone.py            a phone lying sideways
    python fake_phone.py --turn     turned to the next side every 6 seconds
    python fake_phone.py --jpeg     sends JPEG instead of H.264

Start pc/simplecam.py first. It reads the connection code from the settings of the PC app.
"""
import argparse
import json
import math
import os
import struct
import sys
import time
from fractions import Fraction
from pathlib import Path

import av
from PySide6.QtCore import QCoreApplication, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter
from PySide6.QtWebSockets import QWebSocket

SETTINGS = Path(os.environ["LOCALAPPDATA"]) / "SimpleCam" / "settings.json"


class FakePhone:
    def __init__(self, options):
        self.options = options
        self.state = {"camera": "back", "cameras": ["back", "front"], "zoom": 1.0, "zoom_min": 1.0,
                      "zoom_max": 8.0, "light": False, "battery": 82}
        self.size, self.fps = (1280, 720), 30
        self.encoder = None
        self.key = True
        self.count = 0
        self.started = time.monotonic()
        self.socket = QWebSocket()
        self.socket.connected.connect(self.hello)
        self.socket.disconnected.connect(self.gone)
        self.socket.textMessageReceived.connect(self.heard)
        self.timer = QTimer(timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.send_frame)
        self.socket.open(QUrl(f"ws://{options.host}:{options.port}"))

    def say(self, message):
        self.socket.sendTextMessage(json.dumps(message))

    def hello(self):
        self.say({"type": "hello", "version": 1, "code": self.options.code, "name": self.options.name})

    def gone(self):
        print("Not connected:", self.socket.closeReason() or self.socket.errorString() or "closed")
        QCoreApplication.quit()

    def heard(self, text):
        message = json.loads(text)
        if message["type"] == "welcome":
            print("Connected to", message["name"])
            self.say({"type": "state", **self.state})
            self.timer.start(1000 // self.fps)
        elif message["type"] == "keyframe":
            self.key = True
        elif message["type"] == "set":
            print("PC says:", {name: value for name, value in message.items() if name != "type"})
            for name in ("camera", "zoom", "light"):
                if name in message:
                    self.state[name] = message[name]
            if self.state["camera"] == "front":
                self.state.pop("light", None)
            else:
                self.state.setdefault("light", False)
            if "width" in message:
                self.size, self.fps = (message["width"], message["height"]), message["fps"]
                self.encoder = None
                self.timer.setInterval(1000 // self.fps)
            self.say({"type": "state", **self.state})
        else:
            print("PC says:", message)

    def draw(self, turns):
        """The scene as the sensor sees it: upright only after `turns` quarter turns clockwise."""
        width, height = self.size
        picture = QImage(width, height, QImage.Format_RGB888)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(width / 2, height / 2)
        painter.rotate(-90 * turns)
        w, h = (height, width) if turns % 2 else (width, height)
        zoom = self.state["zoom"]
        painter.scale(zoom, zoom)
        back = self.state["camera"] == "back"
        sky = QLinearGradient(0, -h / 2, 0, h / 2)
        sky.setColorAt(0, QColor("#16204a" if back else "#5a2348"))
        sky.setColorAt(1, QColor("#e88a5a" if back else "#f0b46c"))
        painter.fillRect(QRectF(-w / 2, -h / 2, w, h), sky)
        unit, now = min(w, h) / 10, time.monotonic() - self.started
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#ffe9a8"))
        painter.drawEllipse(QRectF(w * 0.36 * math.sin(now * 0.8) - unit, -unit * 3.6, unit * 2, unit * 2))
        painter.setBrush(QColor("#1c2338"))
        painter.drawRect(QRectF(-w / 2, unit * 2.6, w, h))
        painter.setPen(Qt.white)
        for text, y, size in ((f"{'Back' if back else 'Front'} camera", -0.9, 1.0), (f"{now:.1f} s", 0.5, 0.6)):
            font = QFont("Segoe UI")
            font.setPixelSize(int(unit * size))
            painter.setFont(font)
            painter.drawText(QRectF(-w / 2, unit * y, w, unit * 1.4), Qt.AlignCenter, text)
        if self.state.get("light"):
            painter.fillRect(QRectF(-w / 2, -h / 2, w, h), QColor(255, 255, 255, 70))
        painter.end()
        return picture

    def new_encoder(self):
        encoder = av.CodecContext.create("mjpeg" if self.options.jpeg else "libx264", "w")
        encoder.width, encoder.height = self.size
        encoder.time_base = Fraction(1, self.fps)
        encoder.framerate = Fraction(self.fps)
        encoder.bit_rate = 8_000_000
        encoder.pix_fmt = "yuvj420p" if self.options.jpeg else "yuv420p"
        if not self.options.jpeg:
            encoder.options = {"preset": "ultrafast", "tune": "zerolatency", "forced-idr": "1"}
        self.encoder, self.key = encoder, True

    def send_frame(self):
        if not self.encoder:
            self.new_encoder()
        turns = int((time.monotonic() - self.started) / 6) % 4 if self.options.turn else 0
        picture = self.draw(turns)
        frame = av.VideoFrame(picture.width(), picture.height(), "rgb24")
        plane, line = frame.planes[0], picture.bytesPerLine()
        data = bytes(picture.constBits())
        if plane.line_size != line:
            row = picture.width() * 3
            data = b"".join(data[y * line:y * line + row].ljust(plane.line_size, b"\0")
                            for y in range(picture.height()))
        plane.update(data)
        frame = frame.reformat(format=self.encoder.pix_fmt)
        frame.pts = self.count
        frame.time_base = self.encoder.time_base
        self.count += 1
        if self.key or self.count % (self.fps * 2) == 0:
            frame.pict_type = av.video.frame.PictureType.I
            self.key = False
        for packet in self.encoder.encode(frame):
            header = struct.pack(">BBBBQ", 1, 2 if self.options.jpeg else 1,
                                 int(packet.is_keyframe or self.options.jpeg), turns, int(time.monotonic() * 1e6))
            self.socket.sendBinaryMessage(header + bytes(packet))


def main():
    try:
        code = json.loads(SETTINGS.read_text(encoding="utf-8"))["code"]
    except (OSError, ValueError, KeyError):
        code = ""
    parser = argparse.ArgumentParser(description="Pretend to be the phone")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4765)
    parser.add_argument("--code", default=code)
    parser.add_argument("--name", default="Fake phone")
    parser.add_argument("--turn", action="store_true")
    parser.add_argument("--jpeg", action="store_true")
    options = parser.parse_args()
    app = QGuiApplication(sys.argv[:1])
    phone = FakePhone(options)  # noqa: F841, has to stay alive
    interrupts = QTimer(interval=200)  # lets Python notice Ctrl+C
    interrupts.timeout.connect(lambda: None)
    interrupts.start()
    app.exec()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
