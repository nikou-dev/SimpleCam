"""SimpleCam: use a phone as a webcam. This is the PC side."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

from modules.core.instance import Instance
from modules.ui.settings import load_options
from modules.ui.theme import set_theme
from modules.ui.window import Window

ICON = Path(__file__).resolve().parent / "modules" / "assets" / "icon.ico"


class Style(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_Slider_AbsoluteSetButtons:
            return Qt.LeftButton.value  # a click on a slider goes there, not just one step closer
        return super().styleHint(hint, option, widget, returnData)


def main():
    if sys.platform == "win32":
        import ctypes
        # Without its own ID, the taskbar shows Python's icon.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SimpleCam")
    app = QApplication(sys.argv)
    app.setStyle(Style())
    app.setWindowIcon(QIcon(str(ICON)))
    instance = Instance()
    if not instance.first:
        instance.call()
        return 0
    set_theme(load_options()["theme"])
    window = Window()
    instance.opened.connect(window.come_forward)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
