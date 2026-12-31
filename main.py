"""Точка входа AURA 5.9.1:
- Регистрируется как полноценное десктоп-приложение (GNOME/KDE Dock через desktopFileName='aura',
  Windows Taskbar через AppUserModelID + единая иконка приложения для всех окон).
- Автоматически проверяет и обновляет ярлык и иконку на Рабочем столе при каждом запуске.
- Защищена от двойного запуска (QLocalServer), поднимает существующее окно.
- Поднимает VOXRA в фоне при выбранном режиме голоса 'voxra'."""

import ctypes
import faulthandler
import os
import sys
import threading
import time
import traceback

# На Linux Wayland композитор блокирует программное перемещение/центрирование frameless-окон:
# включаем XWayland (xcb) до создания QApplication — перетаскивание, центр экрана и поверх всех окон работают идеально.
if sys.platform.startswith("linux") and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from config import APP_VERSION
from core.logger import setup_logging
from core.module_manager import is_setup_completed
from modules.desktop_shortcut import get_app_icon_path, sync_desktop_shortcut_on_startup
from modules.voxra_bridge import autostart_voxra_if_enabled
from ui.overlay import WaifuOverlay
from ui.setup_wizard import SetupWizard, install_global_button_hover

_SINGLE_INSTANCE_KEY = "aura_desktop_assistant_single_instance_v59"


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ORBITUMS.AURA.DesktopAssistant")
        except Exception:
            pass


def _try_notify_running_instance() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(_SINGLE_INSTANCE_KEY)
    if sock.waitForConnected(400):
        sock.write(b"SHOW")
        sock.flush()
        sock.waitForBytesWritten(400)
        sock.disconnectFromServer()
        return True
    return False


def _start_single_instance_server(on_ping) -> QLocalServer | None:
    QLocalServer.removeServer(_SINGLE_INSTANCE_KEY)
    server = QLocalServer()
    if not server.listen(_SINGLE_INSTANCE_KEY):
        return None

    def _on_new_conn() -> None:
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda c=conn: (c.readAll(), c.close(), on_ping()))

    server.newConnection.connect(_on_new_conn)
    return server


def _install_crash_handlers() -> None:
    try:
        from config import BROWSER_PROFILE_DIR
        BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        crash_f = open(BROWSER_PROFILE_DIR / "aura_crash.log", "a", encoding="utf-8")
        faulthandler.enable(file=crash_f, all_threads=True)
    except Exception:
        pass

    def _sys_hook(exc_type, exc_value, exc_tb):
        print("[CRASH/MainThread]", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)), flush=True)

    def _thr_hook(args):
        print(
            f"[CRASH/Thread:{getattr(args.thread, 'name', '?')}]",
            "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
            flush=True,
        )

    sys.excepthook = _sys_hook
    threading.excepthook = _thr_hook


def main() -> None:
    setup_logging()
    _install_crash_handlers()

    if "--restart-wait" in sys.argv[1:]:
        time.sleep(1.1)

    _set_windows_app_id()

    app = QApplication(sys.argv)
    # Идентификация приложения для GNOME/KDE Dock (связывает все окна с aura.desktop -> StartupWMClass=aura)
    app.setApplicationName("AURA")
    app.setApplicationDisplayName(f"AURA {APP_VERSION}")
    app.setOrganizationName("ORBITUMS")
    app.setDesktopFileName("aura")
    app.setQuitOnLastWindowClosed(False)

    icon_path = get_app_icon_path()
    if icon_path and icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    if _try_notify_running_instance():
        print("[AURA] Уже запущена — подняла существующее окно.")
        sys.exit(0)

    install_global_button_hover(app)

    # Автопроверка и обновление ярлыка/иконки на Рабочем столе и в меню приложений при каждом запуске
    sync_desktop_shortcut_on_startup()

    wants_guide = False
    if not is_setup_completed():
        wiz = SetupWizard(None, is_reconfigure=False)
        if not wiz.exec():
            sys.exit(0)
        wants_guide = bool(wiz.wants_guide)

    autostart_voxra_if_enabled()

    overlay = WaifuOverlay()
    if icon_path and icon_path.is_file():
        overlay.setWindowIcon(QIcon(str(icon_path)))

    server = _start_single_instance_server(overlay.bring_to_front_from_second_instance)
    overlay._single_instance_server = server

    overlay.show()
    if wants_guide:
        overlay.open_guide_window()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
