import os
import signal
import sys

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QDialog

from core.module_manager import is_setup_completed
from ui.overlay import WaifuOverlay
from ui.setup_wizard import SetupWizard


def main() -> None:
    app = QApplication(sys.argv)
    # Критично: окно оверлея имеет флаг Qt.Tool, поэтому без этой строки
    # закрытие любого диалога (мастера или инструкции) завершало бы всю AURA.
    app.setQuitOnLastWindowClosed(False)

    open_guide_after = False
    if not is_setup_completed():
        wizard = SetupWizard()
        if wizard.exec() != QDialog.DialogCode.Accepted:
            sys.exit(0)
        open_guide_after = wizard.wants_guide

    window = WaifuOverlay()
    window.show()

    if open_guide_after:
        QTimer.singleShot(350, window.open_guide_window)

    def handle_sigint(*_args) -> None:
        print("\nЗакрываю...")
        window.close()
        app.quit()
        os._exit(0)

    signal.signal(signal.SIGINT, handle_sigint)

    sig_timer = QTimer()
    sig_timer.timeout.connect(lambda: None)
    sig_timer.start(150)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
