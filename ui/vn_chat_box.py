"""Универсальное диалоговое окно ответа AURA прямо под персонажем:
пиксельные стили (Розовый VN, Неко, Монохром Терминал) + Классический тёмный,
с отдельным NameBadgeWidget (лампочка + имя), чтобы спрайт сидел намертво вплотную к баблу."""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.module_manager import get_assistant_name
from core.settings import get_aura_tag

_SANS_FONT = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"
_MONO_FONT = "'JetBrains Mono', 'Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', monospace"

PIXEL_STYLES = {"vn_pixel", "neko_pixel", "cyber_mono"}

_THEME_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "bg": "#221826",
        "bg_alpha": "242",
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
        "bg_alpha": "244",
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
        "bg_alpha": "248",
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
    "classic": {
        "bg": "#1C1C1E",
        "bg_alpha": "234",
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


def resolve_theme(theme: str) -> str:
    return theme if theme in _THEME_PALETTES else "vn_pixel"


def get_theme_palette(theme: str) -> dict[str, str]:
    return _THEME_PALETTES[resolve_theme(theme)]


def draw_themed_box_frame(p: QPainter, rect: QRectF, theme: str) -> None:
    """Рисует единую фирменную рамку (ступенчатую пиксельную с угловыми пикселями или классическую)."""
    th = resolve_theme(theme)
    is_pixel = th in PIXEL_STYLES
    pal = _THEME_PALETTES[th]
    bg = QColor(pal["bg"])
    bg.setAlpha(int(pal["bg_alpha"]))
    border = QColor(pal["border"])
    inner = QColor(pal["border_inner"])

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, not is_pixel)
    if is_pixel:
        s = 4.0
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

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(inner, 2.0))
        p.drawRect(QRectF(x + s + 1.0, y + s + 1.0, w - 2.0 * s - 2.0, h - 2.0 * s - 2.0))

        p.setPen(QPen(border, 2.0))
        p.drawPolygon(poly)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(border)
        for px, py in (
            (x + s, y + s),
            (x + w - 2.0 * s, y + s),
            (x + s, y + h - 2.0 * s),
            (x + w - 2.0 * s, y + h - 2.0 * s),
        ):
            p.drawRect(QRectF(px, py, s * 0.75, s * 0.75))
    else:
        path = QPainterPath()
        path.addRoundedRect(rect, 14.0, 14.0)
        p.setPen(QPen(border, 1.5))
        p.setBrush(bg)
        p.drawPath(path)
    p.restore()


class NameBadgeWidget(QWidget):
    """Независимая плашка с лампочкой состояния и именем Ауры поверх верхнего края бабла."""

    def __init__(self, parent=None, theme: str = "vn_pixel"):
        super().__init__(parent)
        self._theme = resolve_theme(theme)
        self._lamp_state = "idle"
        self._ui_scale = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._recalc_size()

    def set_theme(self, theme: str) -> None:
        self._theme = resolve_theme(theme)
        self._recalc_size()
        self.update()

    def set_ui_scale(self, scale: float) -> None:
        self._ui_scale = max(0.75, min(1.5, float(scale)))
        self._recalc_size()
        self.update()

    def set_lamp_state(self, state: str) -> None:
        clean = state if state in ("idle", "tg_chat", "yellow", "red") else "idle"
        if clean != self._lamp_state:
            self._lamp_state = clean
            self.update()

    def refresh_name(self) -> None:
        self._recalc_size()
        self.update()

    def _badge_text(self) -> str:
        tag = get_aura_tag().strip()
        if tag:
            return tag
        pal = _THEME_PALETTES[self._theme]
        return f"{pal.get('badge_prefix', '')}{get_assistant_name()}{pal.get('badge_suffix', '')}"

    def _recalc_size(self) -> None:
        f = self.font()
        f.setBold(True)
        f.setPointSize(max(7, int(round(9 * self._ui_scale))))
        self.setFont(f)
        fm = self.fontMetrics()
        w = max(int(round(88 * self._ui_scale)), fm.horizontalAdvance(self._badge_text()) + int(round(36 * self._ui_scale)))
        h = max(20, int(round(24 * self._ui_scale)))
        extra_top = 4 if self._theme == "neko_pixel" else 0
        self.setFixedSize(w + 4, h + extra_top)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        is_pixel = self._theme in PIXEL_STYLES
        p.setRenderHint(QPainter.RenderHint.Antialiasing, not is_pixel)
        pal = _THEME_PALETTES[self._theme]

        top_pad = 4.0 if self._theme == "neko_pixel" else 1.0
        badge_rect = QRectF(1.0, top_pad, self.width() - 3.0, self.height() - top_pad - 1.0)

        if self._theme == "neko_pixel":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["badge_bg"]))
            for ear_x in (badge_rect.left() + 6.0, badge_rect.right() - 16.0):
                p.drawRect(QRectF(ear_x, 2.0, 10.0, 4.0))
                p.drawRect(QRectF(ear_x + 2.0, 0.0, 6.0, 3.0))

        badge_bg = QColor(pal["badge_bg"])
        badge_border = QColor(pal["badge_border"])
        if is_pixel:
            p.setPen(QPen(badge_border, 2.0))
            p.setBrush(badge_bg)
            p.drawRect(badge_rect)
        else:
            bpath = QPainterPath()
            bpath.addRoundedRect(badge_rect, 8.0, 8.0)
            p.setPen(QPen(badge_border, 1.2))
            p.setBrush(badge_bg)
            p.drawPath(bpath)

        lamp_colors = {
            "idle": QColor("#2EE850"),
            "tg_chat": QColor("#FF4FA3"),
            "yellow": QColor("#FFD60A"),
            "red": QColor("#FF3B30"),
        }
        lamp_c = lamp_colors.get(self._lamp_state, lamp_colors["idle"])
        lamp_r = max(3.2, 4.0 * self._ui_scale)
        lamp_cx = badge_rect.left() + max(10.0, 12.0 * self._ui_scale)
        lamp_cy = badge_rect.center().y()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        glow_r = lamp_r * 2.1
        glow = QRadialGradient(QPointF(lamp_cx, lamp_cy), glow_r)
        glow.setColorAt(0.0, QColor(lamp_c.red(), lamp_c.green(), lamp_c.blue(), 195))
        glow.setColorAt(0.5, QColor(lamp_c.red(), lamp_c.green(), lamp_c.blue(), 95))
        glow.setColorAt(1.0, QColor(lamp_c.red(), lamp_c.green(), lamp_c.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(lamp_cx, lamp_cy), glow_r, glow_r)
        p.setPen(QPen(QColor(255, 255, 255, 95), 0.7))
        p.setBrush(lamp_c)
        p.drawEllipse(QPointF(lamp_cx, lamp_cy), lamp_r, lamp_r)
        p.restore()

        p.setPen(QColor(pal["badge_text"]))
        p.setFont(self.font())
        left_off = max(16.0, 20.0 * self._ui_scale)
        text_rect = QRectF(badge_rect.left() + left_off, badge_rect.top(), badge_rect.width() - left_off - 4.0, badge_rect.height())
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self._badge_text())
        p.end()


class PixelDialogueBox(QWidget):
    """Окно реплики помощницы прямо под спрайтом (верхняя рамка приклеена ровно к y=0 без зазора)."""

    typing_finished = pyqtSignal()

    def __init__(self, parent=None, theme: str = "vn_pixel"):
        super().__init__(parent)
        self._theme = resolve_theme(theme)
        self._ui_scale = 1.0
        self._full_text = ""
        self._shown_len = 0
        self._blink_on = True
        self._lamp_state = "idle"
        self._audio_activity = ""
        self._audio_target = 0.0
        self._audio_blend = 0.0
        self._audio_phase = 0.0
        self._audio_timer = QTimer(self)
        self._audio_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._audio_timer.setInterval(24)
        self._audio_timer.timeout.connect(self._on_audio_anim_tick)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(84)
        self.setMaximumHeight(178)

        self._type_timer = QTimer(self)
        self._type_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._type_timer.setInterval(38)
        self._type_timer.timeout.connect(self._on_type_tick)

        self._blink_timer = QTimer(self)
        self._blink_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._blink_timer.setInterval(520)
        self._blink_timer.timeout.connect(self._on_blink_tick)
        self._blink_timer.start()

        self._build_ui()
        self.set_theme(self._theme)

    def _build_ui(self) -> None:
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(10, 14, 10, 8)
        self._root.setSpacing(0)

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
        self._root.addWidget(self._scroll)

    def _palette(self) -> dict[str, str]:
        return _THEME_PALETTES[resolve_theme(self._theme)]

    def is_typing(self) -> bool:
        return self._type_timer.isActive()

    def set_theme(self, theme: str) -> None:
        self._theme = resolve_theme(theme)
        pal = self._palette()
        base_fs = 12.5 if self._theme in PIXEL_STYLES else 13.0
        font_size = f"{max(9.0, base_fs * self._ui_scale):.1f}px"
        radius = "0px" if self._theme in PIXEL_STYLES else "3px"

        top_m = max(12, int(round(14 * self._ui_scale)))
        side_m = max(8, int(round(10 * self._ui_scale)))
        bot_m = max(6, int(round(8 * self._ui_scale)))
        self._root.setContentsMargins(side_m, top_m, side_m, bot_m)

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
                padding: 2px 4px;
                font-size: {font_size};
                font-family: {pal["font"]};
            }}
            """
        )
        self._refresh_displayed_text()
        self.update()

    def set_ui_scale(self, scale: float) -> None:
        self._ui_scale = max(0.75, min(1.5, float(scale)))
        self.setMinimumHeight(int(round(78 * self._ui_scale)))
        self.setMaximumHeight(int(round(178 * self._ui_scale)))
        self.set_theme(self._theme)
        self._adjust_box_height()

    def set_lamp_state(self, state: str) -> None:
        self._lamp_state = state if state in ("idle", "tg_chat", "yellow", "red") else "idle"

    def set_audio_activity(self, mode: str) -> None:
        clean = mode if mode in ("mic", "voice") else ""
        if clean:
            self._audio_activity = clean
            self._audio_target = 1.0
            if not self._audio_timer.isActive():
                self._audio_timer.start()
        else:
            self._audio_target = 0.0
            if not self._audio_timer.isActive() and self._audio_blend > 0.01:
                self._audio_timer.start()

    def _on_audio_anim_tick(self) -> None:
        self._audio_phase = (self._audio_phase + 0.11) % (math.tau * 8)
        self._audio_blend += (self._audio_target - self._audio_blend) * 0.14
        if self._audio_target == 0.0 and self._audio_blend < 0.02:
            self._audio_blend = 0.0
            self._audio_activity = ""
            self._audio_timer.stop()
        self.update()

    def refresh_name(self) -> None:
        self.update()

    def reposition(self, _anchor=None) -> None:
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
        inner_w = max(180, self.width() - 32)
        probe = QLabel(self._full_text or " ")
        probe.setWordWrap(True)
        probe.setFont(self._label.font())
        probe.setStyleSheet(self._label.styleSheet())
        text_h = probe.heightForWidth(inner_w)
        if text_h <= 0:
            text_h = probe.sizeHint().height()
        target_h = max(
            int(round(78 * self._ui_scale)),
            min(int(round(176 * self._ui_scale)), text_h + int(round(36 * self._ui_scale))),
        )
        self.setFixedHeight(target_h)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._type_timer.isActive():
            self.finish_typewriter()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        box_rect = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
        draw_themed_box_frame(p, box_rect, self._theme)

        # Плавная 60fps мини-волна голоса/микрофона внутри верхнего правого угла (не налезает на рамку!)
        if self._audio_blend > 0.02:
            is_pixel = self._theme in PIXEL_STYLES
            pal = self._palette()
            base_col = QColor("#FF5F56") if self._audio_activity == "mic" else QColor(pal["accent"])
            base_col.setAlpha(int(215 * self._audio_blend))
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, not is_pixel)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base_col)

            eq_x = self.width() - 44.0
            eq_y = 14.0
            for idx_b in range(5):
                wave = 0.5 + 0.5 * math.sin(self._audio_phase + idx_b * 0.95)
                bar_h = (3.0 + 7.5 * wave) * self._audio_blend
                if is_pixel:
                    p.drawRect(QRectF(eq_x + idx_b * 5.0, eq_y - bar_h / 2.0, 3.0, bar_h))
                else:
                    p.drawRoundedRect(QRectF(eq_x + idx_b * 5.0, eq_y - bar_h / 2.0, 3.0, bar_h), 1.5, 1.5)
            p.restore()
        p.end()
