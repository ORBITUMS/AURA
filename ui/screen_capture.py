"""Единый сервис захвата экрана AURA 6.0 (вызывается в UI-потоке PyQt6).

Особенности:
- Явный список скрываемых окон AURA (оверлей, чат-панель, LongTextPanel, JARVIS HUD,
  SakuraPetalsOverlay, _AttachmentBadge, continue_bar) через setWindowOpacity(0.0),
  чтобы WM (X11/Wayland/Windows) не терял окна после серии скринов.
- Изолированный запуск Linux CLI-фоллбэков (gnome-screenshot, spectacle, grim)
  с start_new_session=True, stdin/stdout/stderr=DEVNULL и timeout=6.0.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication


def is_image_blank(pixmap: QPixmap) -> bool:
    if pixmap.isNull() or pixmap.width() < 10 or pixmap.height() < 10:
        return True
    img = pixmap.toImage()
    w, h = img.width(), img.height()
    for fx in (0.2, 0.5, 0.8):
        for fy in (0.2, 0.5, 0.8):
            c = img.pixelColor(int(w * fx), int(h * fy))
            if c.red() > 5 or c.green() > 5 or c.blue() > 5:
                return False
    return True


def _run_linux_screenshot_cli(raw_png: Path) -> None:
    if raw_png.exists():
        try:
            raw_png.unlink()
        except Exception:
            pass
    for cmd in (
        ("gnome-screenshot", "-f", str(raw_png)),
        ("spectacle", "-b", "-n", "-o", str(raw_png)),
        ("grim", str(raw_png)),
    ):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(
                    list(cmd),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    check=False,
                    timeout=6.0,
                )
            except Exception:
                pass
            return


class ScreenCaptureService:
    """Управляет захватом текущего монитора и аккуратным скрытием/восстановлением окон AURA."""

    def __init__(self, overlay) -> None:
        self._ov = overlay
        self._depth = 0

    def _collect_hideable_windows(self) -> list:
        ov = self._ov
        candidates = [
            getattr(ov, "_chat_panel", None),
            getattr(ov, "_long_panel", None),
            getattr(ov, "_attach_badge", None),
            getattr(ov, "_jarvis_hud", None),
            getattr(ov, "_sakura_overlay", None),
            getattr(ov, "continue_bar", None),
        ]
        return [w for w in candidates if w is not None]

    def capture(self, hide_self: bool = True) -> tuple[Path | None, tuple[int, int, int, int] | None]:
        ov = self._ov
        out_path = Path(tempfile.gettempdir()) / "tyan_screen.jpg"
        raw_png = Path(tempfile.gettempdir()) / "tyan_screen_full.png"

        screen = (
            QApplication.screenAt(ov.frameGeometry().center())
            or ov.screen()
            or QApplication.primaryScreen()
        )
        if not screen:
            return None, None

        geo = screen.geometry()
        geo_tuple = (geo.x(), geo.y(), geo.width(), geo.height())

        is_linux = sys.platform.startswith("linux")
        is_wayland = is_linux and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

        hidden_snapshot: list[tuple[object, float]] = []
        was_chat_vis = False
        if hide_self:
            self._depth += 1
            chat_panel = getattr(ov, "_chat_panel", None)
            was_chat_vis = bool(chat_panel is not None and chat_panel.isVisible())
            if was_chat_vis and hasattr(ov, "_chat_anim_group"):
                ov._chat_anim_group.stop()
            for w in self._collect_hideable_windows():
                try:
                    if w.isVisible():
                        hidden_snapshot.append((w, float(w.windowOpacity())))
                        w.setWindowOpacity(0.0)
                except Exception:
                    pass
            ov.setWindowOpacity(0.0)
            QApplication.processEvents()
            time.sleep(0.10)

        try:
            pix = QPixmap()
            if not is_wayland:
                pix = screen.grabWindow(0)

            if is_linux and is_image_blank(pix):
                _run_linux_screenshot_cli(raw_png)
                if raw_png.exists():
                    full_pix = QPixmap(str(raw_png))
                    if not full_pix.isNull():
                        screens = QApplication.screens()
                        if len(screens) <= 1:
                            pix = full_pix
                        else:
                            min_x = min(s.geometry().x() for s in screens)
                            min_y = min(s.geometry().y() for s in screens)
                            dpr = screen.devicePixelRatio()
                            x = int((geo.x() - min_x) * dpr)
                            y = int((geo.y() - min_y) * dpr)
                            w = int(geo.width() * dpr)
                            h = int(geo.height() * dpr)
                            pix = full_pix.copy(x, y, w, h)

            if not is_image_blank(pix):
                pix.save(str(out_path), "JPG", 85)
                return out_path, geo_tuple
        finally:
            if hide_self:
                self._depth = max(0, self._depth - 1)
                if self._depth == 0 and not getattr(ov, "_exiting", False) and not getattr(ov, "_hidden_by_hotkey", False):
                    ov.setWindowOpacity(1.0)
                    if not ov.isVisible():
                        ov.show()
                    ov.raise_()
                    if getattr(ov, "_vn_box", None):
                        ov._vn_box.show()
                    if getattr(ov, "_name_badge", None):
                        ov._name_badge.show()
                        ov._reposition_name_badge()
                    for w, orig_op in hidden_snapshot:
                        try:
                            w.setWindowOpacity(orig_op if orig_op > 0.05 else 1.0)
                        except Exception:
                            pass
                    if getattr(ov, "_attach_badge", None) and ov._attach_badge.isVisible():
                        ov._reposition_attach_badge()
                    if was_chat_vis or not getattr(ov, "_autohide_chat_input", True):
                        if getattr(ov, "_chat_panel", None):
                            ov._chat_panel.setWindowOpacity(1.0)
                            ov._chat_panel.show()
                            ov._reposition_chat_panel()
                    QApplication.processEvents()

        return None, geo_tuple
