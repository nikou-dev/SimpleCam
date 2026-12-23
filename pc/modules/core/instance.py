"""Keeps SimpleCam to one window: a second start brings the first one to the front."""
import getpass
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = f"SimpleCam-{getpass.getuser()}"


class Instance(QObject):
    opened = Signal()

    def __init__(self):
        super().__init__()
        self.lock = QLockFile(str(Path(tempfile.gettempdir(), NAME + ".lock")))
        self.lock.setStaleLockTime(0)  # only a lock of a program that is gone may be taken over
        self.first = self.lock.tryLock(0)
        if self.first:
            self.server = QLocalServer(self)
            self.server.setSocketOptions(QLocalServer.UserAccessOption)
            self.server.newConnection.connect(self.called)
            self.server.listen(NAME)

    def called(self):
        self.server.nextPendingConnection().deleteLater()
        self.opened.emit()

    def call(self):
        if sys.platform == "win32":
            import ctypes
            # Windows only lets the program that was just started bring a window to the front.
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        caller = QLocalSocket()
        caller.connectToServer(NAME)
        caller.waitForConnected(2000)
