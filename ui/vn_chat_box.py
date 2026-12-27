"""Кастомный пиксельный VN-чат (как в визуальной новелле) с плашкой имени и растягиванием мышкой."""

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.module_manager import get_assistant_name
from core.settings import load_settings, update_settings

_FONT_STACK = "'JetBrains Mono', 'Cascadia Mono', 'Consolas', 'Segoe UI', 'Ubuntu', monospace"
_MIN_W, _MAX_W = 340, 860
_MIN_H, _MAX_H = 128, 420
_EDGE_MARGIN = 10


class PixelDialogueBox(QWidget):
    """
    Растягиваемое диалоговое окно в пиксельном аниме-стиле:
    - тёмный полупрозрачный фон с розовой пиксельно-ступенчатой рамкой;
    - розовая пиксельная плашка с именем «Аура ♡» сверху слева;
    - прокручиваемый текст внутри + розовый треугольник ▼ справа внизу;
    - растягивается за левый, правый, нижний края и нижние углы (размер сохраняется).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anchor: QWidget | None = None
        self._resize_mode: str = ""
        self._press_global: QPoint | None = None
        self._press_geom: QRect | None = None
        self._drag_offset: QPoint | None = None

        settings = load_settings()
        w = max(_MIN_W, min(_MAX_W, int(settings.get("vn_chat_width", 520))))
        h = max(_MIN_H, min(_MAX_H, int(settings.get("vn_chat_height", 156))))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(_MIN_W, _MIN_H)
        self.setMaximumSize(_MAX_W, _MAX_H)
        self.resize(w, h)

        self._name_text = f"{get_assistant_name()} ♡"
        self._build_ui()

    def _build_ui(self) -> None:
        # Отступы оставляют место сверху под пиксельную плашку имени и по краям под рамку + ресайз
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 40, 26, 20)
        lay.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setStyleSheet(
            """
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea > QWidget > QWidget {
                background: transparent;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 5px;
                margin: 2px 0px;
            }
            QScrollBar::handle:vertical {
                background: rgba(249, 181, 208, 130);
                border-radius: 2px;
                min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            """
        )

        self.text_label = QLabel("Эй, я Аура! ♡")
        self.text_label.setWordWrap(True)
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text_label.setStyleSheet(
            f"""
            QLabel {{
                background: transparent;
                color: #FFF5FA;
                font-size: 14px;
                line-height: 1.38;
                padding: 2px 4px;
                font-family: {_FONT_STACK};
            }}
            """
        )
        self.scroll.setWidget(self.text_label)
        lay.addWidget(self.scroll)

    def refresh_name(self) -> None:
        self._name_text = f"{get_assistant_name()} ♡"
        self.update()

    def set_text(self, text: str) -> None:
        self.refresh_name()
        self.text_label.setText(text)
        self.scroll.verticalScrollBar().setValue(0)
        self.update()

    def reposition(self, anchor: QWidget) -> None:
        self._anchor = anchor
        ag = anchor.frameGeometry()
        screen = (
            QApplication.screenAt(ag.center())
            or anchor.screen()
            or QApplication.primaryScreen()
        )
        avail = screen.availableGeometry() if screen else None

        x = ag.center().x() - self.width() // 2
        y = ag.bottom() - 4
        if avail:
            x = max(avail.left() + 6, min(avail.right() - self.width() - 6, x))
            if y + self.height() > avail.bottom() - 6:
                y = avail.bottom() - self.height() - 6
            y = max(avail.top() + 6, y)

        self.move(QPoint(int(x), int(y)))

    # --- Отрисовка пиксельной рамки, плашки имени и треугольника ▼ ---

    def _draw_pixel_box(
        self,
        p: QPainter,
        x: int,
        y: int,
        w: int,
        h: int,
        fill: QColor,
        border: QColor,
        step: int = 4,
    ) -> None:
        """Рисует прямоугольник со ступенчатыми пиксельными углами (2 ступеньки)."""
        s = step
        s2 = step * 2

        # 1. Внутренняя заливка (вырезаем угловые пиксели)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawRect(x + s2, y + s, w - s2 * 2, h - s * 2)
        p.drawRect(x + s, y + s2, w - s * 2, h - s2 * 2)

        # 2. Ступенчатая пиксельная обводка
        p.setBrush(border)
        # Верхняя и нижняя линии
        p.drawRect(x + s2, y, w - s2 * 2, s)
        p.drawRect(x + s2, y + h - s, w - s2 * 2, s)
        # Левая и правая линии
        p.drawRect(x, y + s2, s, h - s2 * 2)
        p.drawRect(x + w - s, y + s2, s, h - s2 * 2)
        # 4 угловых пикселя-ступеньки
        p.drawRect(x + s, y + s, s, s)
        p.drawRect(x + w - s2, y + s, s, s)
        p.drawRect(x + s, y + h - s2, s, s)
        p.drawRect(x + w - s2, y + h - s2, s, s)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        w, h = self.width(), self.height()
        step = 4
        box_top = 22
        box_h = max(60, h - box_top - 4)

        fill_color = QColor(30, 22, 34, 232)
        pink_border = QColor("#F9B5D0")
        pink_inner = QColor(249, 181, 208, 65)
        tab_fill = QColor("#F9B5D0")
        tab_edge = QColor("#FFD8E8")
        tab_text = QColor("#2B1826")

        # 1. Основное пиксельное окно диалога
        self._draw_pixel_box(p, 4, box_top, w - 8, box_h, fill_color, pink_border, step=step)

        # Тонкая внутренняя кайма для глубины
        p.setPen(pink_inner)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(10, box_top + 6, w - 21, box_h - 13)

        # 2. Розовая пиксельная плашка имени сверху слева («Аура ♡»)
        name_font = QFont("Sans Serif", 11, QFont.Weight.Bold)
        p.setFont(name_font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(self._name_text)
        tab_w = max(92, tw + 28)
        tab_h = 30
        tab_x = 24
        tab_y = 6

        self._draw_pixel_box(p, tab_x, tab_y, tab_w, tab_h, tab_fill, tab_edge, step=3)
        p.setPen(tab_text)
        p.drawText(QRectF(tab_x, tab_y, tab_w, tab_h), Qt.AlignmentFlag.AlignCenter, self._name_text)

        # 3. Пиксельный треугольник ▼ справа внизу (и одновременно визуальный уголок растягивания)
        tri_x = w - 28
        tri_y = box_top + box_h - 20
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pink_border)
        poly = QPolygonF(
            [
                QPointF(tri_x, tri_y),
                QPointF(tri_x + 12, tri_y),
                QPointF(tri_x + 6, tri_y + 8),
            ]
        )
        p.drawPolygon(poly)
        p.end()

    # --- Растягивание за края/углы и перетаскивание ---

    def _hit_resize_edge(self, pos: QPoint) -> str:
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
        left = x <= _EDGE_MARGIN
        right = x >= w - _EDGE_MARGIN
        bottom = y >= h - _EDGE_MARGIN

        if bottom and right:
            return "br"
        if bottom and left:
            return "bl"
        if right:
            return "r"
        if left:
            return "l"
        if bottom:
            return "b"
        return ""

    def _update_cursor(self, mode: str) -> None:
        if mode in ("r", "l"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif mode == "b":
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif mode == "br":
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif mode == "bl":
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            mode = self._hit_resize_edge(pos)
            if mode:
                self._resize_mode = mode
                self._press_global = event.globalPosition().toPoint()
                self._press_geom = self.geometry()
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._resize_mode and self._press_global and self._press_geom:
            delta = event.globalPosition().toPoint() - self._press_global
            g = QRect(self._press_geom)

            if "r" in self._resize_mode:
                new_w = max(_MIN_W, min(_MAX_W, g.width() + delta.x()))
                g.setWidth(new_w)
            if "l" in self._resize_mode:
                new_w = max(_MIN_W, min(_MAX_W, g.width() - delta.x()))
                g.setLeft(g.right() - new_w + 1)
            if "b" in self._resize_mode:
                new_h = max(_MIN_H, min(_MAX_H, g.height() + delta.y()))
                g.setHeight(new_h)

            self.setGeometry(g)
            event.accept()
            return

        if self._drag_offset and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return

        self._update_cursor(self._hit_resize_edge(event.position().toPoint()))

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_mode:
            self._resize_mode = ""
            self._press_global = None
            self._press_geom = None
            update_settings(vn_chat_width=int(self.width()), vn_chat_height=int(self.height()))
            event.accept()
            return
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
