"""Окно первого запуска AURA 5.6: опросник со спрайтом на фоне, правами доступа и розовой шкалой с частицами."""

import math
import random

from PyQt6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
)
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION, CREDITS_COMPANIES, SPRITES_DIR
from core.module_manager import (
    PC_TOOL_LABELS,
    detect_pc_capabilities,
    get_assistant_name,
    get_pc_tools,
    mark_setup_completed,
    set_assistant_name,
    set_pc_tools,
)
from core.settings import get_access_mode, load_settings, update_settings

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
    background-color: rgba(48, 209, 88, 38);
    color: #30D158;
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
    background-color: rgba(58, 58, 64, 232);
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#MacSecondary:hover {{
    background-color: rgba(74, 74, 82, 242);
}}
QPushButton#MacSecondary:pressed {{
    background-color: rgba(44, 44, 48, 242);
}}
"""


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
            cr = int(58 + (48 - 58) * t)
            cg = int(58 + (209 - 58) * t)
            cb = int(60 + (88 - 60) * t)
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
        self.setFixedHeight(28)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._progress = 0.08
        self._particles: list[dict[str, float]] = []

        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(33)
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
        w = max(40, self.width())
        bar_y = self.height() - 8.0
        tip_x = max(8.0, w * self._progress)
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

        w = float(self.width())
        h = float(self.height())
        bar_h = 8.0
        bar_y = h - bar_h - 2.0
        radius = bar_h / 2.0

        # Фон дорожки
        track = QPainterPath()
        track.addRoundedRect(QRectF(0.0, bar_y, w, bar_h), radius, radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawPath(track)

        # Заполненная розовая полоса
        fill_w = max(bar_h, w * self._progress)
        grad = QLinearGradient(0.0, bar_y, fill_w, bar_y)
        grad.setColorAt(0.0, QColor("#FF5C9E"))
        grad.setColorAt(0.65, QColor("#FF8EC0"))
        grad.setColorAt(1.0, QColor("#FFD1E6"))

        fill_path = QPainterPath()
        fill_path.addRoundedRect(QRectF(0.0, bar_y, fill_w, bar_h), radius, radius)
        p.setBrush(grad)
        p.drawPath(fill_path)

        # Мягкое свечение на кончике шкалы
        tip_center = QPointF(fill_w - 2.0, bar_y + bar_h / 2.0)
        glow = QRadialGradient(tip_center, 14.0)
        glow.setColorAt(0.0, QColor(255, 200, 228, 175))
        glow.setColorAt(1.0, QColor(255, 110, 170, 0))
        p.setBrush(glow)
        p.drawEllipse(tip_center, 14.0, 10.0)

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


class SetupWizard(QDialog):
    """
    Обновлённое приветственное окно AURA 5.6:
    - Спрайт персонажа на заднем фоне (меняется с плавным переходом на каждом шаге, на старте — neko.png).
    - Пошаговый опросник: приветствие -> имя -> права управления -> проверка ПК -> финал.
    - Розовая шкала прогресса снизу с частицами.
    """

    _STEP_SPRITES = (
        "neko",      # 0: Приветствие (котик)
        "happy",     # 1: Знакомство / имя
        "smug",      # 2: Права управления (только хозяин / все)
        "search",    # 3: Проверка программ на ПК
        "love",      # 4: Готово к запуску
    )
    _STEP_PROGRESS = (0.16, 0.38, 0.62, 0.84, 1.0)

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
        self.setMinimumSize(820, 590)
        self.resize(920, 620)
        self.setStyleSheet(_MAC_DIALOG_STYLE)

        self._load_bg_sprites()
        self._build_ui()

        if self._is_reconfigure:
            self._go_to_step(3, burst=False)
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
            y = h - scaled.height() - 18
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
        left_col.setMaximumWidth(560)
        l_lay = QVBoxLayout(left_col)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.setSpacing(10)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome_page())   # 0
        self.stack.addWidget(self._build_name_page())      # 1
        self.stack.addWidget(self._build_access_page())    # 2
        self.stack.addWidget(self._build_pc_page())        # 3
        self.stack.addWidget(self._build_finish_page())    # 4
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
        if idx == 4:
            self._refresh_summary()

    # --- Шаг 0: Приветствие (neko.png на фоне) ---

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        badge = QLabel(f"ШАГ 1 ИЗ 5  •  AURA {APP_VERSION}")
        badge.setObjectName("StepBadge")
        badge.setFixedHeight(24)
        lay.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        title = QLabel(f"Привет! Я — AURA {APP_VERSION} ♡")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Давай быстро настроим меня под твой ПК: выберем имя, решим, кто сможет отдавать команды "
            "в чатах, и проверим установленные инструменты. Это займёт меньше минуты!"
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        lay.addSpacing(6)

        # Главная карточка: Начать настройку
        start_card = QFrame()
        start_card.setObjectName("ChoiceCard")
        s_lay = QVBoxLayout(start_card)
        s_lay.setContentsMargins(18, 16, 18, 16)
        s_lay.setSpacing(10)

        s_title = QLabel("Персональная настройка")
        s_title.setObjectName("Section")
        s_lay.addWidget(s_title)

        s_desc = QLabel(
            "Проверим программы на ПК, выберем моё имя и настроим защиту от чужих команд "
            "(например, чтобы я не велась на //выкл от друзей в Telegram)."
        )
        s_desc.setObjectName("Hint")
        s_desc.setWordWrap(True)
        s_lay.addWidget(s_desc)

        start_btn = QPushButton("Начать настройку →")
        start_btn.setObjectName("MacPrimary")
        start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        start_btn.setMinimumHeight(40)
        start_btn.clicked.connect(lambda: self._go_to_step(1))
        s_lay.addWidget(start_btn)
        lay.addWidget(start_card)

        lay.addStretch()

        # Нижняя строка: Выход и неприметная серая кнопка «Настроить автоматически»
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        exit_btn = QPushButton("Выход")
        exit_btn.setObjectName("MacSecondary")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        bottom.addWidget(exit_btn)

        bottom.addStretch()

        auto_btn = QPushButton("Настроить автоматически")
        auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        auto_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(52, 52, 58, 170);
                color: #98989D;
                border: 1px solid rgba(255, 255, 255, 16);
                border-radius: 9px;
                padding: 7px 14px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: rgba(68, 68, 76, 210);
                color: #D1D1D6;
            }
            """
        )
        auto_btn.clicked.connect(self._on_auto_setup)
        bottom.addWidget(auto_btn)
        lay.addLayout(bottom)

        return page

    # --- Шаг 1: Имя помощницы (happy.png на фоне) ---

    def _build_name_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 2 ИЗ 5  •  ЗНАКОМСТВО")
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

        hint = QLabel("Позже его всегда можно поменять в настройках или просто попросить меня в чате.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        c_lay.addWidget(hint)
        lay.addWidget(card)

        lay.addStretch()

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

    # --- Шаг 2: Права управления (smug.png на фоне) ---

    def _build_access_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 3 ИЗ 5  •  БЕЗОПАСНОСТЬ")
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

    # --- Шаг 3: Проверка программ на ПК (search.png на фоне) ---

    def _build_pc_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        badge = QLabel("ШАГ 4 ИЗ 5  •  ИНСТРУМЕНТЫ ПК")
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
        p_head.addWidget(p_title)
        p_head.addStretch()
        p_head.addWidget(rescan_btn)
        p_lay.addLayout(p_head)

        detected = detect_pc_capabilities()
        current_tools = get_pc_tools()
        items = list(PC_TOOL_LABELS.items())
        for idx, (tool_id, label) in enumerate(items):
            row = QHBoxLayout()
            row.setSpacing(8)

            lbl = QLabel(label)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 11.5px; color: #F5F5F7;")
            row.addWidget(lbl, stretch=1)

            found = bool(detected.get(tool_id, False))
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

    # --- Шаг 4: Финал (love.png на фоне) ---

    def _build_finish_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        badge = QLabel("ШАГ 5 ИЗ 5  •  ГОТОВО ♡")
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

        lay.addStretch()

        nav = QHBoxLayout()
        back_btn = QPushButton("← Назад")
        back_btn.setObjectName("MacSecondary")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._go_to_step(3))
        nav.addWidget(back_btn)
        nav.addStretch()

        launch_btn = QPushButton(f"Запустить AURA {APP_VERSION} ♡")
        launch_btn.setObjectName("MacPrimary")
        launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        launch_btn.clicked.connect(self._on_manual_save)
        nav.addWidget(launch_btn)
        lay.addLayout(nav)
        return page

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

    def _on_auto_setup(self) -> None:
        self._rescan_pc()
        self.rb_owner_only.setChecked(True)
        # Плавно заполняем розовую шкалу до 100% с частицами и переходим на финальный экран с выбором инструкции
        self.progress_bar._anim.setDuration(750)
        self._go_to_step(4, burst=True)
        QTimer.singleShot(800, lambda: self.progress_bar._anim.setDuration(420))

    def _on_manual_save(self) -> None:
        set_assistant_name(self.name_input.text())
        mode = "owner_only" if self.rb_owner_only.isChecked() else "everyone"
        update_settings(
            access_mode=mode,
            owner_tg_name=self.owner_nick_input.text().strip(),
        )
        tools = {tid: sw.isChecked() for tid, sw in self._tool_switches.items()}
        set_pc_tools(tools)
        mark_setup_completed()
        self.wants_guide = False if self._is_reconfigure else self.manual_guide_switch.isChecked()
        self.accept()
