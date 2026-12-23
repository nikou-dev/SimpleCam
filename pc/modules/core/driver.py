"""Hands pictures to the virtual camera. The memory layout is in driver/src/frame_protocol.h."""
import ctypes
import mmap
import struct
import sys

MAPPING_NAME = "Local\\SimpleCam_v1"
MAGIC, VERSION, SLOTS = 0x31435750, 1, 3
MAX_SIDE = 1920
MAX_BYTES = 1920 * 1080 * 3
HEADER = 64
SLOT = 64 + MAX_BYTES
TOTAL = HEADER + SLOTS * SLOT
CLSID = r"SOFTWARE\Classes\CLSID\{7A6C1E52-3B0D-4F7E-9C41-5D2B8E60A1F3}\InprocServer32"
WINDOWS = sys.platform == "win32"


def installed():
    if not WINDOWS:
        return True
    import winreg
    try:
        path = winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, CLSID)
    except OSError:
        return False
    return path.lower().endswith("simplecam.dll")  # the camera had another name before 1.1


def ticks():
    return ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF if WINDOWS else 0


class Driver:
    def __init__(self):
        self.memory = mmap.mmap(-1, TOTAL, **({"tagname": MAPPING_NAME} if WINDOWS else {}))
        _, _, latest, self.counter = struct.unpack_from("<4I", self.memory)
        self.slot = latest % SLOTS
        struct.pack_into("<2I", self.memory, 0, MAGIC, VERSION)

    def send(self, bgr, width, height, stride):
        """bgr: 3 bytes per pixel, the top row first, `stride` bytes per row."""
        row = width * 3
        if stride * height > MAX_BYTES:  # only fits without the padding
            view = memoryview(bgr)
            bgr = b"".join(view[y * stride:y * stride + row] for y in range(height))
            stride = row
        size = stride * height
        self.slot = (self.slot + 1) % SLOTS
        start = HEADER + self.slot * SLOT
        busy = struct.unpack_from("<I", self.memory, start)[0] | 1
        struct.pack_into("<4I", self.memory, start, busy, width, height, stride)
        self.memory[start + 64:start + 64 + size] = memoryview(bgr)[:size]
        struct.pack_into("<I", self.memory, start, (busy + 1) & 0xFFFFFFFF)
        self.counter = (self.counter + 1) & 0xFFFFFFFF or 1
        struct.pack_into("<3I", self.memory, 8, self.slot, self.counter, ticks())

    def stop(self):
        """The camera shows "No camera connected" right away, instead of after its timeout."""
        struct.pack_into("<I", self.memory, 16, (ticks() - 60000) & 0xFFFFFFFF)
