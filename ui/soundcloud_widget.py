"""Встроенная секция SoundCloud и кастомные кнопки оверлея AURA:
все значки рисуются процедурно через QPainter и меняют стиль под каждый из 4 скинов:
- vn_pixel: чёткий розовый пиксель-арт (визуальная новелла)
- neko_pixel: тёплый пиксель-арт с кошачьими акцентами (ушки/лапки)
- cyber_mono: острый монохромный терминальный кибер-стиль
- classic: плавная векторная графика macOS с антиалиасингом."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.event_bus import event_bus
from core.settings import load_settings, update_settings
from ui.setup_wizard import PinkComboBox, PinkParticleSlider

_SANS = "Segoe UI"
_MONO = "JetBrains Mono"

_SC_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "div": "rgba(249, 181, 208, 120)",
        "bg": "#321C38",
        "bg_hov": "#FF5C9E",
        "inner": "#6E3B59",
        "bord": "#F9B5D0",
        "fg": "#FFE4F0",
        "fg_accent": "#FF8EC0",
        "fg_hov": "#FFFFFF",
        "is_pixel": "1",
        "font": _MONO,
    },
    "neko_pixel": {
        "div": "rgba(255, 183, 197, 130)",
        "bg": "#3B232D",
        "bg_hov": "#FF759F",
        "inner": "#8A5448",
        "bord": "#FFB7C5",
        "fg": "#FFE5B4",
        "fg_accent": "#FFB7C5",
        "fg_hov": "#FFFFFF",
        "is_pixel": "1",
        "font": _MONO,
    },
    "cyber_mono": {
        "div": "rgba(245, 245, 247, 130)",
        "bg": "#151519",
        "bg_hov": "#3A3A44",
        "inner": "#52525A",
        "bord": "#F5F5F7",
        "fg": "#FFFFFF",
        "fg_accent": "#A1A1AA",
        "fg_hov": "#FFFFFF",
        "is_pixel": "1",
        "font": _MONO,
    },
    "classic": {
        "div": "rgba(255, 255, 255, 38)",
        "bg": "#322030",
        "bg_hov": "#FF5C9E",
        "inner": "#5A3854",
        "bord": "#FF85B6",
        "fg": "#FFE4F0",
        "fg_accent": "#FF9ECD",
        "fg_hov": "#FFFFFF",
        "is_pixel": "0",
        "font": _SANS,
    },
}


def _draw_pixel_grid(p: QPainter, cx: float, cy: float, px: float, grid: list[str], color: QColor, accent: QColor) -> None:
    """Рисует пиксельную матрицу ('#' = основной цвет, '*' = акцентный цвет) строго по сетке."""
    rows = len(grid)
    cols = max((len(r) for r in grid), default=0)
    ox = round(cx - (cols * px) / 2.0)
    oy = round(cy - (rows * px) / 2.0)
    p.setPen(Qt.PenStyle.NoPen)
    for r_idx, row in enumerate(grid):
        for c_idx, ch in enumerate(row):
            if ch == "#":
                p.setBrush(color)
                p.drawRect(QRectF(ox + c_idx * px, oy + r_idx * px, px, px))
            elif ch == "*":
                p.setBrush(accent)
                p.drawRect(QRectF(ox + c_idx * px, oy + r_idx * px, px, px))


# Пиксельные матрицы 9x9 под каждый скин (vn_pixel / neko_pixel / cyber_mono)
_PIXEL_ICONS: dict[str, dict[str, list[str]]] = {
    "play": {
        "vn_pixel": [
            "..#......",
            "..###....",
            "..#####..",
            "..######*",
            "..#####..",
            "..###....",
            "..#......",
        ],
        "neko_pixel": [
            ".*.....*.",
            "..#......",
            "..###....",
            "..#####..",
            "..###....",
            "..#......",
        ],
        "cyber_mono": [
            "..##.....",
            "..#.##...",
            "..#..##..",
            "..#...#..",
            "..#..##..",
            "..#.##...",
            "..##.....",
        ],
    },
    "plus": {
        "vn_pixel": [
            "...#...",
            "...#...",
            "...#...",
            "###*###",
            "...#...",
            "...#...",
            "...#...",
        ],
        "neko_pixel": [
            "*..#..*",
            "...#...",
            "#######",
            "...#...",
            "...#...",
        ],
        "cyber_mono": [
            "...#...",
            "...#...",
            "##.#.##",
            "...*...",
            "##.#.##",
            "...#...",
            "...#...",
        ],
    },
    "prev": {
        "vn_pixel": [
            "#....#.",
            "#...##.",
            "#..###.",
            "#*####.",
            "#..###.",
            "#...##.",
            "#....#.",
        ],
        "neko_pixel": [
            "#....*.",
            "#...##.",
            "#..###.",
            "#..###.",
            "#...##.",
            "#....*.",
        ],
        "cyber_mono": [
            "#....##",
            "#...#.#",
            "#..#..#",
            "#.#...#",
            "#..#..#",
            "#...#.#",
            "#....##",
        ],
    },
    "next": {
        "vn_pixel": [
            ".#....#",
            ".##...#",
            ".###..#",
            ".####*#",
            ".###..#",
            ".##...#",
            ".#....#",
        ],
        "neko_pixel": [
            ".*....#",
            ".##...#",
            ".###..#",
            ".###..#",
            ".##...#",
            ".*....#",
        ],
        "cyber_mono": [
            "##....#",
            "#.#...#",
            "#..#..#",
            "#...#.#",
            "#..#..#",
            "#.#...#",
            "##....#",
        ],
    },
    "pause": {
        "vn_pixel": [
            "#....#.#",
            "##...#.#",
            "###..#.#",
            "###*.#.#",
            "###..#.#",
            "##...#.#",
            "#....#.#",
        ],
        "neko_pixel": [
            "#....*.*",
            "##...#.#",
            "###..#.#",
            "###..#.#",
            "##...#.#",
            "#....#.#",
        ],
        "cyber_mono": [
            "##...#.#",
            "#.#..#.#",
            "#..#.#.#",
            "#..#.#.#",
            "#.#..#.#",
            "##...#.#",
        ],
    },
    "stop": {
        "vn_pixel": [
            ".#####.",
            "#######",
            "###*###",
            "#######",
            ".#####.",
        ],
        "neko_pixel": [
            "#.....#",
            "#######",
            "##*#*##",
            "#######",
            ".#####.",
        ],
        "cyber_mono": [
            "#######",
            "#.....#",
            "#..#..#",
            "#.....#",
            "#######",
        ],
    },
    "mic": {
        "vn_pixel": [
            "..###..",
            ".#####.",
            ".##*##.",
            ".#####.",
            "#..#..#",
            ".#####.",
            "...#...",
            ".#####.",
        ],
        "neko_pixel": [
            ".#...#.",
            ".#####.",
            ".##*##.",
            ".#####.",
            "#.....#",
            ".#####.",
            "...#...",
            "..###..",
        ],
        "cyber_mono": [
            "..###..",
            ".#...#.",
            ".#.#.#.",
            ".#...#.",
            "#..#..#",
            ".#####.",
            "...#...",
            ".#####.",
        ],
    },
    "eye": {
        "vn_pixel": [
            "..#####..",
            ".##...##.",
            "##.###.##",
            "##.#*#.##",
            "##.###.##",
            ".##...##.",
            "..#####..",
        ],
        "neko_pixel": [
            ".*#####*.",
            ".##...##.",
            "##..#..##",
            "##..*..##",
            "##..#..##",
            ".##...##.",
            "..#####..",
        ],
        "cyber_mono": [
            "..#####..",
            ".#.....#.",
            "#..###..#",
            "#..#.#..#",
            "#..###..#",
            ".#.....#.",
            "..#####..",
        ],
    },
    "camera": {
        "vn_pixel": [
            "..#####..",
            "#########",
            "##.###.##",
            "##.#*#.##",
            "##.###.##",
            "#########",
        ],
        "neko_pixel": [
            "#.......#",
            "#########",
            "##.###.##",
            "##.#*#.##",
            "##.###.##",
            "#########",
        ],
        "cyber_mono": [
            "..#####..",
            "#########",
            "#..###..#",
            "#..#.#..#",
            "#..###..#",
            "#########",
        ],
    },
    "timer": {
        "vn_pixel": [
            "..###..",
            "...#...",
            ".#####.",
            "#..#..#",
            "#..##.#",
            "#.....#",
            ".#####.",
        ],
        "neko_pixel": [
            "#.....#",
            ".#####.",
            "#..#..#",
            "#..#*##",
            "#.....#",
            ".#####.",
        ],
        "cyber_mono": [
            "..###..",
            ".#...#.",
            "#..#..#",
            "#..##.#",
            "#.....#",
            ".#...#.",
            "..###..",
        ],
    },
}


def _draw_classic_vector_icon(p: QPainter, kind: str, cx: float, cy: float, r: float, color: QColor, accent: QColor) -> None:
    """Рисует плавную векторную иконку macOS (скин classic) с антиалиасингом."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, max(1.5, r * 0.22))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    if kind == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        poly = QPolygonF([
            QPointF(cx - r * 0.50, cy - r * 0.72),
            QPointF(cx + r * 0.72, cy),
            QPointF(cx - r * 0.50, cy + r * 0.72),
        ])
        p.drawPolygon(poly)
    elif kind == "plus":
        p.drawLine(QPointF(cx - r * 0.65, cy), QPointF(cx + r * 0.65, cy))
        p.drawLine(QPointF(cx, cy - r * 0.65), QPointF(cx, cy + r * 0.65))
    elif kind == "prev":
        p.drawLine(QPointF(cx - r * 0.65, cy - r * 0.6), QPointF(cx - r * 0.65, cy + r * 0.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([
            QPointF(cx + r * 0.68, cy - r * 0.62),
            QPointF(cx - r * 0.42, cy),
            QPointF(cx + r * 0.68, cy + r * 0.62),
        ]))
    elif kind == "next":
        p.drawLine(QPointF(cx + r * 0.65, cy - r * 0.6), QPointF(cx + r * 0.65, cy + r * 0.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([
            QPointF(cx - r * 0.68, cy - r * 0.62),
            QPointF(cx + r * 0.42, cy),
            QPointF(cx - r * 0.68, cy + r * 0.62),
        ]))
    elif kind == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([
            QPointF(cx - r * 0.72, cy - r * 0.56),
            QPointF(cx + r * 0.05, cy),
            QPointF(cx - r * 0.72, cy + r * 0.56),
        ]))
        p.setPen(pen)
        p.drawLine(QPointF(cx + r * 0.32, cy - r * 0.52), QPointF(cx + r * 0.32, cy + r * 0.52))
        p.drawLine(QPointF(cx + r * 0.72, cy - r * 0.52), QPointF(cx + r * 0.72, cy + r * 0.52))
    elif kind == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(cx - r * 0.56, cy - r * 0.56, r * 1.12, r * 1.12), 2.5, 2.5)
    elif kind == "mic":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(cx - r * 0.36, cy - r * 0.82, r * 0.72, r * 1.05), r * 0.36, r * 0.36)
        arc = QPainterPath()
        arc.moveTo(cx - r * 0.68, cy - r * 0.02)
        arc.quadTo(cx - r * 0.68, cy + r * 0.58, cx, cy + r * 0.58)
        arc.quadTo(cx + r * 0.68, cy + r * 0.58, cx + r * 0.68, cy - r * 0.02)
        p.drawPath(arc)
        p.drawLine(QPointF(cx, cy + r * 0.58), QPointF(cx, cy + r * 0.90))
        p.drawLine(QPointF(cx - r * 0.38, cy + r * 0.90), QPointF(cx + r * 0.38, cy + r * 0.90))
    elif kind == "eye":
        p.setBrush(Qt.BrushStyle.NoBrush)
        eye_p = QPainterPath()
        eye_p.moveTo(cx - r * 0.92, cy)
        eye_p.quadTo(cx, cy - r * 0.76, cx + r * 0.92, cy)
        eye_p.quadTo(cx, cy + r * 0.76, cx - r * 0.92, cy)
        p.drawPath(eye_p)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), r * 0.30, r * 0.30)
    elif kind == "camera":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(cx - r * 0.88, cy - r * 0.45, r * 1.76, r * 1.15), 2.5, 2.5)
        top = QPainterPath()
        top.moveTo(cx - r * 0.42, cy - r * 0.45)
        top.lineTo(cx - r * 0.25, cy - r * 0.74)
        top.lineTo(cx + r * 0.25, cy - r * 0.74)
        top.lineTo(cx + r * 0.42, cy - r * 0.45)
        p.drawPath(top)
        p.drawEllipse(QPointF(cx, cy + r * 0.12), r * 0.34, r * 0.34)
    elif kind == "timer":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(cx - r * 0.30, cy - r * 0.88), QPointF(cx + r * 0.30, cy - r * 0.88))
        p.drawEllipse(QPointF(cx, cy + r * 0.08), r * 0.70, r * 0.70)
        p.drawLine(QPointF(cx, cy + r * 0.08), QPointF(cx, cy - r * 0.30))
        p.drawLine(QPointF(cx, cy + r * 0.08), QPointF(cx + r * 0.32, cy + r * 0.24))

    p.restore()


class ThemedOverlayButton(QPushButton):
    """Кастомная кнопка оверлея и SoundCloud со своими значками под каждый скин
    (vn_pixel / neko_pixel / cyber_mono / classic) — без системных шрифтовых символов."""

    def __init__(self, text: str = "", parent=None, theme: str = "vn_pixel", icon_kind: str = ""):
        super().__init__(text, parent)
        self._theme = theme if theme in _SC_PALETTES else "vn_pixel"
        self._icon_kind = icon_kind
        self._hovered = False
        self._alert_active = False
        self._ui_scale = 1.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")

    def set_icon_kind(self, kind: str) -> None:
        if self._icon_kind != kind:
            self._icon_kind = kind
            self.update()

    def set_theme(self, theme: str, scale: float = 1.0) -> None:
        self._theme = theme if theme in _SC_PALETTES else "vn_pixel"
        self._ui_scale = max(0.75, min(1.5, float(scale)))
        self.update()

    def set_alert(self, active: bool) -> None:
        if self._alert_active != bool(active):
            self._alert_active = bool(active)
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def _draw_custom_icon(self, p: QPainter, cx: float, cy: float, fg: QColor, accent: QColor) -> None:
        kind = self._icon_kind
        if not kind:
            return
        if self._theme == "classic":
            r = max(5.0, min(self.width(), self.height()) * 0.28)
            _draw_classic_vector_icon(p, kind, cx, cy, r, fg, accent)
            return

        skin_map = _PIXEL_ICONS.get(kind, {})
        grid = skin_map.get(self._theme) or skin_map.get("vn_pixel")
        if not grid:
            return
        rows = len(grid)
        cols = max(len(r) for r in grid)
        avail = min(self.width(), self.height()) - 10.0
        px = max(1.5, min(2.4 * self._ui_scale, avail / max(rows, cols, 1)))
        # Для чёткости пикселей округляем до 0.5 или 1.0
        px = max(1.5, round(px * 2.0) / 2.0)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        _draw_pixel_grid(p, cx, cy, px, grid, fg, accent)
        p.restore()

    def paintEvent(self, _event) -> None:
        pal = _SC_PALETTES.get(self._theme, _SC_PALETTES["vn_pixel"])
        is_pixel = pal["is_pixel"] == "1"

        if self._alert_active:
            bg = QColor("#FF3B30")
            bord = QColor("#FFD0CC")
            inner = QColor("#A82018")
            fg = QColor("#FFFFFF")
            accent = QColor("#FFD0CC")
        elif self._hovered:
            bg = QColor(pal["bg_hov"])
            bord = QColor("#FFFFFF")
            inner = QColor(pal["bord"])
            fg = QColor(pal["fg_hov"])
            accent = QColor("#FFFFFF")
        else:
            bg = QColor(pal["bg"])
            bord = QColor(pal["bord"])
            inner = QColor(pal["inner"])
            fg = QColor(pal["fg"])
            accent = QColor(pal["fg_accent"])

        p = QPainter(self)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        if is_pixel:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            s = 3.0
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
            p.setPen(QPen(inner, 1.0))
            p.drawRect(QRectF(x + s, y + s, max(2.0, w - 2.0 * s), max(2.0, h - 2.0 * s)))

            p.setPen(QPen(bord, 1.5))
            p.drawPolygon(poly)
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            path = QPainterPath()
            path.addRoundedRect(rect, 9.0, 9.0)
            p.setPen(QPen(bord, 1.5))
            p.setBrush(bg)
            p.drawPath(path)

        txt = self.text()
        if self._icon_kind and not txt:
            self._draw_custom_icon(p, self.width() / 2.0, self.height() / 2.0, fg, accent)
        elif self._icon_kind and txt:
            # Иконка слева + счётчик справа (например queue_badge с цифрой)
            self._draw_custom_icon(p, self.width() * 0.34, self.height() / 2.0, fg, accent)
            p.setPen(fg)
            f = QFont(pal["font"], max(8, int(round(9.5 * self._ui_scale))), QFont.Weight.Bold)
            p.setFont(f)
            p.drawText(QRectF(self.width() * 0.52, 0, self.width() * 0.44, self.height()), Qt.AlignmentFlag.AlignCenter, txt)
        elif txt:
            p.setPen(fg)
            f = QFont(pal["font"], max(9, int(round(10.5 * self._ui_scale))), QFont.Weight.Bold)
            p.setFont(f)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, txt)

        p.end()


class SoundCloudWidget(QWidget):
    """Компактная секция SoundCloud под строкой ввода: только кнопки управления треком и громкость
    (без предустановленных жанров — просто проси Ауру включить нужный трек или плейлист!)."""

    def __init__(self, overlay, parent=None):
        super().__init__(parent)
        self._ov = overlay
        self._ui_scale = 1.0
        self._theme = "vn_pixel"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._build_ui()
        self.apply_theme(self._ov._chat_style)
        event_bus.on_music_volume_changed.connect(self._on_external_volume)

    def _build_ui(self) -> None:
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 3, 0, 0)
        self._lay.setSpacing(5)

        self._div = QFrame()
        self._div.setFixedHeight(1)
        self._lay.addWidget(self._div)

        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(5)
        self._ctrl_btns: list[ThemedOverlayButton] = []
        for kind, tip, cmd in (
            ("prev", "Предыдущий трек", "music_prev"),
            ("pause", "Пауза / продолжить", "music_pause"),
            ("next", "Следующий трек", "music_next"),
            ("stop", "Остановить музыку", "music_stop"),
        ):
            b = ThemedOverlayButton("", self, theme=self._theme, icon_kind=kind)
            b.setFixedSize(28, 28)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c, cn=cmd: self._ov._run_quick_sys_cmd(cn))
            self._ctrl_btns.append(b)
            ctrl.addWidget(b)

        self._vol_slider = PinkParticleSlider(value=int(self._ov._music_volume), parent=self)
        self._vol_slider.setFixedHeight(24)
        self._vol_slider.valueChanged.connect(self._on_slider_live)
        self._vol_slider.sliderReleased.connect(self._on_slider_released)
        ctrl.addWidget(self._vol_slider, stretch=1)
        self._lay.addLayout(ctrl)

        self.setFixedHeight(36)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.75, min(1.5, float(scale)))
        self._ui_scale = s
        bh = max(22, int(round(28 * s)))
        bw = max(22, int(round(28 * s)))
        for b in self._ctrl_btns:
            b.setFixedSize(bw, bh)
        self._vol_slider.setFixedHeight(max(18, int(round(24 * s))))
        self.setFixedHeight(int(round(bh + 9)))
        self.apply_theme(self._theme)

    def _on_slider_live(self, val: int) -> None:
        event_bus.on_music_volume_changed.emit(int(val))

    def _on_slider_released(self, val: int) -> None:
        self._ov._select_music_volume(int(val))

    def _on_external_volume(self, val: int) -> None:
        self._vol_slider.setValue(int(val))

    def apply_theme(self, style: str) -> None:
        self._theme = style if style in _SC_PALETTES else "vn_pixel"
        pal = _SC_PALETTES[self._theme]
        self._div.setStyleSheet(f"background-color: {pal['div']}; border: none;")
        for b in self._ctrl_btns:
            b.set_theme(self._theme, self._ui_scale)
