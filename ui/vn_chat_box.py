"""Универсальное диалоговое окно ответа AURA 5.7 прямо под персонажем:
пиксельные стили (Розовый VN, Неко, Монохром Терминал) + Стекло Сакуры и Классический macOS,
с плавным появлением букв (typewriter)."""

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.module_manager import get_assistant_name

_SANS_FONT = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"
_MONO_FONT = "'JetBrains Mono', 'Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', monospace"

PIXEL_STYLES = {"vn_pixel", "neko_pixel", "cyber_mono"}

_THEME_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "bg": "#221826",
        "bg_alpha": "240",
        "border": "#F9B5D0",
        "border_inner": "#6E3B59",
        "badge_bg": "#FF6FA8",
        "badge_border": "#FFD8E8",
        "badge_text": "#FFFFFF",
        "text": "#FFF5FA",
        "accent": "#F9B5D0",
        "scroll_handle": "rgba(249, 181, 208, 130)",
        "font": _MONO_FONT,
        "badge_suffix": " ♡",
        "cursor": " ▼",
    },
    "neko_pixel": {
        "bg": "#281C22",
        "bg_alpha": "242",
        "border": "#FFB7C5",
        "border_inner": "#FFD8A8",
        "badge_bg": "#FF85A1",
        "badge_border": "#FFE5B4",
        "badge_text": "#FFFDF9",
        "text": "#FFF6EE",
        "accent": "#FFD8A8",
        "scroll_handle": "rgba(255, 183, 197, 145)",
        "font": _MONO_FONT,
        "badge_suffix": " ฅ^•ﻌ•^ฅ",
        "cursor": " ♡",
    },
    "cyber_mono": {
        "bg": "#0D0D0F",
        "bg_alpha": "246",
        "border": "#F5F5F7",
        "border_inner": "#52525A",
        "badge_bg": "#F5F5F7",
        "badge_border": "#FFFFFF",
        "badge_text": "#0D0D0F",
        "text": "#F5F5F7",
        "accent": "#FFFFFF",
        "scroll_handle": "rgba(245, 245, 247, 150)",
        "font": _MONO_FONT,
        "badge_prefix": "> ",
        "badge_suffix": "_",
        "cursor": " █",
    },
    "sakura_glass": {
        "bg": "#301828",
        "bg_alpha": "224",
        "border": "#FFAAD4",
        "border_inner": "#7A3B5E",
        "badge_bg": "#FF6FA8",
        "badge_border": "#FFD1E6",
        "badge_text": "#FFFFFF",
        "text": "#FFF0F7",
        "accent": "#FFB8DA",
        "scroll_handle": "rgba(255, 174, 212, 125)",
        "font": _SANS_FONT,
        "badge_suffix": " ✿",
        "cursor": "",
    },
    "classic": {
        "bg": "#1C1C1E",
        "bg_alpha": "230",
        "border": "#5A5A60",
        "border_inner": "#3A3A3E",
        "badge_bg": "#3A3A3E",
        "badge_border": "#7A7A82",
        "badge_text": "#F5F5F7",
        "text": "#F5F5F7",
        "accent": "#AEAEB2",
        "scroll_handle": "rgba(255, 255, 255, 80)",
        "font": _SANS_FONT,
        "badge_suffix": "",
        "cursor": "",
    },
}


class PixelDialogueBox(QWidget):
    """Окно реплики помощницы (встраивается прямо под спрайтом) с плавным появлением букв."""

    typing_finished = pyqtSignal()

    def __init__(self, parent=None, theme: str = "vn_pixel"):
        super().__init__(parent)
        self._theme = theme if theme in _THEME_PALETTES else "vn_pixel"
        self._full_text = ""
        self._shown_len = 0
        self._blink_on = True

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(88)
        self.setMaximumHeight(178)

        self._type_timer = QTimer(self)
        self._type_timer.setInterval(38)
        self._type_timer.timeout.connect(self._on_type_tick)

        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(520)
        self._blink_timer.timeout.connect(self._on_blink_tick)
        self._blink_timer.start()

        self._build_ui()
        self.set_theme(self._theme)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 18, 10, 8)
        root.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._scroll.setWidget(self._label)
        root.addWidget(self._scroll)

    def _palette(self) -> dict[str, str]:
        return _THEME_PALETTES.get(self._theme, _THEME_PALETTES["vn_pixel"])

    def is_typing(self) -> bool:
        return self._type_timer.isActive()

    def set_theme(self, theme: str) -> None:
        self._theme = theme if theme in _THEME_PALETTES else "vn_pixel"
        pal = self._palette()
        font_size = "12.5px" if self._theme in PIXEL_STYLES else "13px"
        radius = "0px" if self._theme in PIXEL_STYLES else "3px"

        self._scroll.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollArea > QWidget > QWidget {{
                background: transparent;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 5px;
                margin: 2px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {pal["scroll_handle"]};
                border-radius: {radius};
                min-height: 18px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            """
        )
        self._label.setStyleSheet(
            f"""
            QLabel {{
                background: transparent;
                color: {pal["text"]};
                padding: 4px 6px;
                font-size: {font_size};
                font-family: {pal["font"]};
            }}
            """
        )
        self._refresh_displayed_text()
        self.update()

    def refresh_name(self) -> None:
        self.update()

    def reposition(self, _anchor=None) -> None:
        """Оставлено для совместимости: виджет встроен прямо в layout оверлея под спрайтом."""
        self.update()

    def set_text(self, text: str, animate: bool = True) -> None:
        clean = (text or "").strip()
        if clean == self._full_text and not self._type_timer.isActive():
            self._adjust_box_height()
            return

        self._full_text = clean
        self._type_timer.stop()

        if not clean:
            self._shown_len = 0
            self._label.setText("")
            self._adjust_box_height()
            return

        if not animate:
            self._shown_len = len(clean)
            self._refresh_displayed_text()
            self._adjust_box_height()
            return

        self._shown_len = 0
        self._label.setText("")
        self._adjust_box_height()
        self._type_timer.start()

    def finish_typewriter(self) -> None:
        if self._type_timer.isActive():
            self._type_timer.stop()
            self._shown_len = len(self._full_text)
            self._refresh_displayed_text()
            self._adjust_box_height()
            self.typing_finished.emit()

    def _on_type_tick(self) -> None:
        total = len(self._full_text)
        if self._shown_len >= total:
            self._type_timer.stop()
            self._refresh_displayed_text()
            self.typing_finished.emit()
            return

        step = 1 if total <= 180 else (2 if total <= 340 else 3)
        self._shown_len = min(total, self._shown_len + step)
        self._refresh_displayed_text()
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

        if self._shown_len >= total:
            self._type_timer.stop()
            self._refresh_displayed_text()
            self.typing_finished.emit()

    def _on_blink_tick(self) -> None:
        if not self.isVisible() or not self._full_text:
            return
        self._blink_on = not self._blink_on
        if not self._type_timer.isActive():
            self._refresh_displayed_text()

    def _refresh_displayed_text(self) -> None:
        pal = self._palette()
        part = self._full_text[: self._shown_len]
        cursor = pal.get("cursor", "")
        if cursor:
            if self._type_timer.isActive():
                suffix = " ▌" if self._theme == "cyber_mono" else ""
            else:
                suffix = cursor if self._blink_on else (" " * len(cursor))
            self._label.setText(part + suffix)
        else:
            self._label.setText(part)

    def _adjust_box_height(self) -> None:
        inner_w = max(220, self.width() - 36)
        probe = QLabel(self._full_text or " ")
        probe.setWordWrap(True)
        probe.setFont(self._label.font())
        probe.setStyleSheet(self._label.styleSheet())
        text_h = probe.heightForWidth(inner_w)
        if text_h <= 0:
            text_h = probe.sizeHint().height()
        target_h = max(84, min(176, text_h + 44))
        self.setFixedHeight(target_h)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._type_timer.isActive():
            self.finish_typewriter()
            event.accept()
            return
        super().mousePressEvent(event)

    def _draw_pixel_frame(self, p: QPainter, rect: QRectF, bg: QColor, border: QColor, inner: QColor) -> None:
        """Рисует аккуратную ступенчатую пиксельную рамку (pixel-art stepped corners)."""
        s = 4.0  # размер пиксельного шага
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()

        poly = QPolygonF([
            QPointF(x + s, y),
            QPointF(x + w - s, y),
            QPointF(x + w - s, y + s),
            QPointF(x + w, y + s),
            QPointF(x + w, y + h - s),
            QPointF(x + w - s, y + h - s),
            QPointF(x + w - s, y + h),
            QPointF(x + s, y + h),
            QPointF(x + s, y + h - s),
            QPointF(x, y + h - s),
            QPointF(x, y + s),
            QPointF(x + s, y + s),
        ])

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawPolygon(poly)

        # Внутренняя пиксельная обводка
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(inner, 2.0))
        p.drawRect(QRectF(x + s + 1.0, y + s + 1.0, w - 2.0 * s - 2.0, h - 2.0 * s - 2.0))

        # Внешняя ступенчатая пиксельная рамка
        p.setPen(QPen(border, 2.0))
        p.drawPolygon(poly)

        # Угловые пиксели для чёткого ретро-эффекта
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(border)
        for px, py in (
            (x + s, y + s),
            (x + w - 2.0 * s, y + s),
            (x + s, y + h - 2.0 * s),
            (x + w - 2.0 * s, y + h - 2.0 * s),
        ):
            p.drawRect(QRectF(px, py, s * 0.75, s * 0.75))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        is_pixel = self._theme in PIXEL_STYLES
        p.setRenderHint(QPainter.RenderHint.Antialiasing, not is_pixel)

        pal = self._palette()
        bg = QColor(pal["bg"])
        bg.setAlpha(int(pal["bg_alpha"]))
        border = QColor(pal["border"])
        inner = QColor(pal["border_inner"])

        top_offset = 8.0
        box_rect = QRectF(2.0, top_offset, self.width() - 4.0, self.height() - top_offset - 2.0)

        if is_pixel:
            self._draw_pixel_frame(p, box_rect, bg, border, inner)
        else:
            radius = 16.0 if self._theme == "sakura_glass" else 14.0
            path = QPainterPath()
            path.addRoundedRect(box_rect, radius, radius)
            p.setPen(QPen(border, 1.5))
            p.setBrush(bg)
            p.drawPath(path)

        # Плашка имени сверху слева
        name = get_assistant_name()
        badge_text = f"{pal.get('badge_prefix', '')}{name}{pal.get('badge_suffix', '')}"
        fm = self.fontMetrics()
        badge_w = max(76.0, float(fm.horizontalAdvance(badge_text)) + 26.0)
        badge_h = 22.0
        badge_rect = QRectF(14.0, 0.0, badge_w, badge_h)

        # Для стиля neko_pixel рисуем маленькие пиксельные кошачьи ушки над плашкой имени!
        if self._theme == "neko_pixel":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["badge_bg"]))
            for ear_x in (badge_rect.left() + 6.0, badge_rect.right() - 16.0):
                p.drawRect(QRectF(ear_x, 0.0, 10.0, 4.0))
                p.drawRect(QRectF(ear_x + 2.0, -2.0, 6.0, 3.0))

        badge_bg = QColor(pal["badge_bg"])
        badge_border = QColor(pal["badge_border"])
        if is_pixel:
            p.setPen(QPen(badge_border, 2.0))
            p.setBrush(badge_bg)
            p.drawRect(badge_rect)
        else:
            bpath = QPainterPath()
            bpath.addRoundedRect(badge_rect, 9.0, 9.0)
            p.setPen(QPen(badge_border, 1.2))
            p.setBrush(badge_bg)
            p.drawPath(bpath)

        p.setPen(QColor(pal["badge_text"]))
        f = p.font()
        f.setBold(True)
        f.setPointSize(9)
        p.setFont(f)
        p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)
        p.end()
