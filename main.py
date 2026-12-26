import os
import signal
import sys

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from ui.overlay import WaifuOverlay


def main() -> None:
    app = QApplication(sys.argv)
    window = WaifuOverlay()
    window.show()

    def handle_sigint(*_args) -> None:
        print("\nЗакрываю...")
        window.close()
        app.quit()
        os._exit(0)

    signal.signal(signal.SIGINT, handle_sigint)

    # Периодически отдаём управление Python, чтобы Ctrl+C срабатывал сразу
    sig_timer = QTimer()
    sig_timer.timeout.connect(lambda: None)
    sig_timer.start(150)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()