"""python -m modules.tests.test_simplecam   (in the pc folder)

Runs the real window with a fake phone, with its own settings, and checks what reaches the camera.
Close SimpleCam first.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # before the settings are imported
SHOTS = sys.argv[1] if len(sys.argv) > 1 else ""

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtWebSockets import QWebSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import modules.core.driver as driver  # noqa: E402

driver.MAPPING_NAME += "_test"  # not the real camera
from modules.core import network  # noqa: E402
from modules.ui.settings import SettingsDialog, load_options  # noqa: E402
from modules.ui import theme  # noqa: E402
from modules.ui.window import Window  # noqa: E402

FAKE = Path(__file__).resolve().parents[3] / "tests" / "fake_phone.py"
app = QApplication(sys.argv[:1])


def set_theme(name):
    theme.set_theme(name)
    if sys.platform == "win32":
        return
    # Elsewhere the switch may do nothing, so use the colors that Windows would give.
    light = name == "Light"
    theme.is_light = lambda: light
    back, text = QColor("#f3f3f3" if light else "#1e1e1e"), QColor("#1a1a1a" if light else "#ffffff")
    palette = QPalette(QColor("#fdfdfd" if light else "#2d2d2d"), back)
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, text)
    app.setStyle("Fusion")
    app.setPalette(palette)
    for widget in app.topLevelWidgets():
        if isinstance(widget, Window):
            widget.apply_theme()


def wait(until, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return False


def pause(seconds):
    wait(lambda: False, seconds)


def check(name, fine):
    print("ok  " if fine else "FAIL", name)
    if not fine:
        check.failed += 1


check.failed = 0


def shot(name):
    if SHOTS:
        pause(0.4)
        window.grab().save(f"{SHOTS}/{name}.png")


def latest():
    """Width, height and frame counter as the camera sees them."""
    memory = window.decoder.driver.memory
    slot, counter = struct.unpack_from("<2I", memory, 8)
    _, width, height, _ = struct.unpack_from("<4I", memory, driver.HEADER + slot * driver.SLOT)
    return width, height, counter


def pixel(x, y):
    """A pixel of the camera, as red, green, blue. x and y go from 0 to 1."""
    memory = window.decoder.driver.memory
    slot = struct.unpack_from("<I", memory, 8)[0]
    start = driver.HEADER + slot * driver.SLOT
    _, width, height, stride = struct.unpack_from("<4I", memory, start)
    at = start + 64 + int(y * (height - 1)) * stride + int(x * (width - 1)) * 3
    return tuple(reversed(memory[at:at + 3]))


def phone(*options):
    return subprocess.Popen([sys.executable, str(FAKE), "--port", str(window.server.server.serverPort()),
                             "--code", window.options["code"], *options], stdout=subprocess.DEVNULL)


def press(name):
    window.actions_by_name[name]()
    pause(0.4)


def raw_client(first, more=None):
    """What the server answers to a message."""
    answers = []
    client = QWebSocket()
    client.textMessageReceived.connect(answers.append)
    client.connected.connect(lambda: client.sendTextMessage(first))
    client.open(QUrl(f"ws://127.0.0.1:{window.server.server.serverPort()}"))
    closed = []
    client.disconnected.connect(lambda: closed.append(1))
    wait(lambda: answers or closed, 3)
    pause(0.2)
    return [json.loads(answer) for answer in answers], bool(closed)


set_theme("Dark")
window = Window()
window.show()
check("starts on the connect screen", window.pages.currentWidget() is window.connect_screen)
check("has a 6-digit code that is saved", load_options()["code"] == window.options["code"])
shot("connect-dark")

# Uninvited guests
hello = {"type": "hello", "version": 1, "code": "x", "name": "Stranger"}
answers, closed = raw_client(json.dumps(hello))
check("wrong code is refused", answers == [{"type": "denied", "reason": "code"}] and closed)
answers, closed = raw_client(json.dumps({**hello, "version": 9}))
check("other version is refused", answers[:1] == [{"type": "denied", "reason": "version"}] and closed)
replies = [raw_client(junk)[0] for junk in ("nonsense", "[1]", "{}", '{"type": "state"}')]
check("junk is ignored", not any(replies) and not window.server.phone)
for _ in range(network.WRONG_CODES):
    answers, _ = raw_client(json.dumps(hello))
answers, _ = raw_client(json.dumps({**hello, "code": window.options["code"]}))
check("too many wrong codes close the door", answers == [{"type": "denied", "reason": "wait"}])
window.server.closed_until = window.server.wrong = 0

fake = phone()
check("the phone connects", wait(lambda: window.server.phone))
check("video arrives and starts by itself", wait(lambda: latest()[2] > 5 and window.preview.picture))
check("the camera gets 1280x720", latest()[:2] == (1280, 720))
top, bottom = pixel(0.02, 0.02), pixel(0.02, 0.98)
check("sky is up, ground is down", top[2] > 60 > bottom[2] and abs(top[0] - 0x16) < 14)
wait(lambda: window.toolbar.stats.text(), 3)
pause(1.2)
print("    ", window.toolbar.stats.text(), "|", window.phone_name.text(), "|", window.battery.text())
shot("live-dark")

press("Rotate right")
check("rotate right: 720x1280, top goes right", latest()[:2] == (720, 1280) and pixel(0.98, 0.02)[2] > 60)
shot("portrait-dark")
press("Fill the frame")
check("fill: portrait is cropped to 16:9", latest()[:2] == (720, 404))
press("Fill the frame")
press("Rotate left")
press("Flip")
check("flip: ground is up", pixel(0.02, 0.02)[2] < 60 and pixel(0.02, 0.98) != bottom)
press("Flip")
press("Mirror")
check("mirror is remembered", load_options()["mirror"] is True)
press("Mirror")

window.actions_by_name["Start / Stop"]()
pause(0.2)
count = latest()[2]
pause(0.5)
check("stop: nothing reaches the camera, the preview goes on", latest()[2] == count and window.preview.picture)
shot("stopped-dark")
window.actions_by_name["Start / Stop"]()
check("start again", wait(lambda: latest()[2] > count, 2))

window.controls.switch_camera()
check("front camera", wait(lambda: window.controls.state.get("camera") == "front", 3))
check("front has no light", not window.controls.parts["Light"].isEnabled())
window.controls.switch_camera()
check("back camera has a light", wait(lambda: window.controls.parts["Light"].isEnabled(), 3))
window.controls.zoom.setValue(300)
check("zoom reaches the phone", wait(lambda: window.controls.state.get("zoom") == 3.0, 3))
window.controls.zoom.setValue(100)
window.controls.quality.setCurrentText("1080p, 30 fps")
window.set_quality("1080p, 30 fps")
check("1080p", wait(lambda: latest()[:2] == (1920, 1080)))
pause(3)
print("    ", window.toolbar.stats.text())
set_theme("Light")
pause(0.3)
window.controls.quality.setCurrentText("720p, 30 fps")
window.set_quality("720p, 30 fps")
pause(1.5)
shot("live-light")

window.actions_by_name["Full screen"]()
pause(0.3)
check("full screen hides the controls", window.isFullScreen() and not window.toolbar.isVisible())
window.set_full_screen(False)

for _ in range(20):  # damaged video
    window.decoder.push(1, True, 0, os.urandom(3000))
count = latest()[2]
check("recovers from damaged video", wait(lambda: latest()[2] > count + 10, 5))

window.server.disconnect_phone()
check("disconnect goes back to the connect screen", window.pages.currentWidget() is window.connect_screen)
check("the fake phone quits", wait(lambda: fake.poll() is not None))
shot("connect-light")

fake = phone("--turn", "--jpeg")
check("JPEG works too", wait(lambda: latest()[2] > count + 60, 10))
window.decoder.view = window.view
check("turning the phone turns the picture", wait(lambda: latest()[:2] == (720, 1280), 12) and pixel(0.02, 0.02)[2] > 50)
window.actions_by_name["Lock rotation"]()
turns = window.view.lock
pause(6.5)
check("lock keeps the rotation", window.decoder.phone_turns != turns and latest()[:2] == ((720, 1280) if turns % 2 else (1280, 720)))
fake.kill()
check("notices that the phone is gone", wait(lambda: window.pages.currentWidget() is window.connect_screen, 10))

set_theme("Dark")
dialog = SettingsDialog(window.keys, window.options, window)
dialog.show()
pause(0.3)
if SHOTS:
    dialog.grab().save(f"{SHOTS}/settings-dark.png")
dialog.accept()
old = window.options["code"]
window.connect_screen.renew.click()
check("the button makes a new code", window.server.code != old and load_options()["code"] == window.server.code)
check("the new code is shown", window.connect_screen.code_label.text().replace(" ", "") == window.server.code)
answers, _ = raw_client(json.dumps({**hello, "code": old}))
check("the old code is refused", answers == [{"type": "denied", "reason": "code"}])
window.close()
print("FAILED:" if check.failed else "All fine.", check.failed or "")
sys.exit(bool(check.failed))
