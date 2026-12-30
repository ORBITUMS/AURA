"""Окно первого запуска AURA: опросник со спрайтом на фоне, правами доступа и розовой шкалой с частицами."""

import functools
import math
import random
import subprocess
import sys
import threading

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QListView,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION, AURA_TAG_STYLES, CREDITS_COMPANIES, SPRITES_DIR
from core.module_manager import (
    PC_TOOL_LABELS,
    detect_pc_capabilities,
    get_assistant_name,
    get_pc_tools,
    get_base_module,
    mark_setup_completed,
    set_assistant_name,
    set_base_module,
    is_module_enabled,
    set_module_enabled,
    set_pc_tools,
)
from core.settings import get_access_mode, get_aura_tag, load_settings, set_aura_tag, update_settings
from modules.obsidian_sync import get_obsidian_config, save_obsidian_config
from modules.voxra_bridge import detect_voxra_dir, sync_voxra_api_settings

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_MAC_DIALOG_STYLE = f"""
QDialog {{
    background-color: #1A1A1E;
    color: #F5F5F7;
    font-family: {_FONT_STACK};
}}
QLabel {{
    color: #F5F5F7;
    background: transparent;
}}
QLabel#Title {{
    font-size: 22px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#Subtitle {{
    font-size: 13px;
    color: #C7C7CC;
}}
QLabel#StepBadge {{
    background-color: rgba(255, 126, 179, 44);
    color: #FFB3D4;
    border: 1px solid rgba(255, 142, 192, 110);
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#Section {{
    font-size: 13.5px;
    font-weight: 600;
    color: #FFFFFF;
}}
QLabel#Hint {{
    font-size: 11.5px;
    color: #AEAEB2;
}}
QLabel#BadgeOk {{
    background-color: rgba(255, 111, 168, 42);
    color: #FF9ECD;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#BadgeNo {{
    background-color: rgba(255, 255, 255, 18);
    color: #8E8E93;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 11px;
}}
QLabel#Recommend {{
    color: #FF9ECD;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#Credits {{
    font-size: 10.5px;
    color: #8E8E93;
    letter-spacing: 0.7px;
}}
QFrame#Card {{
    background-color: rgba(36, 36, 42, 224);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 14px;
}}
QFrame#ChoiceCard {{
    background-color: rgba(36, 36, 42, 226);
    border: 1px solid rgba(255, 255, 255, 30);
    border-radius: 14px;
}}
QFrame#ChoiceCard:hover {{
    background-color: rgba(48, 44, 54, 236);
    border: 1px solid rgba(255, 142, 192, 165);
}}
QFrame#Divider {{
    background-color: rgba(255, 255, 255, 18);
    max-height: 1px;
    min-height: 1px;
}}
QRadioButton {{
    color: #FFFFFF;
    font-size: 13px;
    font-weight: 600;
    spacing: 10px;
}}
QRadioButton::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 2px solid #FF8EC0;
    background-color: rgba(34, 24, 34, 220);
}}
QRadioButton::indicator:hover {{
    border: 2px solid #FFB3D4;
    background-color: rgba(255, 111, 168, 45);
}}
QRadioButton::indicator:checked {{
    border: 2px solid #FFB3D4;
    background-color: qradialgradient(
        cx: 0.5, cy: 0.5, radius: 0.5,
        fx: 0.5, fy: 0.5,
        stop: 0.0 #FFFFFF,
        stop: 0.36 #FFE4F0,
        stop: 0.44 #FF6FA8,
        stop: 1.0 #FF5C9E
    );
}}
QLineEdit {{
    background-color: rgba(22, 22, 26, 235);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 38);
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
}}
QLineEdit:focus {{
    border: 1.5px solid #FF8EC0;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 4px 0px;
}}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 55);
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QPushButton#MacPrimary {{
    background-color: #FF6FA8;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#MacPrimary:hover {{
    background-color: #FF85B6;
}}
QPushButton#MacPrimary:pressed {{
    background-color: #E85A94;
}}
QPushButton#MacSecondary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #D64587, stop:1 #FF6FA8);
    color: #FFFFFF;
    border: 1.5px solid rgba(255, 214, 234, 175);
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#MacSecondary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #EB5499, stop:1 #FF8CC0);
    border: 1.5px solid #FFFFFF;
    color: #FFFFFF;
}}
QPushButton#MacSecondary:pressed {{
    background-color: #B83572;
}}
"""



class PinkHoverNavButton(QPushButton):
    """Кнопка раздела/темы с крупной, яркой розовой подсветкой, лёгким увеличением и плавным затуханием."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover_alpha = 0.0
        self._anim = QPropertyAnimation(self, b"hover_alpha", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setMinimumHeight(36)
        self.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: #D8D4DE;
                border: none;
                border-radius: 10px;
                padding: 8px 13px;
                text-align: left;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton:hover {
                color: #FFFFFF;
                font-weight: 600;
            }
            QPushButton:checked {
                color: #FFFFFF;
                font-weight: 700;
            }
            """
        )

    def _get_hover_alpha(self) -> float:
        return self._hover_alpha

    def _set_hover_alpha(self, val: float) -> None:
        self._hover_alpha = max(0.0, min(1.0, float(val)))
        self.update()

    hover_alpha = pyqtProperty(float, fget=_get_hover_alpha, fset=_set_hover_alpha)

    def enterEvent(self, event) -> None:
        self._anim.stop()
        self._anim.setDuration(140)
        self._anim.setStartValue(self._hover_alpha)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._anim.stop()
        self._anim.setDuration(280)
        self._anim.setStartValue(self._hover_alpha)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._hover_alpha

        # При наведении плашка заметно расширяется и всплывает
        inset_x = 3.0 * (1.0 - t) if not self.isChecked() else 0.5
        inset_y = 2.5 * (1.0 - t) if not self.isChecked() else 1.0
        rect = QRectF(inset_x, inset_y, self.width() - inset_x * 2.0, self.height() - inset_y * 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 10.0, 10.0)

        if self.isChecked():
            grad = QLinearGradient(0.0, 0.0, float(self.width()), 0.0)
            grad.setColorAt(0.0, QColor("#FF4F94"))
            grad.setColorAt(1.0, QColor("#FF8CC0"))
            p.setPen(QPen(QColor(255, 224, 240, 185), 1.3))
            p.setBrush(grad)
            p.drawPath(path)
        elif t > 0.01:
            # Яркий розовый градиент + выразительное свечение и рамка
            glow_rect = rect.adjusted(-1.0, -1.0, 1.0, 1.0)
            glow_path = QPainterPath()
            glow_path.addRoundedRect(glow_rect, 11.0, 11.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 111, 168, int(55 * t)))
            p.drawPath(glow_path)

            grad = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
            grad.setColorAt(0.0, QColor(255, 92, 158, int(135 * t)))
            grad.setColorAt(1.0, QColor(255, 158, 205, int(105 * t)))
            p.setPen(QPen(QColor(255, 204, 230, int(205 * t)), 1.5))
            p.setBrush(grad)
            p.drawPath(path)

        p.end()
        super().paintEvent(event)


class MacToggleSwitch(QCheckBox):
    """Плавный переключатель в стиле macOS (зелёный вкл / тёмно-серый выкл)."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 24)
        self._knob_pos = 1.0 if checked else 0.0
        self.setChecked(checked)

        self._anim = QPropertyAnimation(self, b"knob_pos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_knob_pos(self) -> float:
        return self._knob_pos

    def _set_knob_pos(self, value: float) -> None:
        self._knob_pos = float(value)
        self.update()

    knob_pos = pyqtProperty(float, fget=_get_knob_pos, fset=_set_knob_pos)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:
        return QSize(44, 24)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        r = h / 2.0

        t = self._knob_pos
        if not self.isEnabled():
            track_color = QColor(58, 58, 60, 140)
        else:
            cr = int(58 + (255 - 58) * t)
            cg = int(58 + (111 - 58) * t)
            cb = int(60 + (168 - 60) * t)
            track_color = QColor(cr, cg, cb)

        path = QPainterPath()
        path.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track_color)
        p.drawPath(path)

        margin = 2.5
        knob_d = h - margin * 2.0
        knob_x = margin + t * (w - knob_d - margin * 2.0)
        p.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor("#AEAEB2"))
        p.drawEllipse(QRectF(knob_x, margin, knob_d, knob_d))
        p.end()


class PinkParticleProgressBar(QWidget):
    """Розовая шкала прогресса снизу с плавным заполнением и мягкими розовыми частицами."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._progress = 0.08
        self._particles: list[dict[str, float]] = []

        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._tick_timer = QTimer(self)
        self._tick_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._tick_timer.setInterval(36)
        self._tick_timer.timeout.connect(self._step_particles)
        self._tick_timer.start()

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    progress = pyqtProperty(float, fget=_get_progress, fset=_set_progress)

    def set_target_progress(self, value: float, burst: bool = True) -> None:
        clamped = max(0.05, min(1.0, float(value)))
        self._anim.stop()
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(clamped)
        self._anim.start()
        if burst:
            self._spawn_particles(count=8)

    def _spawn_particles(self, count: int = 1) -> None:
        pad_x = 16.0
        w = max(40.0, float(self.width()) - pad_x * 2.0)
        bar_y = self.height() - 16.0
        tip_x = pad_x + max(8.0, w * self._progress)
        for _ in range(count):
            spread_x = random.uniform(max(4.0, tip_x - 36.0), min(w - 4.0, tip_x + 6.0))
            self._particles.append(
                {
                    "x": spread_x,
                    "y": bar_y + random.uniform(-2.0, 2.0),
                    "vx": random.uniform(-0.35, 0.55),
                    "vy": random.uniform(-1.25, -0.45),
                    "r": random.uniform(1.6, 3.6),
                    "life": 1.0,
                    "decay": random.uniform(0.022, 0.042),
                    "spark": 1.0 if random.random() < 0.35 else 0.0,
                }
            )
        if len(self._particles) > 36:
            self._particles = self._particles[-36:]

    def _step_particles(self) -> None:
        if not self.isVisible():
            return
        if random.random() < 0.42:
            self._spawn_particles(count=1)
        alive: list[dict[str, float]] = []
        for pt in self._particles:
            pt["x"] += pt["vx"]
            pt["y"] += pt["vy"]
            pt["life"] -= pt["decay"]
            if pt["life"] > 0.02 and pt["y"] > -4.0:
                alive.append(pt)
        self._particles = alive
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        pad_x = 16.0
        pad_b = 12.0
        w = max(20.0, float(self.width()) - pad_x * 2.0)
        h = float(self.height())
        bar_h = 8.0
        bar_y = h - bar_h - pad_b
        radius = bar_h / 2.0

        # Фон дорожки
        track = QPainterPath()
        track.addRoundedRect(QRectF(pad_x, bar_y, w, bar_h), radius, radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawPath(track)

        # Заполненная розовая полоса
        fill_w = max(bar_h, w * self._progress)
        grad = QLinearGradient(pad_x, bar_y, pad_x + fill_w, bar_y)
        grad.setColorAt(0.0, QColor("#FF5C9E"))
        grad.setColorAt(0.65, QColor("#FF8EC0"))
        grad.setColorAt(1.0, QColor("#FFD1E6"))

        fill_path = QPainterPath()
        fill_path.addRoundedRect(QRectF(pad_x, bar_y, fill_w, bar_h), radius, radius)
        p.setBrush(grad)
        p.drawPath(fill_path)

        # Мягкое свечение на кончике шкалы (с запасом по краям — не обрезается даже на 100%)
        tip_center = QPointF(pad_x + fill_w - 2.0, bar_y + bar_h / 2.0)
        glow = QRadialGradient(tip_center, 14.0)
        glow.setColorAt(0.0, QColor(255, 200, 228, 180))
        glow.setColorAt(0.6, QColor(255, 132, 188, 70))
        glow.setColorAt(1.0, QColor(255, 110, 170, 0))
        p.setBrush(glow)
        p.drawEllipse(tip_center, 14.0, 11.0)

        # Частицы над шкалой
        for pt in self._particles:
            alpha = int(max(0.0, min(1.0, pt["life"])) * 220)
            if pt["spark"] > 0.5:
                col = QColor(255, 232, 245, alpha)
            else:
                col = QColor(255, 132, 188, alpha)
            p.setBrush(col)
            r = pt["r"] * (0.55 + 0.45 * pt["life"])
            p.drawEllipse(QPointF(pt["x"], pt["y"]), r, r)

        p.end()





class PinkParticleSlider(QWidget):
    """Кастомный розовый ползунок с градиентом, свечением и плавающими частицами (поддерживает min_val..max_val)."""

    valueChanged = pyqtSignal(int)
    sliderReleased = pyqtSignal(int)

    def __init__(self, value: int = 40, parent=None, min_val: int = 0, max_val: int = 100):
        super().__init__(parent)
        self._min = int(min_val)
        self._max = max(self._min + 1, int(max_val))
        self._value = max(self._min, min(self._max, int(value)))
        self._dragging = False
        self._hovered = False
        self._particles: list[dict[str, float]] = []
        self.setFixedHeight(26)
        self.setMinimumWidth(110)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._pt_timer = QTimer(self)
        self._pt_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._pt_timer.setInterval(36)
        self._pt_timer.timeout.connect(self._step_particles)
        # Запускаем таймер только при наведении/перетаскивании/живых частицах — 0% нагрузки в простое

    def _ratio(self) -> float:
        return (self._value - self._min) / float(self._max - self._min)

    def value(self) -> int:
        return self._value

    def setValue(self, val: int) -> None:
        clamped = max(self._min, min(self._max, int(val)))
        if clamped != self._value:
            self._value = clamped
            self.update()

    def _spawn(self, count: int = 1) -> None:
        pad = 10.0
        w = max(20.0, float(self.width()) - pad * 2.0)
        kx = pad + w * self._ratio()
        cy = self.height() / 2.0
        for _ in range(count):
            self._particles.append({
                "x": kx + random.uniform(-10.0, 6.0),
                "y": cy + random.uniform(-3.0, 3.0),
                "vx": random.uniform(-0.35, 0.45),
                "vy": random.uniform(-0.95, -0.3),
                "r": random.uniform(1.2, 2.7),
                "life": 1.0,
                "decay": random.uniform(0.035, 0.065),
            })
        if len(self._particles) > 22:
            self._particles = self._particles[-22:]

    def _step_particles(self) -> None:
        if not self.isVisible():
            return
        if (self._dragging or self._hovered) and random.random() < 0.5:
            self._spawn(1)
        alive = []
        for pt in self._particles:
            pt["x"] += pt["vx"]
            pt["y"] += pt["vy"]
            pt["life"] -= pt["decay"]
            if pt["life"] > 0.04:
                alive.append(pt)
        self._particles = alive
        if alive or self._dragging or self._hovered:
            self.update()
        else:
            self._pt_timer.stop()

    def _pos_to_val(self, x: float) -> int:
        pad = 10.0
        w = max(10.0, float(self.width()) - pad * 2.0)
        ratio = max(0.0, min(1.0, (x - pad) / w))
        return int(round(self._min + ratio * (self._max - self._min)))

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._spawn(3)
        if not self._pt_timer.isActive():
            self._pt_timer.start()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            nv = self._pos_to_val(float(event.position().x()))
            if nv != self._value:
                self._value = nv
                self.valueChanged.emit(nv)
            self._spawn(4)
            if not self._pt_timer.isActive():
                self._pt_timer.start()
            self.update()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            nv = self._pos_to_val(float(event.position().x()))
            if nv != self._value:
                self._value = nv
                self.valueChanged.emit(nv)
            self._spawn(1)
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            self.sliderReleased.emit(self._value)
            self.update()
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = 10.0
        w = max(10.0, float(self.width()) - pad * 2.0)
        cy = float(self.height()) / 2.0
        bar_h = 6.0
        bar_y = cy - bar_h / 2.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 34))
        p.drawRoundedRect(QRectF(pad, bar_y, w, bar_h), 3.0, 3.0)

        ratio = self._ratio()
        fill_w = max(bar_h, w * ratio)
        grad = QLinearGradient(pad, bar_y, pad + fill_w, bar_y)
        grad.setColorAt(0.0, QColor("#FF5498"))
        grad.setColorAt(0.7, QColor("#FF85B8"))
        grad.setColorAt(1.0, QColor("#FFD6EA"))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(pad, bar_y, fill_w, bar_h), 3.0, 3.0)

        kx = pad + w * ratio
        glow_r = 12.0 if (self._dragging or self._hovered) else 8.5
        glow = QRadialGradient(QPointF(kx, cy), glow_r)
        glow.setColorAt(0.0, QColor(255, 190, 224, 195))
        glow.setColorAt(1.0, QColor(255, 100, 165, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(kx, cy), glow_r, glow_r)

        knob_r = 6.5 if (self._dragging or self._hovered) else 5.5
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(kx, cy), knob_r, knob_r)

        for pt in self._particles:
            a = int(max(0.0, min(1.0, pt["life"])) * 220)
            p.setBrush(QColor(255, 180, 218, a))
            p.drawEllipse(QPointF(pt["x"], pt["y"]), pt["r"], pt["r"])
        p.end()




class CollapsibleSubBlock(QWidget):
    """Контейнер зависимых настроек с гладким сворачиванием-шторкой (НЕ меняет ширину, ползунки не дёргаются!)."""

    def __init__(self, expanded: bool = True, parent=None):
        super().__init__(parent)
        self._expanded = bool(expanded)
        self._inner = QWidget(self)
        self.content_layout = QVBoxLayout(self._inner)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(8)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(self._inner)

        self._anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        if not self._expanded:
            self.setMaximumHeight(0)
            self.hide()

    def _on_anim_finished(self) -> None:
        self._inner.setMinimumHeight(0)
        self._inner.setMaximumHeight(16777215)
        if self._expanded:
            self.setMaximumHeight(16777215)
        else:
            self.setMaximumHeight(0)
            self.hide()

    def set_expanded(self, expanded: bool, animated: bool = True) -> None:
        want = bool(expanded)
        if want == self._expanded and (self.isVisible() == want):
            return
        self._expanded = want
        self._anim.stop()

        if not animated or (not self.isVisible() and not want):
            self._inner.setMinimumHeight(0)
            self._inner.setMaximumHeight(16777215)
            if want:
                self.setMaximumHeight(16777215)
                self.show()
            else:
                self.setMaximumHeight(0)
                self.hide()
            return

        # ВАЖНО: не вызываем adjustSize(), чтобы ширина self._inner и ползунков внутри не сжималась!
        self._inner.setMinimumHeight(0)
        self._inner.setMaximumHeight(16777215)
        self.content_layout.activate()

        if want:
            target_h = max(1, self._inner.sizeHint().height())
            self._inner.setFixedHeight(target_h)
            self.setMaximumHeight(0)
            self.show()
            self._anim.setStartValue(0)
            self._anim.setEndValue(target_h)
            self._anim.start()
        else:
            cur_h = max(1, self._inner.height() if self._inner.height() > 0 else self._inner.sizeHint().height())
            self._inner.setFixedHeight(cur_h)
            self.setMaximumHeight(cur_h)
            self._anim.setStartValue(cur_h)
            self._anim.setEndValue(0)
            self._anim.start()


def _draw_vn_pixel_stepped_box(
    p: QPainter,
    rect: QRectF,
    bg: QColor,
    border: QColor,
    inner: QColor,
    step: float = 3.0,
) -> None:
    """Рисует ступенчатую пиксельную рамку 1-в-1 как у диалогового окна Ауры (внешняя + внутренняя + угловые пиксели)."""
    s = step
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
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawPolygon(poly)

    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(inner, 1.5))
    p.drawRect(QRectF(x + s + 1.0, y + s + 1.0, max(2.0, w - 2.0 * s - 2.0), max(2.0, h - 2.0 * s - 2.0)))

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
    p.restore()


class _PixelComboListView(QListView):
    """Выпадающий список со ступенчатой пиксельной рамкой и плавной выпирающей за границы подсветкой."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bg = QColor("#221826")
        self._border = QColor("#F9B5D0")
        self._inner = QColor("#6E3B59")
        self._hi_bg = QColor("#FF5C9E")
        self._hi_bord = QColor("#FFD8E8")
        self._hi_inner = QColor("#FF99C2")
        self._is_pixel = True

        self._hi_y = 0.0
        self._hi_h = 0.0
        self._hi_target_y = 0.0
        self._hi_target_h = 0.0
        self._hi_alpha = 0.0
        self._hi_has_target = False

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSpacing(1)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # Боковой отступ 13px даёт место для выпирающей за границы пиксельной подсветки!
        self.setViewportMargins(13, 8, 13, 8)

        self._hi_timer = QTimer(self)
        self._hi_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._hi_timer.setInterval(20)
        self._hi_timer.timeout.connect(self._step_highlight)

    def set_frame_colors(
        self,
        bg: str,
        border: str,
        inner: str,
        hi_bg: str,
        hi_bord: str,
        hi_inner: str,
        is_pixel: bool,
    ) -> None:
        self._bg = QColor(bg)
        self._bg.setAlpha(246)
        self._border = QColor(border)
        self._inner = QColor(inner)
        self._hi_bg = QColor(hi_bg)
        self._hi_bord = QColor(hi_bord)
        self._hi_inner = QColor(hi_inner)
        self._is_pixel = is_pixel
        self.viewport().update()

    def _set_target_index(self, idx, snap: bool = False) -> None:
        if not idx.isValid():
            return
        r = self.visualRect(idx)
        if r.height() <= 0:
            return
        ty = float(r.top())
        th = float(r.height())
        if snap or not self._hi_has_target:
            self._hi_y = ty
            self._hi_h = th
            self._hi_alpha = 1.0
        self._hi_target_y = ty
        self._hi_target_h = th
        self._hi_has_target = True
        if not self._hi_timer.isActive():
            self._hi_timer.start()
        self.viewport().update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        cur = self.currentIndex()
        if cur.isValid():
            QTimer.singleShot(0, lambda: self._set_target_index(self.currentIndex(), snap=True))

    def mouseMoveEvent(self, event) -> None:
        idx = self.indexAt(event.position().toPoint())
        if idx.isValid():
            self._set_target_index(idx, snap=False)
        super().mouseMoveEvent(event)

    def currentChanged(self, current, previous) -> None:
        super().currentChanged(current, previous)
        if current.isValid():
            self._set_target_index(current, snap=False)

    def _step_highlight(self) -> None:
        if not self.isVisible():
            self._hi_timer.stop()
            return
        dy = self._hi_target_y - self._hi_y
        dh = self._hi_target_h - self._hi_h
        da = 1.0 - self._hi_alpha
        self._hi_y += dy * 0.28
        self._hi_h += dh * 0.28
        self._hi_alpha += da * 0.24
        if abs(dy) < 0.35 and abs(dh) < 0.35 and abs(da) < 0.02:
            self._hi_y = self._hi_target_y
            self._hi_h = self._hi_target_h
            self._hi_alpha = 1.0
            self._hi_timer.stop()
        self.viewport().update()

    def paintEvent(self, event) -> None:
        # 1. Рисуем ступенчатую рамку списка с отступом 6px по бокам
        p = QPainter(self.viewport())
        vw = float(self.viewport().width())
        vh = float(self.viewport().height())
        frame_rect = QRectF(6.0, 2.0, max(10.0, vw - 12.0), max(10.0, vh - 4.0))
        if self._is_pixel:
            _draw_vn_pixel_stepped_box(p, frame_rect, self._bg, self._border, self._inner, step=4.0)
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            path = QPainterPath()
            path.addRoundedRect(frame_rect, 10.0, 10.0)
            p.setPen(QPen(self._border, 1.5))
            p.setBrush(self._bg)
            p.drawPath(path)

        # 2. Плавная выпирающая за границы (x=1..vw-1) пиксельная подсветка активного пункта!
        if self._hi_has_target and self._hi_h > 2.0 and self._hi_alpha > 0.02:
            # Смещение координат item (visualRect) относительно viewport
            hi_rect = QRectF(1.0, self._hi_y - 1.0, max(12.0, vw - 2.0), self._hi_h + 2.0)
            bg_c = QColor(self._hi_bg)
            bg_c.setAlpha(int(242 * self._hi_alpha))
            bord_c = QColor(self._hi_bord)
            bord_c.setAlpha(int(255 * self._hi_alpha))
            in_c = QColor(self._hi_inner)
            in_c.setAlpha(int(220 * self._hi_alpha))
            if self._is_pixel:
                _draw_vn_pixel_stepped_box(p, hi_rect, bg_c, bord_c, in_c, step=3.0)
            else:
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                hp = QPainterPath()
                hp.addRoundedRect(hi_rect, 8.0, 8.0)
                p.setPen(QPen(bord_c, 1.5))
                p.setBrush(bg_c)
                p.drawPath(hp)
        p.end()

        # 3. Поверх рисуем текст пунктов (фон самих item прозрачный)
        super().paintEvent(event)


class PinkComboBox(QComboBox):
    """Кастомный выпадающий список 1-в-1 в стиле пиксельного розового окна ответа Ауры (vn_pixel)."""

    def __init__(self, parent=None, pixel_theme: str | None = None):
        super().__init__(parent)
        self._pixel_theme = pixel_theme
        self._ui_scale = 1.0
        self._hovered = False
        self._bg_col = QColor("#221826")
        self._bord_col = QColor("#F9B5D0")
        self._inner_col = QColor("#6E3B59")
        self._txt_col = QColor("#FFF5FA")
        self._is_pixel = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lv = _PixelComboListView(self)
        self.setView(lv)

        popup = self.view().window()
        if popup is not None:
            popup.setWindowFlags(
                Qt.WindowType.Popup
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.NoDropShadowWindowHint
            )
            popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            popup.setAutoFillBackground(False)
            if isinstance(popup, QFrame):
                popup.setFrameShape(QFrame.Shape.NoFrame)
                popup.setLineWidth(0)
            popup.setStyleSheet("background: transparent; border: none; margin: 0px; padding: 0px;")

        self.apply_style(pixel_theme, self._ui_scale)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def showPopup(self) -> None:
        popup = self.view().window()
        if popup is not None:
            popup.setStyleSheet("background: transparent; border: none; margin: 0px; padding: 0px;")
        super().showPopup()

    def apply_style(self, pixel_theme: str | None = None, scale: float = 1.0) -> None:
        self._pixel_theme = pixel_theme
        self._ui_scale = max(0.75, min(1.5, float(scale)))
        fs = max(9.5, round(12.0 * self._ui_scale, 1))

        if pixel_theme == "cyber_mono":
            bg, bord, inner, txt = "#0D0D0F", "#F5F5F7", "#52525A", "#FFFFFF"
            hi_bg, hi_bord, hi_inner = "#32323A", "#FFFFFF", "#8A8A96"
            font = "'JetBrains Mono', 'Consolas', monospace"
            is_pixel = True
        elif pixel_theme == "neko_pixel":
            bg, bord, inner, txt = "#281C22", "#FFB7C5", "#FFD8A8", "#FFF6EE"
            hi_bg, hi_bord, hi_inner = "#FF759F", "#FFE5B4", "#FFB7C5"
            font = "'JetBrains Mono', 'Consolas', monospace"
            is_pixel = True
        elif pixel_theme == "classic":
            bg, bord, inner, txt = "#1C1C1E", "#5A5A60", "#3A3A3E", "#F5F5F7"
            hi_bg, hi_bord, hi_inner = "#FF5C9E", "#FFD8E8", "#FF8FC0"
            font = _FONT_STACK
            is_pixel = False
        else:
            # 1-в-1 как розовое пиксельное окно ответа Ауры (vn_pixel)!
            bg, bord, inner, txt = "#221826", "#F9B5D0", "#6E3B59", "#FFF5FA"
            hi_bg, hi_bord, hi_inner = "#FF5C9E", "#FFD8E8", "#FF99C2"
            font = "'JetBrains Mono', 'Consolas', monospace"
            is_pixel = True

        self._bg_col = QColor(bg)
        self._bg_col.setAlpha(242)
        self._bord_col = QColor(bord)
        self._inner_col = QColor(inner)
        self._txt_col = QColor(txt)
        self._is_pixel = is_pixel

        pad_v = "4px" if pixel_theme else "6px"
        self.setStyleSheet(
            f"""
            QComboBox {{
                background: transparent;
                color: {txt};
                border: none;
                padding: {pad_v} 26px {pad_v} 11px;
                font-size: {fs}px;
                font-weight: 600;
                font-family: {font};
            }}
            QComboBox::drop-down {{
                border: none;
                background: transparent;
                width: 24px;
            }}
            QComboBox::down-arrow {{
                image: none;
                border: none;
                width: 0px;
                height: 0px;
            }}
            """
        )
        lv = self.view()
        if isinstance(lv, _PixelComboListView):
            lv.set_frame_colors(bg, bord, inner, hi_bg, hi_bord, hi_inner, is_pixel)
        lv.setStyleSheet(
            f"""
            QListView {{
                background: transparent;
                color: {txt};
                border: none;
                outline: 0;
                font-size: {fs}px;
                font-family: {font};
            }}
            QListView::item {{
                padding: 6px 10px;
                color: {txt};
                background: transparent;
                border: none;
            }}
            QListView::item:hover {{
                background: transparent;
                color: #FFFFFF;
                font-weight: 700;
            }}
            QListView::item:selected {{
                background: transparent;
                color: #FFFFFF;
                font-weight: 700;
            }}
            """
        )
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        bord = QColor("#FFFFFF") if self._hovered else self._bord_col
        if self._is_pixel:
            _draw_vn_pixel_stepped_box(p, rect, self._bg_col, bord, self._inner_col, step=3.0)
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            path = QPainterPath()
            path.addRoundedRect(rect, 9.0, 9.0)
            p.setPen(QPen(bord, 1.5))
            p.setBrush(self._bg_col)
            p.drawPath(path)

        p.setPen(self._txt_col)
        p.setFont(self.font())
        text_rect = QRectF(11.0, 2.0, max(10.0, self.width() - 34.0), self.height() - 4.0)
        fm = self.fontMetrics()
        elided = fm.elidedText(self.currentText(), Qt.TextElideMode.ElideRight, int(text_rect.width()))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

        cx = float(self.width()) - 14.0
        cy = float(self.height()) / 2.0
        arrow_col = QColor("#FFFFFF") if self._hovered else self._bord_col
        if self._is_pixel:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(arrow_col)
            p.drawRect(QRectF(cx - 4.0, cy - 2.0, 8.0, 2.0))
            p.drawRect(QRectF(cx - 2.0, cy, 4.0, 2.0))
            p.drawRect(QRectF(cx - 1.0, cy + 2.0, 2.0, 2.0))
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(arrow_col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.2))
            p.drawLine(QPointF(cx, cy + 2.2), QPointF(cx + 4.0, cy - 2.0))
        p.end()


class _GlobalButtonHoverFilter(QObject):
    """Глобальный фильтр наведения: все кнопки по проекту плавно подсвечиваются и слегка увеличиваются/всплывают."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anims: dict[int, tuple[QPropertyAnimation, QGraphicsDropShadowEffect]] = {}
        self._icon_bases: dict[int, QSize] = {}

    def _is_eligible(self, obj) -> bool:
        if not isinstance(obj, QPushButton):
            return False
        if isinstance(obj, (PinkHoverNavButton, GlowingStartButton)):
            return False
        if not obj.isEnabled() or obj.width() < 22 or obj.height() < 20:
            return False
        return True

    def _ensure_shadow(self, btn: QPushButton) -> tuple[QPropertyAnimation, QGraphicsDropShadowEffect] | None:
        bid = id(btn)
        existing = self._anims.get(bid)
        if existing is not None:
            return existing
        if btn.graphicsEffect() is not None:
            return None
        eff = QGraphicsDropShadowEffect(btn)
        eff.setOffset(0, 0)
        eff.setColor(QColor(255, 111, 168, 0))
        eff.setBlurRadius(0.0)
        btn.setGraphicsEffect(eff)

        anim = QPropertyAnimation(eff, b"blurRadius", btn)
        anim.setDuration(150)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anims[bid] = (anim, eff)
        btn.destroyed.connect(functools.partial(self._cleanup_btn, bid))
        return anim, eff

    def _cleanup_btn(self, bid: int, *_args) -> None:
        self._anims.pop(bid, None)
        self._icon_bases.pop(bid, None)

    def eventFilter(self, obj, event) -> bool:
        etype = event.type()
        if etype == QEvent.Type.Enter and self._is_eligible(obj):
            pair = self._ensure_shadow(obj)
            if pair:
                anim, eff = pair
                eff.setColor(QColor(255, 126, 184, 185))
                anim.stop()
                anim.setStartValue(eff.blurRadius())
                anim.setEndValue(18.0)
                anim.start()
            if not obj.icon().isNull():
                bid = id(obj)
                base = self._icon_bases.setdefault(bid, obj.iconSize())
                obj.setIconSize(QSize(base.width() + 2, base.height() + 2))
            if obj.width() >= 52:
                # Аккуратное визуальное увеличение шрифта/масштаба без сдвига соседних виджетов
                f = obj.font()
                if not obj.property("_hover_orig_ps"):
                    ps = f.pointSizeF()
                    if ps > 0:
                        obj.setProperty("_hover_orig_ps", ps)
                        f.setPointSizeF(ps + 0.6)
                        obj.setFont(f)
        elif etype == QEvent.Type.Leave and isinstance(obj, QPushButton):
            bid = id(obj)
            pair = self._anims.get(bid)
            if pair:
                anim, eff = pair
                anim.stop()
                anim.setStartValue(eff.blurRadius())
                anim.setEndValue(0.0)
                anim.start()
            if bid in self._icon_bases:
                obj.setIconSize(self._icon_bases[bid])
            orig_ps = obj.property("_hover_orig_ps")
            if orig_ps:
                f = obj.font()
                f.setPointSizeF(float(orig_ps))
                obj.setFont(f)
                obj.setProperty("_hover_orig_ps", None)
        return False


_GLOBAL_HOVER_FILTER: _GlobalButtonHoverFilter | None = None


def install_global_button_hover(app: QApplication) -> None:
    """Подключает плавное свечение и лёгкое увеличение ко всем кнопкам приложения."""
    global _GLOBAL_HOVER_FILTER
    if _GLOBAL_HOVER_FILTER is None and app is not None:
        _GLOBAL_HOVER_FILTER = _GlobalButtonHoverFilter(app)
        app.installEventFilter(_GLOBAL_HOVER_FILTER)


_TOOL_INSTALL_INFO: dict[str, dict[str, object]] = {
    "vscode": {
        "title": "Visual Studio Code",
        "manual": "Скачай VS Code с code.visualstudio.com (на Windows: winget install Microsoft.VisualStudioCode).",
        "win_cmd": ["winget", "install", "-e", "--id", "Microsoft.VisualStudioCode"],
        "linux_cmd": None,
    },
    "ffmpeg": {
        "title": "FFmpeg / ffplay",
        "manual": "Linux: sudo apt install -y ffmpeg\nWindows: winget install Gyan.FFmpeg",
        "win_cmd": ["winget", "install", "Gyan.FFmpeg"],
        "linux_cmd": None,
    },
    "mpv": {
        "title": "MPV плеер",
        "manual": "Linux: sudo apt install -y mpv\nWindows: winget install mpv.net",
        "win_cmd": ["winget", "install", "mpv.net"],
        "linux_cmd": None,
    },
    "yt_dlp": {
        "title": "yt-dlp (YouTube / SoundCloud)",
        "manual": "Устанавливается через pip: pip install -U yt-dlp",
        "pip": ["yt-dlp"],
    },
    "microphone": {
        "title": "Микрофон (SpeechRecognition)",
        "manual": "Устанавливается через pip: pip install SpeechRecognition PyAudio",
        "pip": ["SpeechRecognition"],
    },
    "screen_click": {
        "title": "Управление мышью (pyautogui)",
        "manual": "Устанавливается через pip: pip install pyautogui",
        "pip": ["pyautogui"],
    },
}


class GlowingStartButton(QPushButton):
    """Большая розовая кнопка с плавным увеличением и мягким свечением сзади при наведении."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._base_w = 340
        self._base_h = 54
        self.setFixedSize(self._base_w, self._base_h)
        self.setStyleSheet(
            """
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5498, stop:1 #FF85B8);
                color: #FFFFFF;
                border: 2px solid rgba(255, 220, 238, 195);
                border-radius: 16px;
                font-size: 16px;
                font-weight: 700;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF69A6, stop:1 #FFA0C8);
                border: 2px solid #FFF0F7;
            }
            QPushButton:pressed {
                background-color: #E54D8A;
            }
            """
        )

        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setOffset(0, 0)
        self._shadow.setColor(QColor(255, 111, 168, 120))
        self._shadow.setBlurRadius(14)
        self.setGraphicsEffect(self._shadow)

        self._hover_t = 0.0
        self._anim = QPropertyAnimation(self, b"hover_t", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover_t(self) -> float:
        return self._hover_t

    def _set_hover_t(self, val: float) -> None:
        self._hover_t = float(val)
        w = int(round(self._base_w + 18 * self._hover_t))
        h = int(round(self._base_h + 6 * self._hover_t))
        self.setFixedSize(w, h)
        self._shadow.setBlurRadius(14.0 + 18.0 * self._hover_t)
        self._shadow.setColor(QColor(255, 111, 168, int(115 + 110 * self._hover_t)))

    hover_t = pyqtProperty(float, fget=_get_hover_t, fset=_set_hover_t)

    def enterEvent(self, event) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover_t)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover_t)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)


class ToolInstallerDialog(QDialog):
    """Мини-окно установки отсутствующего компонента прямо внутри AURA с розовой полоской и частицами."""

    _done_sig = pyqtSignal(bool, str)

    def __init__(self, tool_id: str, parent=None):
        super().__init__(parent)
        self._tool_id = tool_id
        self._info = _TOOL_INSTALL_INFO.get(tool_id, {"title": tool_id, "manual": "Установи пакет вручную."})
        self.setWindowTitle(f"Установка: {self._info['title']}")
        self.setFixedSize(460, 210)
        self.setStyleSheet(_MAC_DIALOG_STYLE)
        self._done_sig.connect(self._on_finished)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        t = QLabel(f"Установка «{self._info['title']}»")
        t.setObjectName("Section")
        lay.addWidget(t)

        self._status = QLabel("Подготовка к установке…")
        self._status.setObjectName("Hint")
        self._status.setWordWrap(True)
        lay.addWidget(self._status)

        self._bar = PinkParticleProgressBar(self)
        lay.addWidget(self._bar)

        self._close_btn = QPushButton("Закрыть")
        self._close_btn.setObjectName("MacSecondary")
        self._close_btn.setEnabled(False)
        self._close_btn.clicked.connect(self.accept)
        lay.addWidget(self._close_btn, alignment=Qt.AlignmentFlag.AlignRight)

        QTimer.singleShot(150, self._start_install)

    def _start_install(self) -> None:
        self._bar.set_target_progress(0.28, burst=True)
        pip_pkgs = self._info.get("pip")
        win_cmd = self._info.get("win_cmd") if sys.platform == "win32" else None

        if pip_pkgs:
            cmd = [sys.executable, "-m", "pip", "install", "-U", *pip_pkgs]
            self._status.setText(f"Скачиваю и устанавливаю через pip: {' '.join(pip_pkgs)}…")
        elif win_cmd:
            cmd = list(win_cmd)
            self._status.setText(f"Запускаю установщик Windows: {' '.join(cmd)}…")
        else:
            self._bar.set_target_progress(1.0, burst=False)
            self._status.setText(
                "Этот системный пакет на Linux требует sudo. Выполни в терминале:\n"
                + str(self._info.get("manual", ""))
            )
            self._close_btn.setEnabled(True)
            return

        def _worker() -> None:
            try:
                kwargs = {"capture_output": True, "text": True, "check": False}
                if sys.platform == "win32":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                res = subprocess.run(cmd, **kwargs)
                if res.returncode == 0:
                    self._done_sig.emit(True, f"«{self._info['title']}» успешно установлено!")
                else:
                    err = (res.stderr or res.stdout or "Ошибка установки").strip().splitlines()[-1][:160]
                    self._done_sig.emit(False, f"Не удалось установить автоматически: {err}")
            except Exception as e:
                self._done_sig.emit(False, f"Ошибка запуска установщика: {e}")

        QTimer.singleShot(700, lambda: self._bar.set_target_progress(0.72, burst=True))
        threading.Thread(target=_worker, daemon=True).start()

    def _on_finished(self, ok: bool, msg: str) -> None:
        self._bar.set_target_progress(1.0, burst=ok)
        self._status.setText(msg)
        self._close_btn.setEnabled(True)


class SetupWizard(QDialog):
    """
    Приветственное окно AURA:
    - Спрайт персонажа на заднем фоне (меняется с плавным переходом на каждом шаге, на старте — neko.png).
    - Пошаговый опросник: приветствие -> имя -> права управления -> проверка ПК -> финал.
    - Розовая шкала прогресса снизу с частицами.
    """

    _STEP_SPRITES = (
        "neko",      # 0: Приветствие (котик)
        "idea",      # 1: Ядро ИИ и голос
        "happy",     # 2: Знакомство / имя
        "smug",      # 3: Права управления (только хозяин / все)
        "search",    # 4: Проверка программ на ПК
        "love",      # 5: Готово к запуску
    )
    _STEP_PROGRESS = (0.14, 0.32, 0.50, 0.68, 0.85, 1.0)

    def __init__(self, parent=None, is_reconfigure: bool = False):
        super().__init__(parent)
        self._is_reconfigure = is_reconfigure
        self.wants_guide = not is_reconfigure
        self._tool_switches: dict[str, MacToggleSwitch] = {}
        self._tool_badges: dict[str, QLabel] = {}
        self._sprites: dict[str, QPixmap] = {}

        self._prev_sprite_key = "neko"
        self._curr_sprite_key = "neko"
        self._sprite_blend = 1.0
        self._sprite_anim = QPropertyAnimation(self, b"sprite_blend", self)
        self._sprite_anim.setDuration(320)
        self._sprite_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.setWindowTitle(f"AURA {APP_VERSION} — Настройка")
        self.setMinimumSize(900, 610)
        self.resize(1020, 650)
        self.setStyleSheet(_MAC_DIALOG_STYLE)

        self._load_bg_sprites()
        self._build_ui()

        if self._is_reconfigure:
            self._go_to_step(4, burst=False)
        else:
            self._go_to_step(0, burst=False)

    def _get_sprite_blend(self) -> float:
        return self._sprite_blend

    def _set_sprite_blend(self, val: float) -> None:
        self._sprite_blend = float(val)
        self.update()

    sprite_blend = pyqtProperty(float, fget=_get_sprite_blend, fset=_set_sprite_blend)

    def _load_bg_sprites(self) -> None:
        for png in SPRITES_DIR.glob("*.png"):
            if png.stem == "heart":
                continue
            pix = QPixmap(str(png))
            if not pix.isNull():
                self._sprites[png.stem] = pix

    def _resolve_sprite(self, key: str) -> QPixmap | None:
        for candidate in (key, "neko", "idea", "happy", "neutral"):
            if candidate in self._sprites:
                return self._sprites[candidate]
        return None

    def _set_bg_sprite(self, key: str) -> None:
        if key == self._curr_sprite_key:
            return
        self._prev_sprite_key = self._curr_sprite_key
        self._curr_sprite_key = key
        self._sprite_anim.stop()
        self._sprite_anim.setStartValue(0.0)
        self._sprite_anim.setEndValue(1.0)
        self._sprite_anim.start()


    def showEvent(self, event) -> None:
        super().showEvent(event)
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        w, h = self.width(), self.height()

        # Нежный фоновый градиент (тёмный macOS + лёгкий розовый ореол справа за персонажем)
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#18181C"))
        bg.setColorAt(0.65, QColor("#1F1C24"))
        bg.setColorAt(1.0, QColor("#291E2A"))
        p.fillRect(self.rect(), bg)

        halo = QRadialGradient(QPointF(w * 0.80, h * 0.52), h * 0.62)
        halo.setColorAt(0.0, QColor(255, 130, 188, 52))
        halo.setColorAt(1.0, QColor(255, 130, 188, 0))
        p.fillRect(self.rect(), halo)

        # Отрисовка спрайта на заднем фоне справа с плавным кроссфейдом
        def _draw_sprite(key: str, opacity: float) -> None:
            pix = self._resolve_sprite(key)
            if not pix or opacity <= 0.01:
                return
            target_h = int(h * 0.90)
            scaled = pix.scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
            x = w - scaled.width() + 24
            y = h - scaled.height()
            p.save()
            p.setOpacity(opacity * 0.88)
            p.drawPixmap(x, y, scaled)
            p.restore()

        if self._sprite_blend < 0.99 and self._prev_sprite_key != self._curr_sprite_key:
            _draw_sprite(self._prev_sprite_key, 1.0 - self._sprite_blend)
        _draw_sprite(self._curr_sprite_key, self._sprite_blend)

        # Мягкое затемнение слева под карточками для идеальной читаемости текста
        left_mask = QLinearGradient(0, 0, w * 0.72, 0)
        left_mask.setColorAt(0.0, QColor(22, 22, 26, 215))
        left_mask.setColorAt(0.65, QColor(22, 22, 26, 155))
        left_mask.setColorAt(1.0, QColor(22, 22, 26, 0))
        p.fillRect(self.rect(), left_mask)
        p.end()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 14)
        root.setSpacing(10)

        # Контент опросника располагаем слева (оставляя справа пространство под её спрайт на фоне)
        main_row = QHBoxLayout()
        main_row.setSpacing(0)

        left_col = QWidget()
        left_col.setMaximumWidth(600)
        l_lay = QVBoxLayout(left_col)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.setSpacing(10)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome_page())   # 0
        self.stack.addWidget(self._build_engine_page())    # 1
        self.stack.addWidget(self._build_name_page())      # 2
        self.stack.addWidget(self._build_access_page())    # 3
        self.stack.addWidget(self._build_pc_page())        # 4
        self.stack.addWidget(self._build_finish_page())    # 5
        l_lay.addWidget(self.stack, stretch=1)

        main_row.addWidget(left_col, stretch=3)
        main_row.addStretch(1)
        root.addLayout(main_row, stretch=1)

        # Розовая шкала прогресса снизу с частицами
        self.progress_bar = PinkParticleProgressBar(self)
        root.addWidget(self.progress_bar)

        credits_lbl = QLabel(f"Powered by {'  •  '.join(CREDITS_COMPANIES)}")
        credits_lbl.setObjectName("Credits")
        credits_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(credits_lbl)

    def _go_to_step(self, index: int, burst: bool = True) -> None:
        idx = max(0, min(self.stack.count() - 1, index))
        self.stack.setCurrentIndex(idx)
        self._set_bg_sprite(self._STEP_SPRITES[idx])
        self.progress_bar.set_target_progress(self._STEP_PROGRESS[idx], burst=burst)
        if idx == 5:
            self._refresh_summary()

    # --- Шаг 0: Приветствие (neko.png на фоне) ---

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        badge = QLabel(f"ШАГ 1 ИЗ 6  •  AURA {APP_VERSION}")
        badge.setObjectName("StepBadge")
        badge.setFixedHeight(24)
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel(f"Привет! Я — AURA {APP_VERSION} ♡")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Давай быстро настроим меня под твой ПК: выберем ядро ИИ и голос, имя, права доступа "
            "и проверим установленные инструменты. Это займёт меньше минуты!"
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        lay.addStretch(1)

        # Большая розовая кнопка слева с запасом под свечение (не обрезается по краям)
        btn_wrap = QWidget()
        btn_wrap.setFixedHeight(112)
        bw_lay = QHBoxLayout(btn_wrap)
        bw_lay.setContentsMargins(18, 22, 26, 22)
        start_btn = GlowingStartButton("Начать настройку →", self)
        start_btn.clicked.connect(lambda: self._go_to_step(1))
        bw_lay.addWidget(start_btn, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        bw_lay.addStretch(1)
        lay.addWidget(btn_wrap)

        lay.addStretch(1)

        # Нижняя строка: Выход и серая кнопка «Настроить автоматически» СЛЕВА
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        exit_btn = QPushButton("Выход")
        exit_btn.setObjectName("MacSecondary")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        bottom.addWidget(exit_btn)

        auto_btn = QPushButton("Настроить автоматически")
        auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        auto_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(74, 34, 58, 190);
                color: #FFB3D4;
                border: 1px solid rgba(255, 142, 192, 90);
                border-radius: 9px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(108, 44, 82, 225);
                color: #FFFFFF;
                border: 1px solid #FFB3D4;
            }
            """
        )
        auto_btn.clicked.connect(self._on_auto_setup)
        bottom.addWidget(auto_btn)

        bottom.addStretch()
        lay.addLayout(bottom)

        return page

    # --- Шаг 1: Выбор ядра ИИ и голоса (idea.png на фоне) ---

    def _build_engine_page(self) -> QWidget:
        from modules.api_llm import load_custom_api_config

        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        badge = QLabel("ШАГ 2 ИЗ 6  •  ЯДРО И ГОЛОС")
        badge.setObjectName("StepBadge")
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel("Выбери ядро ИИ и голос")
        title.setObjectName("Title")
        lay.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body_w = QWidget()
        body_lay = QVBoxLayout(body_w)
        body_lay.setContentsMargins(0, 0, 4, 0)
        body_lay.setSpacing(10)

        cfg = load_custom_api_config()
        cur_base = get_base_module()
        self._engine_group = QButtonGroup(self)
        self._engine_group.setExclusive(True)

        llm_card = QFrame()
        llm_card.setObjectName("Card")
        l_lay = QVBoxLayout(llm_card)
        l_lay.setContentsMargins(16, 12, 16, 12)
        l_lay.setSpacing(7)
        l_hdr = QLabel("Ядро интеллекта (LLM)")
        l_hdr.setObjectName("Section")
        l_lay.addWidget(l_hdr)

        self.rb_eng_ds = QRadioButton("DeepSeek Web (бесплатно через Chromium)")
        self.rb_eng_local = QRadioButton("Локальная LLM (Ollama / LM Studio на своём ПК)")
        self.rb_eng_api = QRadioButton("LLM по API (OpenAI / OpenRouter / Groq / свой сервер)")

        self._wiz_local_llm_box = CollapsibleSubBlock(expanded=(cur_base == "local_llm"), parent=self)
        loc_row = QHBoxLayout()
        loc_row.setSpacing(6)
        self.wiz_local_url = QLineEdit(cfg.local_llm_url)
        self.wiz_local_url.setPlaceholderText("URL: http://localhost:11434/v1")
        self.wiz_local_model = QLineEdit(cfg.local_llm_model)
        self.wiz_local_model.setPlaceholderText("Модель (llama3.2 / qwen2.5)")
        loc_row.addWidget(self.wiz_local_url, stretch=2)
        loc_row.addWidget(self.wiz_local_model, stretch=1)
        self._wiz_local_llm_box.content_layout.addLayout(loc_row)

        self._wiz_api_llm_box = CollapsibleSubBlock(expanded=(cur_base == "api_llm"), parent=self)
        api_r1 = QHBoxLayout()
        api_r1.setSpacing(6)
        self.wiz_api_url = QLineEdit(cfg.llm_url)
        self.wiz_api_url.setPlaceholderText("API URL (https://api.openai.com/v1)")
        self.wiz_api_model = QLineEdit(cfg.llm_model)
        self.wiz_api_model.setPlaceholderText("Модель (gpt-4o-mini)")
        api_r1.addWidget(self.wiz_api_url, stretch=2)
        api_r1.addWidget(self.wiz_api_model, stretch=1)
        self._wiz_api_llm_box.content_layout.addLayout(api_r1)
        self.wiz_api_key = QLineEdit(cfg.llm_api_key)
        self.wiz_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.wiz_api_key.setPlaceholderText("API-ключ (sk-...)")
        self._wiz_api_llm_box.content_layout.addWidget(self.wiz_api_key)

        for rb, eid in (
            (self.rb_eng_ds, "deepseek_web"),
            (self.rb_eng_local, "local_llm"),
            (self.rb_eng_api, "api_llm"),
        ):
            rb.setChecked(cur_base == eid)
            self._engine_group.addButton(rb)
            l_lay.addWidget(rb)
            if eid == "local_llm":
                l_lay.addWidget(self._wiz_local_llm_box)
            elif eid == "api_llm":
                l_lay.addWidget(self._wiz_api_llm_box)

        self.rb_eng_ds.toggled.connect(lambda ch: ch and (self._wiz_local_llm_box.set_expanded(False, True), self._wiz_api_llm_box.set_expanded(False, True)))
        self.rb_eng_local.toggled.connect(lambda ch: self._wiz_local_llm_box.set_expanded(bool(ch), True))
        self.rb_eng_api.toggled.connect(lambda ch: self._wiz_api_llm_box.set_expanded(bool(ch), True))
        body_lay.addWidget(llm_card)

        cur_voice = str(load_settings().get("voice_engine_mode", "local") or "local").lower()
        self._voice_group = QButtonGroup(self)
        self._voice_group.setExclusive(True)

        v_card = QFrame()
        v_card.setObjectName("Card")
        v_lay = QVBoxLayout(v_card)
        v_lay.setContentsMargins(16, 12, 16, 12)
        v_lay.setSpacing(7)
        v_hdr = QLabel("Озвучка (Голос)")
        v_hdr.setObjectName("Section")
        v_lay.addWidget(v_hdr)

        self.rb_voice_local = QRadioButton("Локальный синтез (Silero TTS + RVC v2 офлайн)")
        self.rb_voice_voxra = QRadioButton("VOXRA Studio (автозапуск в фоне + автоподхват API)")
        self.rb_voice_api = QRadioButton("Свой внешний TTS API (OpenAI-совместимый)")
        self.rb_voice_local.setChecked(cur_voice not in ("api", "voxra"))
        self.rb_voice_voxra.setChecked(cur_voice == "voxra")
        self.rb_voice_api.setChecked(cur_voice == "api")
        self._voice_group.addButton(self.rb_voice_local)
        self._voice_group.addButton(self.rb_voice_voxra)
        self._voice_group.addButton(self.rb_voice_api)

        det_vx = detect_voxra_dir()
        self._wiz_voxra_box = CollapsibleSubBlock(expanded=(cur_voice == "voxra"), parent=self)
        vx_row = QHBoxLayout()
        vx_row.setSpacing(6)
        self.wiz_voxra_dir = QLineEdit(str(det_vx) if det_vx else str(load_settings().get("voxra_dir", "") or ""))
        self.wiz_voxra_dir.setPlaceholderText("Путь к папке VOXRA (например /home/user/Work/Me/VOXRA)")
        pick_vx = QPushButton("Выбрать…")
        pick_vx.setObjectName("MacSecondary")
        pick_vx.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_vx.clicked.connect(self._pick_wizard_voxra_dir)
        vx_row.addWidget(self.wiz_voxra_dir, stretch=1)
        vx_row.addWidget(pick_vx)
        self._wiz_voxra_box.content_layout.addLayout(vx_row)

        self._wiz_vapi_box = CollapsibleSubBlock(expanded=(cur_voice == "api"), parent=self)
        self.wiz_vapi_url = QLineEdit(cfg.voice_url)
        self.wiz_vapi_url.setPlaceholderText("TTS API URL (https://api.openai.com/v1/audio/speech)")
        self._wiz_vapi_box.content_layout.addWidget(self.wiz_vapi_url)
        va_r2 = QHBoxLayout()
        va_r2.setSpacing(6)
        self.wiz_vapi_key = QLineEdit(cfg.voice_api_key)
        self.wiz_vapi_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.wiz_vapi_key.setPlaceholderText("API-ключ голоса")
        self.wiz_vapi_model = QLineEdit(cfg.voice_model or "tts-1")
        self.wiz_vapi_model.setPlaceholderText("tts-1")
        self.wiz_vapi_name = QLineEdit(cfg.voice_name or "nova")
        self.wiz_vapi_name.setPlaceholderText("Голос")
        va_r2.addWidget(self.wiz_vapi_key, stretch=2)
        va_r2.addWidget(self.wiz_vapi_model, stretch=1)
        va_r2.addWidget(self.wiz_vapi_name, stretch=1)
        self._wiz_vapi_box.content_layout.addLayout(va_r2)

        v_lay.addWidget(self.rb_voice_local)
        v_lay.addWidget(self.rb_voice_voxra)
        v_lay.addWidget(self._wiz_voxra_box)
        v_lay.addWidget(self.rb_voice_api)
        v_lay.addWidget(self._wiz_vapi_box)

        self.rb_voice_local.toggled.connect(lambda ch: ch and (self._wiz_voxra_box.set_expanded(False, True), self._wiz_vapi_box.set_expanded(False, True)))
        self.rb_voice_voxra.toggled.connect(lambda ch: self._wiz_voxra_box.set_expanded(bool(ch), True))
        self.rb_voice_api.toggled.connect(lambda ch: self._wiz_vapi_box.set_expanded(bool(ch), True))

        body_lay.addWidget(v_card)
        body_lay.addStretch()
        scroll.setWidget(body_w)
        lay.addWidget(scroll, stretch=1)

        nav = QHBoxLayout()
        back_btn = QPushButton("← Назад")
        back_btn.setObjectName("MacSecondary")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._go_to_step(0))
        nav.addWidget(back_btn)
        nav.addStretch()
        next_btn = QPushButton("Далее →")
        next_btn.setObjectName("MacPrimary")
        next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        next_btn.clicked.connect(lambda: self._go_to_step(2))
        nav.addWidget(next_btn)
        lay.addLayout(nav)
        return page

    def _pick_wizard_voxra_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Выбери папку проекта VOXRA")
        if d:
            self.wiz_voxra_dir.setText(d)

    # --- Шаг 1: Имя помощницы (happy.png на фоне) ---

    def _build_name_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 3 ИЗ 6  •  ЗНАКОМСТВО")
        badge.setObjectName("StepBadge")
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel("Как ты хочешь меня называть?")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Это имя будет отображаться в окне чата, а также использоваться для голосового отклика по имени."
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 14)
        c_lay.setSpacing(8)

        lbl = QLabel("Имя помощницы")
        lbl.setObjectName("Section")
        c_lay.addWidget(lbl)

        self.name_input = QLineEdit(get_assistant_name())
        self.name_input.setPlaceholderText("Например: Аура")
        self.name_input.setMaxLength(30)
        c_lay.addWidget(self.name_input)

        hint = QLabel("Позже имя и тег всегда можно поменять в Общих настройках или попросить меня в чате.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        c_lay.addWidget(hint)
        lay.addWidget(card)

        tag_card = QFrame()
        tag_card.setObjectName("Card")
        tc_lay = QVBoxLayout(tag_card)
        tc_lay.setContentsMargins(16, 12, 16, 12)
        tc_lay.setSpacing(7)

        t_lbl = QLabel("Общий тег (над окном ответа и в Telegram)")
        t_lbl.setObjectName("Section")
        tc_lay.addWidget(t_lbl)

        self.tag_preset_cb = PinkComboBox(self)
        cur_tag = get_aura_tag()
        for st in AURA_TAG_STYLES:
            self.tag_preset_cb.addItem(st, st)
        self.tag_preset_cb.currentIndexChanged.connect(
            lambda _i: self.tag_input.setText(str(self.tag_preset_cb.currentData() or ""))
        )
        tc_lay.addWidget(self.tag_preset_cb)

        self.tag_input = QLineEdit(cur_tag)
        self.tag_input.setPlaceholderText("Например: ~-~「Aura」-~-")
        self.tag_input.setMaxLength(40)
        tc_lay.addWidget(self.tag_input)

        t_hint = QLabel("Один и тот же тег отображается над баблом Ауры и может использоваться как подпись в Telegram.")
        t_hint.setObjectName("Hint")
        t_hint.setWordWrap(True)
        tc_lay.addWidget(t_hint)

        tgp_row = QHBoxLayout()
        tgp_lbl = QLabel("Подписывать сообщения в Telegram этим тегом")
        tgp_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.wiz_tg_prefix_switch = MacToggleSwitch(checked=bool(load_settings().get("tg_prefix", False)))
        tgp_row.addWidget(tgp_lbl, stretch=1)
        tgp_row.addWidget(self.wiz_tg_prefix_switch)
        tc_lay.addLayout(tgp_row)
        lay.addWidget(tag_card)

        lay.addStretch()

        nav = QHBoxLayout()
        back_btn = QPushButton("← Назад")
        back_btn.setObjectName("MacSecondary")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._go_to_step(1))
        nav.addWidget(back_btn)
        nav.addStretch()
        next_btn = QPushButton("Далее →")
        next_btn.setObjectName("MacPrimary")
        next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        next_btn.clicked.connect(lambda: self._go_to_step(3))
        nav.addWidget(next_btn)
        lay.addLayout(nav)
        return page

    # --- Шаг 2: Права управления (smug.png на фоне) ---

    def _build_access_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 4 ИЗ 6  •  БЕЗОПАСНОСТЬ")
        badge.setObjectName("StepBadge")
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel("Кто может мной управлять?")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Если я общаюсь с твоими друзьями в Telegram, реши, должна ли я выполнять команды от других людей."
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        cur_mode = get_access_mode()
        self._access_group = QButtonGroup(self)
        self._access_group.setExclusive(True)

        # Карточка: Только хозяин
        owner_card = QFrame()
        owner_card.setObjectName("ChoiceCard")
        o_lay = QVBoxLayout(owner_card)
        o_lay.setContentsMargins(16, 12, 16, 12)
        o_lay.setSpacing(4)
        self.rb_owner_only = QRadioButton("Только я (хозяин) — рекомендуется")
        self.rb_owner_only.setChecked(cur_mode == "owner_only")
        self._access_group.addButton(self.rb_owner_only)
        o_lay.addWidget(self.rb_owner_only)
        o_desc = QLabel(
            "Я не буду вестись на //выкл, //стоп, //статистика и системные команды от других людей — "
            "буду просто общаться с ними и слушаться только тебя."
        )
        o_desc.setObjectName("Hint")
        o_desc.setWordWrap(True)
        o_lay.addWidget(o_desc)
        lay.addWidget(owner_card)

        # Карточка: Все собеседники
        all_card = QFrame()
        all_card.setObjectName("ChoiceCard")
        e_lay = QVBoxLayout(all_card)
        e_lay.setContentsMargins(16, 12, 16, 12)
        e_lay.setSpacing(4)
        self.rb_everyone = QRadioButton("Все, кто со мной общается")
        self.rb_everyone.setChecked(cur_mode == "everyone")
        self._access_group.addButton(self.rb_everyone)
        e_lay.addWidget(self.rb_everyone)
        e_desc = QLabel(
            "Выполняю безопасные просьбы собеседников, но всё равно никогда не выдаю пароли, "
            "не выключаю ПК/программу и не трогаю твои настройки."
        )
        e_desc.setObjectName("Hint")
        e_desc.setWordWrap(True)
        e_lay.addWidget(e_desc)
        lay.addWidget(all_card)

        # Ник хозяина (опционально)
        nick_card = QFrame()
        nick_card.setObjectName("Card")
        nk_lay = QVBoxLayout(nick_card)
        nk_lay.setContentsMargins(16, 10, 16, 10)
        nk_lay.setSpacing(5)
        nk_lbl = QLabel("Твоё имя/ник в групповых чатах Telegram (необязательно)")
        nk_lbl.setObjectName("Hint")
        nk_lay.addWidget(nk_lbl)
        self.owner_nick_input = QLineEdit(str(load_settings().get("owner_tg_name", "")))
        self.owner_nick_input.setPlaceholderText("Оставь пустым — твои исходящие сообщения определяются сами")
        nk_lay.addWidget(self.owner_nick_input)
        lay.addWidget(nick_card)

        lay.addStretch()

        nav = QHBoxLayout()
        back_btn = QPushButton("← Назад")
        back_btn.setObjectName("MacSecondary")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._go_to_step(2))
        nav.addWidget(back_btn)
        nav.addStretch()
        next_btn = QPushButton("Далее →")
        next_btn.setObjectName("MacPrimary")
        next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        next_btn.clicked.connect(lambda: self._go_to_step(4))
        nav.addWidget(next_btn)
        lay.addLayout(nav)
        return page

    # --- Шаг 3: Проверка программ на ПК (search.png на фоне) ---

    def _build_pc_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        badge = QLabel("ШАГ 5 ИЗ 6  •  ИНСТРУМЕНТЫ ПК")
        badge.setObjectName("StepBadge")
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel("Программы на этом ПК")
        title.setObjectName("Title")
        lay.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 4, 0)
        body.setSpacing(10)

        pc_card = QFrame()
        pc_card.setObjectName("Card")
        p_lay = QVBoxLayout(pc_card)
        p_lay.setContentsMargins(14, 12, 14, 12)
        p_lay.setSpacing(7)

        p_head = QHBoxLayout()
        p_title = QLabel("Автопроверка системы")
        p_title.setObjectName("Section")
        rescan_btn = QPushButton("Проверить заново")
        rescan_btn.setObjectName("MacSecondary")
        rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rescan_btn.setStyleSheet("padding: 4px 10px; font-size: 11px; border-radius: 8px;")
        rescan_btn.clicked.connect(self._rescan_pc)

        deps_btn = QPushButton("Установить недостающие библиотеки")
        deps_btn.setObjectName("MacPrimary")
        deps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        deps_btn.setStyleSheet("padding: 4px 10px; font-size: 11px; border-radius: 8px;")
        deps_btn.clicked.connect(self._install_missing_python_deps)
        p_head.addWidget(p_title)
        p_head.addStretch()
        p_head.addWidget(deps_btn)
        p_head.addWidget(rescan_btn)
        p_lay.addLayout(p_head)

        detected = detect_pc_capabilities()
        current_tools = get_pc_tools()
        items = list(PC_TOOL_LABELS.items())
        for idx, (tool_id, label) in enumerate(items):
            row = QHBoxLayout()
            row.setSpacing(8)

            found = bool(detected.get(tool_id, False))

            info_btn = QPushButton("i")
            info_btn.setFixedSize(20, 20)
            info_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            info_btn.setToolTip("Как установить этот компонент")
            info_btn.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(255, 111, 168, 55);
                    color: #FFB3D4;
                    border: 1px solid #FF8EC0;
                    border-radius: 10px;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #FF6FA8;
                    color: #FFFFFF;
                }
                """
            )
            info_btn.clicked.connect(lambda _c, tid=tool_id: self._show_tool_info(tid))
            info_btn.setVisible(not found)
            if not hasattr(self, "_tool_info_btns"):
                self._tool_info_btns: dict[str, QPushButton] = {}
                self._tool_install_btns: dict[str, QPushButton] = {}
            self._tool_info_btns[tool_id] = info_btn
            row.addWidget(info_btn)

            lbl = QLabel(label)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 11.5px; color: #F5F5F7;")
            row.addWidget(lbl, stretch=1)

            inst_btn = QPushButton("Установить")
            inst_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            inst_btn.setStyleSheet(
                """
                QPushButton {
                    background-color: #FF6FA8;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 7px;
                    padding: 2px 9px;
                    font-size: 10.5px;
                    font-weight: 700;
                }
                QPushButton:hover { background-color: #FF88B8; }
                """
            )
            inst_btn.clicked.connect(lambda _c, tid=tool_id: self._install_tool(tid))
            inst_btn.setVisible(not found)
            self._tool_install_btns[tool_id] = inst_btn
            row.addWidget(inst_btn)

            badge_lbl = QLabel("найдено" if found else "нет")
            badge_lbl.setObjectName("BadgeOk" if found else "BadgeNo")
            self._tool_badges[tool_id] = badge_lbl
            row.addWidget(badge_lbl)

            checked = bool(current_tools.get(tool_id, found)) if self._is_reconfigure else found
            sw = MacToggleSwitch(checked=checked)
            self._tool_switches[tool_id] = sw
            row.addWidget(sw)

            p_lay.addLayout(row)
            if idx < len(items) - 1:
                div = QFrame()
                div.setObjectName("Divider")
                p_lay.addWidget(div)

        body.addWidget(pc_card)
        body.addStretch()
        scroll.setWidget(content)
        lay.addWidget(scroll, stretch=1)

        nav = QHBoxLayout()
        if self._is_reconfigure:
            cancel_btn = QPushButton("Отмена")
            cancel_btn.setObjectName("MacSecondary")
            cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cancel_btn.clicked.connect(self.reject)
            nav.addWidget(cancel_btn)
            nav.addStretch()
            save_btn = QPushButton("Сохранить")
            save_btn.setObjectName("MacPrimary")
            save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            save_btn.clicked.connect(self._on_manual_save)
            nav.addWidget(save_btn)
        else:
            back_btn = QPushButton("← Назад")
            back_btn.setObjectName("MacSecondary")
            back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            back_btn.clicked.connect(lambda: self._go_to_step(3))
            nav.addWidget(back_btn)
            nav.addStretch()
            next_btn = QPushButton("Далее →")
            next_btn.setObjectName("MacPrimary")
            next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            next_btn.clicked.connect(lambda: self._go_to_step(5))
            nav.addWidget(next_btn)
        lay.addLayout(nav)
        return page

    # --- Шаг 4: Финал (love.png на фоне) ---

    def _build_finish_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 6 ИЗ 6  •  ГОТОВО ♡")
        badge.setObjectName("StepBadge")
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel("Всё готово к запуску!")
        title.setObjectName("Title")
        lay.addWidget(title)

        summary_card = QFrame()
        summary_card.setObjectName("Card")
        s_lay = QVBoxLayout(summary_card)
        s_lay.setContentsMargins(16, 14, 16, 14)
        s_lay.setSpacing(6)
        s_hdr = QLabel("Твои настройки")
        s_hdr.setObjectName("Section")
        s_lay.addWidget(s_hdr)
        self._summary_lbl = QLabel("")
        self._summary_lbl.setObjectName("Hint")
        self._summary_lbl.setWordWrap(True)
        s_lay.addWidget(self._summary_lbl)
        lay.addWidget(summary_card)

        guide_card = QFrame()
        guide_card.setObjectName("Card")
        g_lay = QHBoxLayout(guide_card)
        g_lay.setContentsMargins(16, 12, 16, 12)
        g_lbl = QLabel("Открыть пошаговую инструкцию после запуска")
        g_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.manual_guide_switch = MacToggleSwitch(checked=True)
        g_lay.addWidget(g_lbl, stretch=1)
        g_lay.addWidget(self.manual_guide_switch)
        lay.addWidget(guide_card)

        desk_card = QFrame()
        desk_card.setObjectName("Card")
        d_lay = QHBoxLayout(desk_card)
        d_lay.setContentsMargins(16, 12, 16, 12)
        d_lbl = QLabel("Создать ярлык AURA на Рабочем столе (Windows / Linux)")
        d_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.desktop_shortcut_switch = MacToggleSwitch(checked=True)
        d_lay.addWidget(d_lbl, stretch=1)
        d_lay.addWidget(self.desktop_shortcut_switch)
        lay.addWidget(desk_card)

        sak_card = QFrame()
        sak_card.setObjectName("Card")
        sk_lay = QHBoxLayout(sak_card)
        sk_lay.setContentsMargins(16, 12, 16, 12)
        sk_lbl = QLabel("Включить лепестки сакуры с ветром под окном Ауры")
        sk_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.sakura_switch = MacToggleSwitch(checked=bool(load_settings().get("sakura_petals_enabled", True)))
        sk_lay.addWidget(sk_lbl, stretch=1)
        sk_lay.addWidget(self.sakura_switch)
        lay.addWidget(sak_card)

        obs_card = QFrame()
        obs_card.setObjectName("Card")
        ob_outer = QVBoxLayout(obs_card)
        ob_outer.setContentsMargins(16, 12, 16, 12)
        ob_outer.setSpacing(8)
        ob_row = QHBoxLayout()
        ob_lbl = QLabel("Ты пользуешься Obsidian? (подключить модуль заметок)")
        ob_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.obsidian_switch = MacToggleSwitch(checked=is_module_enabled("obsidian_sync"))
        ob_row.addWidget(ob_lbl, stretch=1)
        ob_row.addWidget(self.obsidian_switch)
        ob_outer.addLayout(ob_row)

        self._wiz_obs_box = CollapsibleSubBlock(expanded=self.obsidian_switch.isChecked(), parent=self)
        ov_row = QHBoxLayout()
        ov_row.setSpacing(6)
        obs_cfg = get_obsidian_config()
        self.wiz_obs_vault = QLineEdit(obs_cfg.get("vault_path", ""))
        self.wiz_obs_vault.setPlaceholderText("Путь к папке Obsidian Vault (можно указать позже)")
        pick_ob = QPushButton("Выбрать…")
        pick_ob.setObjectName("MacSecondary")
        pick_ob.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_ob.clicked.connect(self._pick_wizard_obsidian_vault)
        ov_row.addWidget(self.wiz_obs_vault, stretch=1)
        ov_row.addWidget(pick_ob)
        self._wiz_obs_box.content_layout.addLayout(ov_row)
        self.obsidian_switch.toggled.connect(lambda ch: self._wiz_obs_box.set_expanded(bool(ch), animated=True))
        ob_outer.addWidget(self._wiz_obs_box)
        lay.addWidget(obs_card)

        sc_card = QFrame()
        sc_card.setObjectName("Card")
        sc_outer = QVBoxLayout(sc_card)
        sc_outer.setContentsMargins(16, 12, 16, 12)
        sc_outer.setSpacing(8)
        sc_row = QHBoxLayout()
        sc_lbl = QLabel("Ты слушаешь музыку в SoundCloud? (подключить профиль)")
        sc_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self.wiz_sc_switch = MacToggleSwitch(checked=is_module_enabled("soundcloud"))
        sc_row.addWidget(sc_lbl, stretch=1)
        sc_row.addWidget(self.wiz_sc_switch)
        sc_outer.addLayout(sc_row)

        self._wiz_sc_box = CollapsibleSubBlock(expanded=self.wiz_sc_switch.isChecked(), parent=self)
        self.wiz_sc_profile = QLineEdit(str(load_settings().get("sc_username", "") or ""))
        self.wiz_sc_profile.setPlaceholderText("Ссылка на профиль SoundCloud (https://soundcloud.com/твой_ник) или просто ник")
        self._wiz_sc_box.content_layout.addWidget(self.wiz_sc_profile)
        sc_hint = QLabel("Аура сразу увидит твои лайки и плейлисты! Также позже можно войти через Chromium в Настройках → SoundCloud.")
        sc_hint.setObjectName("Hint")
        sc_hint.setWordWrap(True)
        self._wiz_sc_box.content_layout.addWidget(sc_hint)
        self.wiz_sc_switch.toggled.connect(lambda ch: self._wiz_sc_box.set_expanded(bool(ch), animated=True))
        sc_outer.addWidget(self._wiz_sc_box)
        lay.addWidget(sc_card)

        lay.addStretch()

        nav = QHBoxLayout()
        back_btn = QPushButton("← Назад")
        back_btn.setObjectName("MacSecondary")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._go_to_step(4))
        nav.addWidget(back_btn)
        nav.addStretch()

        launch_btn = QPushButton(f"Запустить AURA {APP_VERSION} ♡")
        launch_btn.setObjectName("MacPrimary")
        launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        launch_btn.clicked.connect(self._on_manual_save)
        nav.addWidget(launch_btn)
        lay.addLayout(nav)
        return page

    def _pick_wizard_obsidian_vault(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Выбери папку Obsidian Vault")
        if d:
            self.wiz_obs_vault.setText(d)

    def _refresh_summary(self) -> None:
        name = self.name_input.text().strip() or get_assistant_name()
        access_txt = "Только хозяин" if self.rb_owner_only.isChecked() else "Все собеседники"
        enabled_tools = sum(1 for sw in self._tool_switches.values() if sw.isChecked())
        self._summary_lbl.setText(
            f"• Имя помощницы: {name}\n"
            f"• Кто может управлять: {access_txt}\n"
            f"• Активных инструментов ПК: {enabled_tools} из {len(self._tool_switches)}\n"
            "• Дополнительные модули (Свадьба, Google AI-поиск, свои через +) всегда доступны в ПКМ → Настройки → Модули."
        )

    def _show_tool_info(self, tool_id: str) -> None:
        info = _TOOL_INSTALL_INFO.get(tool_id, {"title": tool_id, "manual": "Установи вручную."})
        QMessageBox.information(
            self,
            f"Установка — {info['title']}",
            f"{info['manual']}\n\nЛибо нажми кнопку «Установить» рядом с компонентом для автоматической установки.",
        )

    def _install_tool(self, tool_id: str) -> None:
        dlg = ToolInstallerDialog(tool_id, self)
        dlg.exec()
        self._rescan_pc()


    def _install_missing_python_deps(self) -> None:
        import importlib.util
        needed = [
            ("patchright", "patchright"),
            ("yt_dlp", "yt-dlp"),
            ("psutil", "psutil"),
            ("pyautogui", "pyautogui"),
            ("speech_recognition", "SpeechRecognition"),
        ]
        if sys.platform != "win32":
            needed.append(("pynput", "pynput"))
        missing = [pip_name for mod_name, pip_name in needed if importlib.util.find_spec(mod_name) is None]
        if not missing:
            QMessageBox.information(self, "Библиотеки Python", "Все основные библиотеки уже установлены!")
            return
        cmd = [sys.executable, "-m", "pip", "install", "-U", *missing]
        self.progress_bar.set_target_progress(0.92, burst=True)
        kwargs = {"capture_output": True, "text": True, "check": False}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(cmd, **kwargs)
        self._rescan_pc()
        if res.returncode == 0:
            QMessageBox.information(self, "Готово", f"Установлены библиотеки: {', '.join(missing)}")
        else:
            QMessageBox.warning(self, "Ошибка установки", (res.stderr or res.stdout or "Ошибка pip")[-260:])

    def _rescan_pc(self) -> None:
        detected = detect_pc_capabilities()
        for tool_id, sw in self._tool_switches.items():
            found = bool(detected.get(tool_id, False))
            sw.setChecked(found)
            badge = self._tool_badges.get(tool_id)
            if badge:
                badge.setText("найдено" if found else "нет")
                badge.setObjectName("BadgeOk" if found else "BadgeNo")
                badge.style().unpolish(badge)
                badge.style().polish(badge)
            if hasattr(self, "_tool_info_btns") and tool_id in self._tool_info_btns:
                self._tool_info_btns[tool_id].setVisible(not found)
            if hasattr(self, "_tool_install_btns") and tool_id in self._tool_install_btns:
                self._tool_install_btns[tool_id].setVisible(not found)

    def _on_auto_setup(self) -> None:
        self._rescan_pc()
        self.rb_eng_ds.setChecked(True)
        self.rb_voice_local.setChecked(True)
        self.rb_owner_only.setChecked(True)
        self.progress_bar._anim.setDuration(750)
        self._go_to_step(5, burst=True)
        QTimer.singleShot(800, lambda: self.progress_bar._anim.setDuration(420))

    def _on_manual_save(self) -> None:
        set_assistant_name(self.name_input.text())
        if self.rb_eng_local.isChecked():
            set_base_module("local_llm")
        elif self.rb_eng_api.isChecked():
            set_base_module("api_llm")
        else:
            set_base_module("deepseek_web")

        if hasattr(self, "tag_input"):
            set_aura_tag(self.tag_input.text())
        if hasattr(self, "rb_voice_voxra") and self.rb_voice_voxra.isChecked():
            voice_mode = "voxra"
        elif self.rb_voice_api.isChecked():
            voice_mode = "api"
        else:
            voice_mode = "local"
        mode = "owner_only" if self.rb_owner_only.isChecked() else "everyone"
        from modules.api_llm import load_custom_api_config, save_custom_api_config
        api_cfg = load_custom_api_config()
        if hasattr(self, "wiz_local_url"):
            api_cfg.local_llm_url = self.wiz_local_url.text().strip()
            api_cfg.local_llm_model = self.wiz_local_model.text().strip()
        if hasattr(self, "wiz_api_url"):
            api_cfg.llm_url = self.wiz_api_url.text().strip()
            api_cfg.llm_model = self.wiz_api_model.text().strip()
            api_cfg.llm_api_key = self.wiz_api_key.text().strip()
        if hasattr(self, "wiz_vapi_url") and voice_mode == "api":
            api_cfg.voice_url = self.wiz_vapi_url.text().strip()
            api_cfg.voice_api_key = self.wiz_vapi_key.text().strip()
            api_cfg.voice_model = self.wiz_vapi_model.text().strip() or "tts-1"
            api_cfg.voice_name = self.wiz_vapi_name.text().strip() or "nova"
        save_custom_api_config(api_cfg)

        extra_upd = {
            "access_mode": mode,
            "voice_engine_mode": voice_mode,
            "voxra_autostart": (voice_mode == "voxra"),
            "owner_tg_name": self.owner_nick_input.text().strip(),
            "tg_prefix": bool(self.wiz_tg_prefix_switch.isChecked()) if hasattr(self, "wiz_tg_prefix_switch") else False,
            "sakura_petals_enabled": bool(self.sakura_switch.isChecked()) if hasattr(self, "sakura_switch") else False,
        }
        if hasattr(self, "wiz_voxra_dir") and self.wiz_voxra_dir.text().strip():
            extra_upd["voxra_dir"] = self.wiz_voxra_dir.text().strip()
        if hasattr(self, "wiz_sc_switch"):
            sc_on = bool(self.wiz_sc_switch.isChecked())
            set_module_enabled("soundcloud", sc_on)
            if sc_on and hasattr(self, "wiz_sc_profile") and self.wiz_sc_profile.text().strip():
                extra_upd["sc_username"] = self.wiz_sc_profile.text().strip()
        if not self._is_reconfigure:
            # После мастера браузер показывается ОДИН раз для входа, затем сам переключится в скрытый режим
            extra_upd["show_browser"] = True
            extra_upd["browser_first_login_done"] = False
        update_settings(**extra_upd)

        if voice_mode == "voxra":
            from pathlib import Path as _P
            raw_vd = self.wiz_voxra_dir.text().strip() if hasattr(self, "wiz_voxra_dir") else ""
            vdir = _P(raw_vd).expanduser() if raw_vd else detect_voxra_dir()
            if vdir:
                sync_voxra_api_settings(vdir, set_mode_voxra=True)

        if hasattr(self, "obsidian_switch"):
            obs_on = bool(self.obsidian_switch.isChecked())
            set_module_enabled("obsidian_sync", obs_on)
            if obs_on and hasattr(self, "wiz_obs_vault") and self.wiz_obs_vault.text().strip():
                save_obsidian_config(vault_path=self.wiz_obs_vault.text().strip())
        tools = {tid: sw.isChecked() for tid, sw in self._tool_switches.items()}
        set_pc_tools(tools)
        mark_setup_completed()
        if not self._is_reconfigure and hasattr(self, "desktop_shortcut_switch") and self.desktop_shortcut_switch.isChecked():
            try:
                from modules.desktop_shortcut import create_desktop_shortcut
                create_desktop_shortcut()
            except Exception as e:
                print(f"[SetupWizard] Ошибка создания ярлыка: {e}")
        self.wants_guide = False if self._is_reconfigure else self.manual_guide_switch.isChecked()
        self.accept()
