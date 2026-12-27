"""Боковое окно (слева/справа) для больших и подробных ответов."""

from PyQt6.QtCore import Qt, QPoint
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

_FONT_STACK = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"


class LongTextPanel(QWidget):
    """Отдельная стеклянная панель слева или справа от оверлея для длинных ответов и объяснений."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._side: str = str(load_settings().get("long_text_side", LONG_TEXT_SIDE) or LONG_TEXT_SIDE)
        if self._side not in ("left", "right"):
            self._side = "left"
        self._anchor_widget: QWidget | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(420)
        self.setMinimumHeight(220)
        self.setMaximumHeight(540)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        card = QFrame()
        card.setStyleSheet(
            """
            QFrame {
                background-color: rgba(24, 24, 28, 238);
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 16px;
            }
            """
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(8)

        # Шапка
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
                background-color: rgba(255, 255, 255, 16);
                color: #D4D4D8;
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 8px;
                padding: 2px 8px;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 36);
                color: #FFFFFF;
            }
        """

        self.copy_btn = QPushButton("Копировать")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setStyleSheet(btn_style)
        self.copy_btn.clicked.connect(self._copy_text)
        header.addWidget(self.copy_btn)

        self.flip_btn = QPushButton("⇄")
        self.flip_btn.setFixedWidth(28)
        self.flip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flip_btn.setToolTip("Перенести панель на другую сторону")
        self.flip_btn.setStyleSheet(btn_style)
        self.flip_btn.clicked.connect(self.toggle_side)
        header.addWidget(self.flip_btn)

        self.close_btn = QPushButton("✕")
        self.close_btn.setFixedWidth(28)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(btn_style)
        self.close_btn.clicked.connect(self.hide)
        header.addWidget(self.close_btn)

        lay.addLayout(header)

        # Текст ответа (выделяемый и прокручиваемый)
        self.text_view = QTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setStyleSheet(
            f"""
            QTextEdit {{
                background-color: rgba(16, 16, 20, 175);
                color: #F4F4F5;
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 10px;
                padding: 10px 12px;
                font-size: 13px;
                font-family: {_FONT_STACK};
                selection-background-color: rgba(130, 160, 255, 110);
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 4px 2px;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(255, 255, 255, 65);
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        lay.addWidget(self.text_view, stretch=1)
        outer.addWidget(card)

    def set_side(self, side: str) -> None:
        clean = side.strip().lower()
        if clean in ("left", "right"):
            self._side = clean
            update_settings(long_text_side=self._side)
            if self.isVisible() and self._anchor_widget:
                self.reposition(self._anchor_widget)

    def toggle_side(self) -> None:
        self.set_side("right" if self._side == "left" else "left")

    def _copy_text(self) -> None:
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.text_view.toPlainText())
            self.copy_btn.setText("Скопировано")

    def show_text(self, text: str, anchor: QWidget) -> None:
        self._anchor_widget = anchor
        self.title_lbl.setText(f"{get_assistant_name()} — Подробный ответ")
        self.copy_btn.setText("Копировать")
        self.text_view.setPlainText(text)

        # Подбираем удобную высоту под объём текста
        doc_h = int(self.text_view.document().size().height()) + 96
        target_h = max(240, min(520, doc_h))
        self.resize(self.width(), target_h)
        self.reposition(anchor)
        self.show()
        self.raise_()

    def reposition(self, anchor: QWidget) -> None:
        self._anchor_widget = anchor
        ag = anchor.frameGeometry()
        screen = (
            QApplication.screenAt(ag.center())
            or anchor.screen()
            or QApplication.primaryScreen()
        )
        avail = screen.availableGeometry() if screen else None
        gap = 8

        if self._side == "left":
            x = ag.left() - self.width() - gap
            if avail and x < avail.left():
                x = ag.right() + gap
        else:
            x = ag.right() + gap
            if avail and (x + self.width()) > avail.right():
                x = ag.left() - self.width() - gap

        y = ag.top() + 80
        if avail:
            x = max(avail.left(), min(avail.right() - self.width(), x))
            y = max(avail.top(), min(avail.bottom() - self.height(), y))

        self.move(QPoint(int(x), int(y)))
