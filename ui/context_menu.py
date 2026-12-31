"""Компоненты оверлея AURA 6.0.1:
- ThemedContextMenu (ПКМ-меню с живыми исчезающими кнопками в стиле всех 4 скинов);
- ThemedContinueBar (левая плашка продления режима общения с фирменной рамкой draw_themed_box_frame);
- _AttachmentBadge (значок прикреплённого файла Drag & Drop);
- _ChatDockPanel и _PixelChatShell (плавающая панель поля ввода и SoundCloud).
"""

from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui.vn_chat_box import draw_themed_box_frame

_FONT_STACK = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

_THEME_UI_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "hdr": "#F9B5D0", "fg": "#FFF5FA", "hov_bg": "#FF5C9E", "hov_fg": "#FFFFFF",
        "act_bg": "rgba(255, 92, 158, 75)", "act_bord": "#FF8EC0", "div": "rgba(249, 181, 208, 75)",
        "danger": "#FF8A8E", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        "btn_bg": "rgba(58, 31, 62, 210)", "btn_bord": "#F9B5D0",
    },
    "neko_pixel": {
        "hdr": "#FFD8A8", "fg": "#FFF6EE", "hov_bg": "#FF759F", "hov_fg": "#FFFFFF",
        "act_bg": "rgba(255, 117, 159, 75)", "act_bord": "#FFD8A8", "div": "rgba(255, 183, 197, 80)",
        "danger": "#FF9AA2", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        "btn_bg": "rgba(64, 38, 49, 215)", "btn_bord": "#FFB7C5",
    },
    "cyber_mono": {
        "hdr": "#A1A1AA", "fg": "#F5F5F7", "hov_bg": "#F5F5F7", "hov_fg": "#0D0D0F",
        "act_bg": "rgba(255, 255, 255, 42)", "act_bord": "#FFFFFF", "div": "rgba(255, 255, 255, 65)",
        "danger": "#FF6961", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        "btn_bg": "rgba(20, 20, 24, 230)", "btn_bord": "#F5F5F7",
    },
    "classic": {
        "hdr": "#FFB3D4", "fg": "#F5F5F7", "hov_bg": "#FF5C9E", "hov_fg": "#FFFFFF",
        "act_bg": "rgba(255, 92, 158, 65)", "act_bord": "#FF85B6", "div": "rgba(255, 255, 255, 35)",
        "danger": "#FF6961", "rad": "8px", "font": _FONT_STACK,
        "btn_bg": "rgba(58, 34, 54, 220)", "btn_bord": "#FF85B6",
    },
}


class ThemedContinueBar(QWidget):
    """Левая всплывающая плашка продления режима общения с фирменной рамкой выбранного скина."""

    continue_clicked = pyqtSignal()
    dismiss_clicked = pyqtSignal()

    def __init__(self, theme: str = "vn_pixel", parent=None):
        super().__init__(parent)
        self._theme = theme if theme in _THEME_UI_PALETTES else "vn_pixel"
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        self.continue_btn = QPushButton("Продолжить?")
        self.continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.continue_btn.clicked.connect(self.continue_clicked.emit)
        lay.addWidget(self.continue_btn)

        self.dismiss_btn = QPushButton("✕")
        self.dismiss_btn.setFixedSize(28, 28)
        self.dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_btn.clicked.connect(self.dismiss_clicked.emit)
        lay.addWidget(self.dismiss_btn)

        self.set_theme(self._theme)

    def set_theme(self, theme: str) -> None:
        self._theme = theme if theme in _THEME_UI_PALETTES else "vn_pixel"
        p = _THEME_UI_PALETTES[self._theme]
        self.continue_btn.setStyleSheet(
            f"QPushButton {{ background-color: {p['btn_bg']}; color: {p['fg']}; "
            f"border: 1.5px solid {p['btn_bord']}; border-radius: {p['rad']}; "
            f"padding: 5px 10px; font-size: 11.5px; font-weight: 700; font-family: {p['font']}; }}"
            f"QPushButton:hover {{ background-color: {p['hov_bg']}; color: {p['hov_fg']}; border-color: #FFFFFF; }}"
        )
        self.dismiss_btn.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {p['hdr']}; "
            f"border: 1.5px solid {p['btn_bord']}; border-radius: {p['rad']}; "
            f"font-size: 12px; font-weight: 700; font-family: {p['font']}; }}"
            f"QPushButton:hover {{ background-color: {p['hov_bg']}; color: {p['hov_fg']}; border-color: #FFFFFF; }}"
        )
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()


class _AttachmentBadge(QWidget):
    """Значок прикреплённого файла слева от бабла Ауры. При наведении курсора показывает крестик ✕ для удаления."""

    removed = pyqtSignal()

    def __init__(self, theme: str = "vn_pixel"):
        super().__init__(None)
        self._theme = theme
        self._hovered = False
        self._is_image = False
        self._filename = ""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(42, 42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_file(self, path: Path) -> None:
        self._filename = path.name
        self._is_image = path.suffix.lower() in IMAGE_EXTS
        self._hovered = False
        self.setToolTip(f"Прикреплён файл: {path.name}\n(Наведи и нажми ✕ чтобы убрать)")
        self.update()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.removed.emit()
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._hovered:
            pen = QPen(QColor("#FF5F56"), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(14, 14, 28, 28)
            p.drawLine(28, 14, 14, 28)
        else:
            pen = QPen(QColor("#FFD8E8" if self._theme != "cyber_mono" else "#FFFFFF"), 1.8)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if self._is_image:
                p.drawRoundedRect(QRectF(11, 12, 20, 18), 2.5, 2.5)
                p.drawEllipse(QPointF(16, 17), 1.8, 1.8)
                p.drawLine(13, 27, 19, 21)
                p.drawLine(19, 21, 23, 25)
                p.drawLine(23, 25, 26, 22)
                p.drawLine(26, 22, 29, 27)
            else:
                doc = QPainterPath()
                doc.moveTo(13, 10)
                doc.lineTo(24, 10)
                doc.lineTo(29, 15)
                doc.lineTo(29, 32)
                doc.lineTo(13, 32)
                doc.closeSubpath()
                p.drawPath(doc)
                p.drawLine(24, 10, 24, 15)
                p.drawLine(24, 15, 29, 15)
                p.drawLine(16, 20, 26, 20)
                p.drawLine(16, 24, 26, 24)
                p.drawLine(16, 28, 22, 28)
        p.end()


class _ChatDockPanel(QWidget):
    """Отдельная плавающая панель чата (поле ввода + твой текст + SoundCloud)."""

    def __init__(self, overlay):
        super().__init__(None)
        self._ov = overlay
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        self._ov.dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        self._ov.dropEvent(event)

    def enterEvent(self, event) -> None:
        self._ov._panel_hovered = True
        self._ov._show_chat_input()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._ov._panel_hovered = False
        if self._ov._autohide_chat_input:
            self._ov._chat_hide_timer.start(3200)
        super().leaveEvent(event)


class _PixelChatShell(QWidget):
    """Единая рамка панели ввода + SoundCloud: рисует ту же рамку, что и бабл Ауры."""

    def __init__(self, parent=None, theme: str = "vn_pixel"):
        super().__init__(parent)
        self._theme = theme
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()


class ThemedContextMenu(QWidget):
    """Кастомное всплывающее меню по ПКМ в едином стиле активного скина (vn_pixel, neko_pixel, cyber_mono, classic)."""

    _PALETTES = _THEME_UI_PALETTES

    def __init__(self, theme: str = "vn_pixel", parent=None):
        super().__init__(parent)
        self._theme = theme if theme in self._PALETTES else "vn_pixel"
        self._p = self._PALETTES[self._theme]
        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(225)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(12, 11, 12, 11)
        self._lay.setSpacing(3)
        self._live_watchers: list[tuple[QPushButton, object, QPropertyAnimation | None]] = []
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(250)
        self._live_timer.timeout.connect(self._poll_live_items)

    def add_header(self, title: str) -> None:
        lbl = QLabel(title)
        lbl.setStyleSheet(
            f"background: transparent; color: {self._p['hdr']}; font-size: 10.5px; "
            f"font-weight: 700; font-family: {self._p['font']}; padding: 2px 6px;"
        )
        self._lay.addWidget(lbl)

    def add_separator(self) -> None:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {self._p['div']}; border: none; margin: 3px 4px;")
        self._lay.addWidget(line)

    def add_item(self, text: str, callback, active: bool = False, danger: bool = False) -> None:
        prefix = "● " if active else "  "
        btn = QPushButton(f"{prefix}{text}" if active else text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fg = self._p["danger"] if danger else self._p["fg"]
        bg = self._p["act_bg"] if active else "transparent"
        bord = f"1px solid {self._p['act_bord']}" if active else "1px solid transparent"
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {fg}; border: {bord}; "
            f"border-radius: {self._p['rad']}; padding: 6px 10px; text-align: left; "
            f"font-size: 12px; font-weight: {'700' if active else '600'}; font-family: {self._p['font']}; }}"
            f"QPushButton:hover {{ background-color: {self._p['hov_bg']}; color: {self._p['hov_fg']}; }}"
        )

        def _trigger() -> None:
            self.close()
            if callback:
                callback()

        btn.clicked.connect(_trigger)
        self._lay.addWidget(btn)

    def add_live_item(self, text: str, callback, is_visible_fn, danger: bool = False) -> None:
        btn = QPushButton(text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fg = self._p["danger"] if danger else self._p["fg"]
        btn.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {fg}; border: 1px solid transparent; "
            f"border-radius: {self._p['rad']}; padding: 6px 10px; text-align: left; "
            f"font-size: 12px; font-weight: 600; font-family: {self._p['font']}; }}"
            f"QPushButton:hover {{ background-color: {self._p['hov_bg']}; color: {self._p['hov_fg']}; }}"
        )

        def _trigger() -> None:
            self.close()
            if callback:
                callback()

        btn.clicked.connect(_trigger)
        self._lay.addWidget(btn)
        self._live_watchers.append((btn, is_visible_fn, None))
        if not self._live_timer.isActive():
            self._live_timer.start()

    def _poll_live_items(self) -> None:
        if not self.isVisible():
            self._live_timer.stop()
            return
        for idx, (btn, fn, anim) in enumerate(list(self._live_watchers)):
            if not btn.isVisible() or anim is not None:
                continue
            try:
                still_on = bool(fn())
            except Exception:
                still_on = False
            if not still_on:
                a = QPropertyAnimation(btn, b"maximumHeight", self)
                a.setDuration(190)
                a.setStartValue(max(1, btn.height()))
                a.setEndValue(0)
                a.setEasingCurve(QEasingCurve.Type.OutCubic)
                a.valueChanged.connect(lambda _v: self.adjustSize())
                a.finished.connect(lambda b=btn: (b.hide(), self.adjustSize()))
                self._live_watchers[idx] = (btn, fn, a)
                a.start()

    def closeEvent(self, event) -> None:
        self._live_timer.stop()
        super().closeEvent(event)

    def popup_at(self, global_pos: QPoint) -> None:
        self.adjustSize()
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = min(global_pos.x(), geo.right() - self.width() - 6)
        y = min(global_pos.y(), geo.bottom() - self.height() - 6)
        self.move(max(geo.left() + 6, x), max(geo.top() + 6, y))
        self.show()
        self.raise_()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()
