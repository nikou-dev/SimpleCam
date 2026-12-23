"""Sends frames to the SimpleCam virtual camera. Standard library only.

    cam = SimpleCam()
    cam.send(bgr_bytes, width, height)     # BGR, 3 bytes per pixel, top row first
                                           # an OpenCV image works: cam.send(img, w, h)

The camera shows "No camera connected" if nothing is sent for 3 seconds.
The memory layout is described in driver/src/frame_protocol.h.
"""
import ctypes
import mmap
import struct
import sys

MAPPING_NAME = "Local\\SimpleCam_v1"
MAGIC, VERSION, SLOTS = 0x31435750, 1, 3
MAX_DIM = 1920
MAX_BYTES = 1920 * 1080 * 3
HEADER = 64
SLOT = 64 + MAX_BYTES
TOTAL = HEADER + SLOTS * SLOT


def _tick():
    return ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF


class SimpleCam:
    """Only one program should send at a time."""

    def __init__(self, memory=None, tick=_tick):
        if memory is None:
            if sys.platform != "win32":
                raise OSError("SimpleCam only works on Windows")
            memory = mmap.mmap(-1, TOTAL, tagname=MAPPING_NAME)
        self._mem = memory
        self._tick = tick
        _, _, latest, self._counter = struct.unpack_from("<4I", memory, 0)
        self._latest = latest % SLOTS
        struct.pack_into("<2I", memory, 0, MAGIC, VERSION)

    def send(self, bgr, width, height):
        data = memoryview(bgr).cast("B")
        if not (0 < width <= MAX_DIM and 0 < height <= MAX_DIM) or width * height * 3 > MAX_BYTES:
            raise ValueError(f"{width}x{height} is too big (max 1920x1080 or 1080x1920)")
        if len(data) != width * height * 3:
            raise ValueError(f"expected {width * height * 3} bytes, got {len(data)}")
        slot = (self._latest + 1) % SLOTS
        pos = HEADER + slot * SLOT
        seq = (struct.unpack_from("<I", self._mem, pos)[0] | 1) & 0xFFFFFFFF
        struct.pack_into("<4I", self._mem, pos, seq, width, height, width * 3)  # odd = busy
        self._mem[pos + 64:pos + 64 + len(data)] = data
        struct.pack_into("<I", self._mem, pos, (seq + 1) & 0xFFFFFFFF)          # even = ready
        self._latest = slot
        self._counter = (self._counter + 1) & 0xFFFFFFFF or 1
        struct.pack_into("<3I", self._mem, 8, slot, self._counter, self._tick())

    def close(self):
        self._mem.close()
