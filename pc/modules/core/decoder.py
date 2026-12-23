"""Decodes the video of the phone, turns it the right way up, and passes it to the camera and the preview."""
import time
from collections import deque
from fractions import Fraction
from threading import Condition, Thread
from typing import NamedTuple

import av
from av.codec.context import Flags
from av.filter import Graph
from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QImage

from modules.core.driver import MAX_SIDE

CODECS = {1: "h264", 2: "mjpeg"}
MAX_WAITING = 12  # packets; more means the PC can't keep up, so skip ahead


class View(NamedTuple):
    """What the user does to the picture."""
    turns: int = 0  # quarter turns clockwise, on top of what the phone says
    lock: int = -1  # the phone's own turns to stick to, or -1 to follow it
    mirror: bool = False
    flip: bool = False
    fill: bool = False


def filters(width, height, turns, view):
    """The steps from a decoded frame to the finished picture."""
    steps = {1: [("transpose", "clock")], 2: [("hflip", None), ("vflip", None)], 3: [("transpose", "cclock")]}
    steps = list(steps.get(turns, []))
    if turns % 2:
        width, height = height, width
    if view.mirror:
        steps.append(("hflip", None))
    if view.flip:
        steps.append(("vflip", None))
    if view.fill:
        crop = min(width, height * 16 // 9) & ~1, min(height, width * 9 // 16) & ~1
        if crop != (width, height):
            steps.append(("crop", f"{crop[0]}:{crop[1]}"))
            width, height = crop
    limit = (MAX_SIDE, 1080) if width >= height else (1080, MAX_SIDE)
    scale = min(limit[0] / width, limit[1] / height)
    if scale < 1:
        steps.append(("scale", f"{int(width * scale) & ~1}:{int(height * scale) & ~1}"))
    return [*steps, ("format", "bgr24")]


class Decoder(QObject):
    pictures = Signal()  # there is a new one in `picture`
    stats = Signal(int, int, int)  # width, height, frames per second
    lost = Signal()  # needs a key frame to go on

    def __init__(self, driver):
        super().__init__()
        self.driver = driver
        self.view = View()
        self.live = False
        self.preview_size = QSize(1280, 720)
        self.picture = None
        self.size = 0, 0
        self.phone_turns = 0  # what the phone says now
        self.waiting = deque()
        self.wake = Condition()
        self.running = True
        self.codec = self.context = None
        self.synced = False
        self.graph = self.graph_for = None
        self.asked = 0
        self.fresh = False  # the preview has not shown the last picture yet
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    # Called from the window's thread

    def push(self, codec, key, turns, data):
        with self.wake:
            if len(self.waiting) >= MAX_WAITING:
                self.waiting.clear()
                self.waiting.append(None)
            self.waiting.append((codec, key, turns, data))
            self.wake.notify()

    def reset(self):
        """The phone is gone."""
        with self.wake:
            self.waiting.clear()
            self.waiting.append("reset")
            self.wake.notify()

    def close(self):
        with self.wake:
            self.running = False
            self.wake.notify()
        self.thread.join(2)
        self.driver.stop()

    def take(self):
        self.fresh = False
        return self.picture

    # The thread

    def run(self):
        count = 0
        since = time.monotonic()
        while True:
            with self.wake:
                self.wake.wait_for(lambda: self.waiting or not self.running)
                if not self.running:
                    return
                item = self.waiting.popleft()
            if item is None or item == "reset":
                self.synced = False
                if item:
                    self.codec = self.picture = None
                    self.driver.stop()
                continue
            try:
                frame = self.decode(*item)
                if not frame:
                    continue
                self.show(frame)
            except (av.FFmpegError, ValueError):  # damaged data
                self.synced = False
                self.ask_key()
                continue
            count += 1
            now = time.monotonic()
            if now - since >= 1:
                self.stats.emit(*self.size, round(count / (now - since)))
                since, count = now, 0

    def decode(self, codec, key, turns, data):
        if codec != self.codec:
            self.context = av.CodecContext.create(CODECS[codec], "r")
            self.context.thread_type = "SLICE"  # using several frames at once would add delay
            self.context.flags |= Flags.low_delay
            self.codec, self.synced = codec, False
        if not self.synced and not key:
            self.ask_key()
            return None
        self.synced = True
        self.phone_turns = turns
        frames = self.context.decode(av.Packet(data))
        return frames[-1] if frames else None

    def ask_key(self):
        now = time.monotonic()
        if now - self.asked > 0.5:
            self.asked = now
            self.lost.emit()

    def show(self, frame):
        view = self.view
        turns = (view.turns + (self.phone_turns if view.lock < 0 else view.lock)) % 4
        wanted = frame.width, frame.height, frame.format.name, turns, view
        if wanted != self.graph_for:
            graph = Graph()
            nodes = [graph.add_buffer(width=frame.width, height=frame.height, format=frame.format.name,
                                      time_base=Fraction(1, 1000))]
            nodes += [graph.add(*step) if step[1] else graph.add(step[0])
                      for step in filters(frame.width, frame.height, turns, view)]
            graph.link_nodes(*nodes, graph.add("buffersink")).configure()
            self.graph, self.graph_for = graph, wanted
        frame.pts = int(time.monotonic() * 1000)
        frame.time_base = Fraction(1, 1000)
        self.graph.push(frame)
        out = self.graph.pull()
        self.size = out.width, out.height
        if self.live:
            self.driver.send(out.planes[0], out.width, out.height, out.planes[0].line_size)
        if self.fresh:
            return  # the window is busy: skip this one instead of piling up work
        size = QSize(out.width, out.height).scaled(self.preview_size, Qt.KeepAspectRatio)
        small = out.reformat(max(2, size.width()), max(2, size.height()), "bgra", interpolation="BILINEAR")
        plane = small.planes[0]
        self.picture = QImage(plane, small.width, small.height, plane.line_size, QImage.Format_RGB32).copy()
        self.fresh = True
        self.pictures.emit()
