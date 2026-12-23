"""Waits for the phone. What both sides say is described in PROTOCOL.md."""
import json
import socket
import struct
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QNetworkInterface
from PySide6.QtWebSockets import QWebSocketServer

PORT = 4765
PROTOCOL = 1
VIDEO = struct.Struct(">BBBBQ")  # kind, codec, flags, quarter turns, time in microseconds
KEY_FRAME = 1
MAX_MESSAGE = 8 * 1024 * 1024
SILENCE = 8  # seconds until a quiet phone counts as gone
WRONG_CODES, PAUSE = 5, 30  # after this many wrong codes, nobody gets in for this many seconds
VIRTUAL = ("vethernet", "virtualbox", "vmware", "wsl", "hyper-v", "docker", "loopback")


def addresses():
    """The addresses of this PC in its networks, the most likely one first."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 53))  # sends nothing, only picks the network that would be used
            main = probe.getsockname()[0]
    except OSError:
        main = ""
    found = []
    for interface in QNetworkInterface.allInterfaces():
        flags = interface.flags()
        if not flags & QNetworkInterface.IsRunning or flags & QNetworkInterface.IsLoopBack:
            continue
        virtual = any(word in interface.humanReadableName().lower() for word in VIRTUAL)
        for entry in interface.addressEntries():
            address = entry.ip()
            text = address.toString()
            if address.protocol() == QAbstractSocket.IPv4Protocol and not text.startswith("169.254."):
                found.append((text != main, virtual, text))
    return [text for _, _, text in sorted(found)][:4]


class Server(QObject):
    connected = Signal(dict)  # what the phone said about itself
    disconnected = Signal(bool)  # whether it was on purpose
    state = Signal(dict)
    video = Signal(int, bool, int, bytes)  # codec, key frame, quarter turns, data

    def __init__(self, code, parent=None):
        super().__init__(parent)
        self.code = code
        self.phone = None
        self.seen = 0
        self.wrong = 0
        self.closed_until = 0
        self.server = QWebSocketServer("SimpleCam", QWebSocketServer.NonSecureMode, self)
        self.server.newConnection.connect(self.welcome)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.check)

    def listen(self):
        """The usual port, or another one when that is taken. 0 when nothing works."""
        for port in (*range(PORT, PORT + 5), 0):
            if self.server.listen(QHostAddress(QHostAddress.AnyIPv4), port):
                return self.server.serverPort()
        return 0

    def welcome(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.setMaxAllowedIncomingMessageSize(4096)  # until it has given the code
            client.setMaxAllowedIncomingFrameSize(4096)
            client.textMessageReceived.connect(lambda text, client=client: self.heard(client, text))
            client.binaryMessageReceived.connect(lambda data, client=client: self.received(client, data))
            client.pong.connect(lambda *_, client=client: self.alive(client))
            client.disconnected.connect(lambda client=client: self.gone(client))
            QTimer.singleShot(5000, client, lambda client=client: client is self.phone or client.abort())

    def heard(self, client, text):
        try:
            message = json.loads(text)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        kind = message.get("type")
        if client is self.phone:
            self.alive(client)
            if kind == "state":
                self.state.emit(message)
        elif kind == "hello":
            self.check_code(client, message)

    def check_code(self, client, message):
        reason = ""
        if time.monotonic() < self.closed_until:
            reason = "wait"
        elif message.get("version") != PROTOCOL:
            reason = "version"
        elif str(message.get("code")) != self.code:
            reason = "code"
            self.wrong += 1
            if self.wrong >= WRONG_CODES:
                self.wrong, self.closed_until = 0, time.monotonic() + PAUSE
        if reason:
            self.say({"type": "denied", "reason": reason}, client)
            client.close()
            return
        self.wrong = 0
        if self.phone:  # the same one coming back, or another one taking over
            self.disconnect_phone()
        self.phone = client
        client.setMaxAllowedIncomingMessageSize(MAX_MESSAGE)
        client.setMaxAllowedIncomingFrameSize(MAX_MESSAGE)
        self.alive(client)
        self.timer.start()
        self.say({"type": "welcome", "version": PROTOCOL, "name": socket.gethostname()})
        self.connected.emit(message)

    def received(self, client, data):
        if client is not self.phone:
            return
        self.alive(client)
        data = bytes(data)
        if len(data) <= VIDEO.size:
            return
        kind, codec, flags, turns, _ = VIDEO.unpack_from(data)
        if kind == 1 and codec in (1, 2):
            self.video.emit(codec, bool(flags & KEY_FRAME), turns % 4, data[VIDEO.size:])

    def say(self, message, client=None):
        client = client or self.phone
        if client:
            client.sendTextMessage(json.dumps(message))

    def set(self, **changes):
        self.say({"type": "set", **changes})

    def alive(self, client):
        if client is self.phone:
            self.seen = time.monotonic()

    def check(self):
        if self.phone and time.monotonic() - self.seen > SILENCE:
            self.phone.abort()
        elif self.phone:
            self.phone.ping()

    def disconnect_phone(self):
        """On purpose, so the phone should not come back by itself."""
        phone, self.phone = self.phone, None
        if phone:
            self.timer.stop()
            self.say({"type": "bye"}, phone)
            phone.close()
            QTimer.singleShot(3000, phone, phone.abort)  # when it doesn't answer
            self.disconnected.emit(True)

    def gone(self, client):
        if client is self.phone:
            self.phone = None
            self.timer.stop()
            self.disconnected.emit(False)
        client.deleteLater()

    def close(self):
        self.disconnect_phone()
        self.server.close()
