"""Боковая панель для больших подробных ответов AURA (4 скина + плавное следование за персонажем без телепортаций)."""

from PyQt6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import LONG_TEXT_SIDE
from core.module_manager import get_assistant_name
from core.settings import load_settings, update_settings
from ui.vn_chat_box import draw_themed_box_frame

_FONT_STACK = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"
_MONO_STACK = "'JetBrains Mono', 'Cascadia Mono', 'Consolas', monospace"

_THEME_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "title": "#FFD8E8",
        "text": "#FFF5FA",
        "text_bg": "rgba(24, 15, 29, 215)",
        "border": "#F9B5D0",
        "btn_bg": "#3A1F3E",
        "btn_hov": "#FF5C9E",
        "btn_fg": "#FFD8E8",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO_STACK,
        "scroll": "#FF8EC0",
    },
    "neko_pixel": {
        "title": "#FFD8A8",
        "text": "#FFF6EE",
        "text_bg": "rgba(28, 19, 24, 218)",
        "border": "#FFB7C5",
        "btn_bg": "#402631",
        "btn_hov": "#FF759F",
        "btn_fg": "#FFD8A8",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO_STACK,
        "scroll": "#FFB7C5",
    },
    "cyber_mono": {
        "title": "#FFFFFF",
        "text": "#F5F5F7",
        "text_bg": "rgba(8, 8, 10, 232)",
        "border": "#F5F5F7",
        "btn_bg": "#141418",
        "btn_hov": "#3A3A44",
        "btn_fg": "#FFFFFF",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO_STACK,
        "scroll": "#D1D1D6",
    },
    "classic": {
        "title": "#FFFFFF",
        "text": "#F2F2F7",
        "text_bg": "rgba(20, 20, 24, 220)",
        "border": "#5A5A62",
        "btn_bg": "#3A2236",
        "btn_hov": "#FF5C9E",
        "btn_fg": "#FFE4F0",
        "rad": "10px",
        "bw": "1.5px",
        "font": _FONT_STACK,
        "scroll": "#FF85B6",
    },
}


class LongTextPanel(QWidget):
    """Плавающая боковая панель для длинных ответов с плавным следованием за Аурой и мягким перелётом позади неё у краёв экрана."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._side = str(load_settings().get("long_text_side", LONG_TEXT_SIDE) or LONG_TEXT_SIDE)
        self._actual_side = self._side
        self._theme = str(load_settings().get("chat_style", "vn_pixel") or "vn_pixel")
        self._anchor = None
        self._drag_pos: QPoint | None = None
        self._chase_target: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(460, 320)

        self._anim_group = QParallelAnimationGroup(self)
        self._pos_anim = QPropertyAnimation(self, b"pos", self)
        self._pos_anim.setDuration(280)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._op_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._op_anim.setDuration(240)
        self._op_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_group.addAnimation(self._pos_anim)
        self._anim_group.addAnimation(self._op_anim)

        # Плавный 60fps-догоняющий таймер: панель мягко скользит за Аурой и плавно перелетает за её спиной у краёв экрана!
        self._chase_timer = QTimer(self)
        self._chase_timer.setInterval(16)
        self._chase_timer.timeout.connect(self._step_chase)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)

        self._title_lbl = QLabel(f"{get_assistant_name()} — Подробный ответ")
        hdr.addWidget(self._title_lbl, stretch=1)

        self._copy_btn = QPushButton("Копировать")
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setFixedHeight(28)
        self._copy_btn.clicked.connect(self._on_copy)
        hdr.addWidget(self._copy_btn)

        self._flip_btn = QPushButton("⇄")
        self._flip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._flip_btn.setFixedSize(30, 28)
        self._flip_btn.setToolTip("Плавно переместить окно на другую сторону от персонажа")
        self._flip_btn.clicked.connect(self._on_flip_side)
        hdr.addWidget(self._flip_btn)

        self._close_btn = QPushButton("✕")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setFixedSize(30, 28)
        self._close_btn.clicked.connect(self._smooth_hide)
        hdr.addWidget(self._close_btn)

        root.addLayout(hdr)

        self._text_view = QPlainTextEdit()
        self._text_view.setReadOnly(True)
        self._text_view.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        root.addWidget(self._text_view, stretch=1)

        self.set_theme(self._theme)

    def set_theme(self, theme: str) -> None:
        clean = theme if theme in _THEME_PALETTES else "vn_pixel"
        self._theme = clean
        p = _THEME_PALETTES[clean]

        self._title_lbl.setStyleSheet(
            f"background: transparent; border: none; color: {p['title']}; "
            f"font-size: 13.5px; font-weight: 700; font-family: {p['font']};"
        )
        btn_css = (
            f"QPushButton {{ background-color: {p['btn_bg']}; color: {p['btn_fg']}; "
            f"border: {p['bw']} solid {p['border']}; border-radius: {p['rad']}; "
            f"padding: 2px 10px; font-size: 11.5px; font-weight: 700; font-family: {p['font']}; }}"
            f"QPushButton:hover {{ background-color: {p['btn_hov']}; color: #FFFFFF; border-color: #FFFFFF; }}"
        )
        self._copy_btn.setStyleSheet(btn_css)
        icon_css = btn_css.replace("padding: 2px 10px;", "padding: 0px;")
        self._flip_btn.setStyleSheet(icon_css)
        self._close_btn.setStyleSheet(icon_css)

        self._text_view.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {p['text_bg']}; color: {p['text']}; "
            f"border: {p['bw']} solid {p['border']}; border-radius: {p['rad']}; "
            f"padding: 10px 12px; font-size: 12.5px; font-family: {p['font']}; "
            f"selection-background-color: {p['btn_hov']}; selection-color: #FFFFFF; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 7px; margin: 3px 1px; }}"
            f"QScrollBar::handle:vertical {{ background: {p['scroll']}; border-radius: 3px; min-height: 24px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}"
        )
        self.update()

    def _compute_target_pos(self, anchor: QWidget) -> tuple[QPoint, str]:
        screen = QApplication.screenAt(anchor.frameGeometry().center()) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1920, 1080).toRect()

        a_geo = anchor.frameGeometry()
        gap = 10
        actual_side = self._side
        if self._side == "right":
            x = a_geo.right() + gap
            if x + self.width() > geo.right() - 6:
                x = a_geo.left() - self.width() - gap
                actual_side = "left"
        else:
            x = a_geo.left() - self.width() - gap
            if x < geo.left() + 6:
                x = a_geo.right() + gap
                actual_side = "right"

        x = max(geo.left() + 6, min(geo.right() - self.width() - 6, x))
        y = a_geo.bottom() - self.height()
        y = max(geo.top() + 6, min(geo.bottom() - self.height() - 6, y))
        return QPoint(x, y), actual_side

    def _step_chase(self) -> None:
        if self._chase_target is None or not self.isVisible() or self._drag_pos is not None:
            self._chase_timer.stop()
            return
        cur = self.pos()
        dx = self._chase_target.x() - cur.x()
        dy = self._chase_target.y() - cur.y()
        if abs(dx) <= 1 and abs(dy) <= 1:
            self.move(self._chase_target)
            self._chase_timer.stop()
            return
        # При перелёте на другую сторону (большой dx) — чуть мягче, чтобы был виден плавный проезд за спиной Ауры
        factor = 0.22 if abs(dx) > 120 else 0.34
        nx = cur.x() + int(round(dx * factor))
        ny = cur.y() + int(round(dy * factor))
        if nx == cur.x() and dx != 0:
            nx += 1 if dx > 0 else -1
        if ny == cur.y() and dy != 0:
            ny += 1 if dy > 0 else -1
        self.move(nx, ny)

    def set_side(self, side: str, animated: bool = True) -> None:
        self._side = "right" if str(side).lower() == "right" else "left"
        update_settings(long_text_side=self._side)
        if self._anchor is not None and self.isVisible():
            self.follow_anchor(self._anchor, animated=animated)

    def _on_flip_side(self) -> None:
        self.set_side("right" if self._side == "left" else "left", animated=True)

    def _on_copy(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._text_view.toPlainText())
        self._copy_btn.setText("Скопировано!")
        QTimer.singleShot(1400, lambda: self._copy_btn.setText("Копировать"))

    def _smooth_hide(self) -> None:
        if not self.isVisible():
            return
        self._chase_timer.stop()
        self._anim_group.stop()
        try:
            self._anim_group.finished.disconnect()
        except Exception:
            pass
        cur = self.pos()
        dx = 26 if self._actual_side == "left" else -26
        self._pos_anim.setDuration(200)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._pos_anim.setStartValue(cur)
        self._pos_anim.setEndValue(QPoint(cur.x() + dx, cur.y()))
        self._op_anim.setDuration(180)
        self._op_anim.setStartValue(self.windowOpacity())
        self._op_anim.setEndValue(0.0)
        self._anim_group.finished.connect(self.hide)
        self._anim_group.start()

    def show_text(self, text: str, anchor: QWidget) -> None:
        self._anchor = anchor
        self._title_lbl.setText(f"{get_assistant_name()} — Подробный ответ")
        self._text_view.setPlainText((text or "").strip())
        line_cnt = max(4, len((text or "").splitlines()) + len(text or "") // 52)
        target_h = max(240, min(520, 96 + line_cnt * 20))
        self.setFixedSize(460, target_h)

        target, actual_side = self._compute_target_pos(anchor)
        self._actual_side = actual_side
        self._anim_group.stop()
        self._chase_timer.stop()
        try:
            self._anim_group.finished.disconnect()
        except Exception:
            pass

        if self.isVisible() and self.windowOpacity() > 0.85:
            self.follow_anchor(anchor, animated=True)
            if anchor:
                anchor.raise_()
            return

        dx = 32 if actual_side == "left" else -32
        self.move(QPoint(target.x() + dx, target.y()))
        self.setWindowOpacity(0.0)
        self.show()
        # Держим Ауру поверх панели, чтобы панель плавно выезжала и перелетала прямо за ней!
        if anchor:
            anchor.raise_()

        self._pos_anim.setDuration(270)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pos_anim.setStartValue(self.pos())
        self._pos_anim.setEndValue(target)
        self._op_anim.setDuration(230)
        self._op_anim.setStartValue(0.0)
        self._op_anim.setEndValue(1.0)
        self._anim_group.start()

    def follow_anchor(self, anchor: QWidget, animated: bool = True) -> None:
        if anchor is None or self._drag_pos is not None:
            return
        self._anchor = anchor
        target, actual_side = self._compute_target_pos(anchor)
        side_changed = actual_side != self._actual_side
        self._actual_side = actual_side

        if side_changed or animated or self.isVisible():
            self._anim_group.stop()
            if side_changed:
                # Аура поверх панели, чтобы панель плавно проехала прямо за ней на другую сторону!
                anchor.raise_()
            self._chase_target = target
            if not self._chase_timer.isActive():
                self._chase_timer.start()
        else:
            self.move(target)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._chase_timer.stop()
            self._anim_group.stop()
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()
