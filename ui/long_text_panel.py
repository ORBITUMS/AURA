"""Боковое окно (слева/справа) для больших ответов: плавный переезд у стенок, инерция и уход вниз при закрытии."""

from PyQt6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import LONG_TEXT_SIDE
from core.module_manager import get_assistant_name
from core.settings import load_settings, update_settings

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"
_WALL_HYSTERESIS = 28  # защита от резкого дёрганья на самой границе экрана


class LongTextPanel(QWidget):
    """
    Стеклянная панель для длинных ответов:
    - плавно выезжает из-за спины персонажа;
    - при касании краёв экрана и при тряске плавно переезжает за спиной (с демпфированной инерцией);
    - при закрытии плавно опускается вниз и растворяется;
    - широкий удобный ползунок прокрутки.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._side: str = str(load_settings().get("long_text_side", LONG_TEXT_SIDE) or LONG_TEXT_SIDE)
        if self._side not in ("left", "right"):
            self._side = "left"
        self._effective_side: str = self._side
        self._anchor_widget: QWidget | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(440)
        self.setMinimumHeight(220)
        self.setMaximumHeight(560)

        # Плавная анимация появления / ручного переключения стороны
        self._slide_anim = QPropertyAnimation(self, b"pos", self)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._slide_anim.finished.connect(self._keep_behind_anchor)

        # Плавное закрытие: опускается вниз + растворяется
        self._close_group = QParallelAnimationGroup(self)
        self._close_pos_anim = QPropertyAnimation(self, b"pos", self)
        self._close_pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._close_op_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._close_op_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._close_group.addAnimation(self._close_pos_anim)
        self._close_group.addAnimation(self._close_op_anim)
        self._close_group.finished.connect(self._on_close_anim_finished)
        self._closing = False

        # Плавное физическое следование (60 fps с ускорением/замедлением) при перетаскивании и у стенок
        self._chase_target = QPoint(0, 0)
        self._pos_x = 0.0
        self._pos_y = 0.0
        self._vel_x = 0.0
        self._vel_y = 0.0
        self._chase_timer = QTimer(self)
        self._chase_timer.setInterval(16)
        self._chase_timer.timeout.connect(self._on_chase_tick)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        card = QFrame()
        card.setStyleSheet(
            """
            QFrame {
                background-color: rgba(24, 24, 28, 244);
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 16px;
            }
            """
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self.title_lbl = QLabel(f"{get_assistant_name()} — Подробный ответ")
        self.title_lbl.setStyleSheet(
            f"""
            QLabel {{
                color: #F5F5F7;
                font-size: 12px;
                font-weight: 600;
                border: none;
                background: transparent;
                font-family: {_FONT_STACK};
            }}
            """
        )
        header.addWidget(self.title_lbl, stretch=1)

        btn_style = """
            QPushButton {
                background-color: rgba(255, 255, 255, 18);
                color: #D4D4D8;
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 8px;
                padding: 3px 9px;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 38);
                color: #FFFFFF;
            }
        """

        self.copy_btn = QPushButton("Копировать")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setStyleSheet(btn_style)
        self.copy_btn.clicked.connect(self._copy_text)
        header.addWidget(self.copy_btn)

        self.flip_btn = QPushButton("⇄")
        self.flip_btn.setFixedWidth(30)
        self.flip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flip_btn.setToolTip("Плавно перенести панель за спиной на другую сторону")
        self.flip_btn.setStyleSheet(btn_style)
        self.flip_btn.clicked.connect(self.toggle_side)
        header.addWidget(self.flip_btn)

        self.close_btn = QPushButton("✕")
        self.close_btn.setFixedWidth(30)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(btn_style)
        self.close_btn.clicked.connect(self.hide_animated)
        header.addWidget(self.close_btn)

        lay.addLayout(header)

        self.text_view = QTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setStyleSheet(
            f"""
            QTextEdit {{
                background-color: rgba(16, 16, 20, 182);
                color: #F4F4F5;
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 10px;
                padding: 10px 12px;
                font-size: 13px;
                font-family: {_FONT_STACK};
                selection-background-color: rgba(10, 132, 255, 120);
            }}
            QScrollBar:vertical {{
                background: rgba(255, 255, 255, 10);
                width: 12px;
                margin: 4px 2px 4px 4px;
                border-radius: 6px;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(255, 255, 255, 90);
                border-radius: 5px;
                min-height: 36px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: rgba(255, 255, 255, 140);
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            """
        )
        lay.addWidget(self.text_view, stretch=1)
        outer.addWidget(card)

    def _keep_behind_anchor(self) -> None:
        if self._anchor_widget and self._anchor_widget.isVisible():
            self._anchor_widget.raise_()

    def _resolve_effective_side(self, anchor: QWidget) -> str:
        """Определяет сторону с гистерезисом, чтобы окно не металось на границе экрана."""
        ag = anchor.frameGeometry()
        screen = (
            QApplication.screenAt(ag.center())
            or anchor.screen()
            or QApplication.primaryScreen()
        )
        if not screen:
            return self._side

        avail = screen.availableGeometry()
        gap = 8
        fits_left = (ag.left() - self.width() - gap) >= avail.left()
        fits_right = (ag.right() + self.width() + gap) <= avail.right()

        # Если предпочтительная сторона помещается с запасом — выбираем её
        if self._side == "left":
            if (ag.left() - self.width() - gap) >= avail.left() + _WALL_HYSTERESIS:
                return "left"
            if not fits_left and fits_right:
                return "right"
            if fits_left and self._effective_side == "left":
                return "left"
            return "right" if fits_right else "left"
        else:
            if (ag.right() + self.width() + gap) <= avail.right() - _WALL_HYSTERESIS:
                return "right"
            if not fits_right and fits_left:
                return "left"
            if fits_right and self._effective_side == "right":
                return "right"
            return "left" if fits_left else "right"

    def _compute_target_point(self, anchor: QWidget, side: str) -> QPoint:
        ag = anchor.frameGeometry()
        screen = (
            QApplication.screenAt(ag.center())
            or anchor.screen()
            or QApplication.primaryScreen()
        )
        avail = screen.availableGeometry() if screen else None
        gap = 8

        x = (ag.left() - self.width() - gap) if side == "left" else (ag.right() + gap)
        y = ag.top() + 85
        if avail:
            x = max(avail.left(), min(avail.right() - self.width(), x))
            y = max(avail.top(), min(avail.bottom() - self.height(), y))
        return QPoint(int(x), int(y))

    def _compute_behind_point(self, anchor: QWidget, target_y: int) -> QPoint:
        ag = anchor.frameGeometry()
        center_x = ag.center().x() - self.width() // 2
        return QPoint(int(center_x), int(target_y))

    def _sync_spring_state(self) -> None:
        self._pos_x = float(self.x())
        self._pos_y = float(self.y())
        self._vel_x = 0.0
        self._vel_y = 0.0

    def _on_chase_tick(self) -> None:
        """Пружинно-демпфированное следование: плавно ускоряется и замедляется, естественно качается при тряске."""
        if not self.isVisible() or self._closing:
            self._chase_timer.stop()
            return

        tx = float(self._chase_target.x())
        ty = float(self._chase_target.y())
        dx = tx - self._pos_x
        dy = ty - self._pos_y

        # Критически демпфированная пружина (stiffness=0.14, damping=0.68) -> плавно и без телепортов
        self._vel_x = self._vel_x * 0.68 + dx * 0.14
        self._vel_y = self._vel_y * 0.68 + dy * 0.18
        self._pos_x += self._vel_x
        self._pos_y += self._vel_y

        self.move(int(round(self._pos_x)), int(round(self._pos_y)))
        self._keep_behind_anchor()

        if abs(dx) < 0.8 and abs(dy) < 0.8 and abs(self._vel_x) < 0.4 and abs(self._vel_y) < 0.4:
            self.move(self._chase_target)
            self._sync_spring_state()
            self._chase_timer.stop()

    def _animate_slide(self, start: QPoint, end: QPoint, duration_ms: int = 440) -> None:
        self._chase_timer.stop()
        self._close_group.stop()
        self._closing = False
        self.setWindowOpacity(1.0)
        self._slide_anim.stop()
        self._slide_anim.setDuration(duration_ms)
        self._slide_anim.setStartValue(start)
        self._slide_anim.setEndValue(end)
        self._slide_anim.start()
        self._keep_behind_anchor()

    def _on_close_anim_finished(self) -> None:
        self._closing = False
        self.hide()
        self.setWindowOpacity(1.0)

    def set_side(self, side: str, animated: bool = True) -> None:
        clean = side.strip().lower()
        if clean not in ("left", "right"):
            return
        self._side = clean
        self._effective_side = clean
        update_settings(long_text_side=self._side)
        if self.isVisible() and self._anchor_widget:
            target = self._compute_target_point(self._anchor_widget, self._effective_side)
            if animated:
                self._animate_slide(self.pos(), target, duration_ms=480)
            else:
                self._chase_timer.stop()
                self._slide_anim.stop()
                self.move(target)
                self._sync_spring_state()
                self._keep_behind_anchor()

    def toggle_side(self) -> None:
        next_side = "right" if self._effective_side == "left" else "left"
        self.set_side(next_side, animated=True)

    def _copy_text(self) -> None:
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.text_view.toPlainText())
            self.copy_btn.setText("Скопировано")

    def show_text(self, text: str, anchor: QWidget) -> None:
        self._anchor_widget = anchor
        self._close_group.stop()
        self._closing = False
        self.setWindowOpacity(1.0)

        self.title_lbl.setText(f"{get_assistant_name()} — Подробный ответ")
        self.copy_btn.setText("Копировать")
        self.text_view.setPlainText(text)

        doc_h = int(self.text_view.document().size().height()) + 100
        target_h = max(240, min(540, doc_h))
        self.resize(self.width(), target_h)

        self._effective_side = self._resolve_effective_side(anchor)
        target = self._compute_target_point(anchor, self._effective_side)
        was_visible = self.isVisible()
        if not was_visible:
            start = self._compute_behind_point(anchor, target.y())
            self.move(start)
            self.show()
            self._animate_slide(start, target, duration_ms=460)
        else:
            self._animate_slide(self.pos(), target, duration_ms=340)

    def hide_animated(self) -> None:
        """При выключении окно плавно опускается вниз и исчезает."""
        if not self.isVisible() or self._closing:
            return
        self._chase_timer.stop()
        self._slide_anim.stop()
        self._closing = True

        start = self.pos()
        end = QPoint(start.x(), start.y() + 72)

        self._close_pos_anim.setDuration(280)
        self._close_pos_anim.setStartValue(start)
        self._close_pos_anim.setEndValue(end)

        self._close_op_anim.setDuration(260)
        self._close_op_anim.setStartValue(self.windowOpacity())
        self._close_op_anim.setEndValue(0.0)

        self._close_group.start()

    def follow_anchor(self, anchor: QWidget) -> None:
        """Плавное следование за персонажем при перетаскивании (с мягким перепрыгиванием у стенок)."""
        if not self.isVisible() or self._closing:
            return
        self._anchor_widget = anchor
        if self._slide_anim.state() == QPropertyAnimation.State.Running:
            self._slide_anim.stop()
            self._sync_spring_state()
        elif not self._chase_timer.isActive():
            self._sync_spring_state()

        self._effective_side = self._resolve_effective_side(anchor)
        self._chase_target = self._compute_target_point(anchor, self._effective_side)
        if not self._chase_timer.isActive():
            self._chase_timer.start()

    def reposition(self, anchor: QWidget) -> None:
        self.follow_anchor(anchor)
