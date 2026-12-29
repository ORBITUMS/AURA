import os
import signal
import sys

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
elif sys.platform == "win32":
    # Чтобы на панели задач Windows отображалась иконка AURA, а не стандартная иконка Python
    try:
        import ctypes
        from config import APP_VERSION as _VER
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"ApexNightshot.AURA.{_VER}")
    except Exception:
        pass

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QApplication, QDialog

from config import APP_VERSION, SPRITES_DIR, USER_MODULES_DIR
from core.logger import setup_logging
from core.module_manager import is_setup_completed
from ui.overlay import WaifuOverlay
from ui.setup_wizard import SetupWizard


def _load_app_icon() -> QIcon:
    """Создаёт аккуратную круглую иконку приложения из спрайта AURA (или assets/sprites/icon.png)."""
    for candidate in ("neko.png", "icon.ico", "icon.png", "love.png", "happy.png", "neutral.png"):
        path = SPRITES_DIR / candidate
        if not path.is_file():
            continue
        if candidate.endswith(".ico"):
            return QIcon(str(path))
        src = QPixmap(str(path))
        if src.isNull():
            continue
        size = 128
        # Берём верхний квадрат (лицо персонажа)
        side = min(src.width(), src.height())
        cropped = src.copy((src.width() - side) // 2, 0, side, side).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        out = QPixmap(size, size)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addEllipse(2, 2, size - 4, size - 4)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, cropped)
        p.end()
        return QIcon(out)
    return QIcon()


def main() -> None:
    if "--mock" in sys.argv[1:]:
        os.environ["AURA_MOCK_MODE"] = "1"
        print("[AURA] Запущен тестовый режим --mock (без браузера Chromium)")
    setup_logging()
    USER_MODULES_DIR.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    from ui.setup_wizard import install_global_button_hover
    install_global_button_hover(app)
    app.setApplicationName("AURA")
    app.setApplicationVersion(APP_VERSION)

    app_icon = _load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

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
