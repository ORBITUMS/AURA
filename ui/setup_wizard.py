"""Окно первого запуска в стиле macOS: Авто / Вручную, автопроверка ПК, имя и титры Apex • Nightshot."""

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    pyqtProperty,
)
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import CREDITS_COMPANIES
from core.module_manager import (
    PC_TOOL_LABELS,
    detect_pc_capabilities,
    get_assistant_name,
    get_pc_tools,
    mark_setup_completed,
    set_assistant_name,
    set_pc_tools,
)

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_MAC_DIALOG_STYLE = f"""
QDialog {{
    background-color: #1C1C1E;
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
    color: #AEAEB2;
}}
QLabel#Section {{
    font-size: 13px;
    font-weight: 600;
    color: #F5F5F7;
}}
QLabel#Hint {{
    font-size: 11px;
    color: #8E8E93;
}}
QLabel#BadgeOk {{
    background-color: rgba(48, 209, 88, 34);
    color: #30D158;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#BadgeNo {{
    background-color: rgba(255, 255, 255, 16);
    color: #8E8E93;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 11px;
}}
QLabel#Recommend {{
    color: #64D2FF;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#Credits {{
    font-size: 11px;
    color: #636366;
    letter-spacing: 0.7px;
}}
QFrame#Card {{
    background-color: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 14px;
}}
QFrame#ChoiceCard {{
    background-color: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 14px;
}}
QFrame#ChoiceCard:hover {{
    background-color: #343438;
    border: 1px solid rgba(10, 132, 255, 140);
}}
QFrame#Divider {{
    background-color: rgba(255, 255, 255, 16);
    max-height: 1px;
    min-height: 1px;
}}
QLineEdit {{
    background-color: #1C1C1E;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 34);
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
}}
QLineEdit:focus {{
    border: 1.5px solid #0A84FF;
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
    background-color: #0A84FF;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#MacPrimary:hover {{
    background-color: #2894FF;
}}
QPushButton#MacPrimary:pressed {{
    background-color: #006CE0;
}}
QPushButton#MacSecondary {{
    background-color: #3A3A3C;
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#MacSecondary:hover {{
    background-color: #48484A;
}}
QPushButton#MacSecondary:pressed {{
    background-color: #2C2C2E;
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

        # Фон дорожки (плавный переход серого -> macOS green #30D158)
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

        # Белый круглый бегунок
        margin = 2.5
        knob_d = h - margin * 2.0
        knob_x = margin + t * (w - knob_d - margin * 2.0)
        p.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor("#AEAEB2"))
        p.drawEllipse(QRectF(knob_x, margin, knob_d, knob_d))
        p.end()


class SetupWizard(QDialog):
    """
    Стартовое окно настройки (без выбора модулей — модули выбираются в Настройках):
    - Страница 0 (Приветствие при первом запуске): выбор «Настроить вручную» или «Настроить автоматически».
    - Страница 1 (Настройка ПК и имени): имя помощницы + автоопределённые программы с macOS-тумблерами.
    """

    def __init__(self, parent=None, is_reconfigure: bool = False):
        super().__init__(parent)
        self._is_reconfigure = is_reconfigure
        self.wants_guide = not is_reconfigure
        self._tool_switches: dict[str, MacToggleSwitch] = {}
        self._tool_badges: dict[str, QLabel] = {}

        self.setWindowTitle("AURA 5.0 — Настройка ПК")
        self.setMinimumSize(520, 540)
        self.resize(540, 580)
        self.setStyleSheet(_MAC_DIALOG_STYLE)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 16)
        root.setSpacing(12)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome_page())
        self.stack.addWidget(self._build_manual_page())
        root.addWidget(self.stack, stretch=1)

        # Если открыли из настроек повторно — сразу показываем страницу ручной настройки ПК
        if self._is_reconfigure:
            self.stack.setCurrentIndex(1)

        # Титры компаний внизу
        credits_text = "  •  ".join(CREDITS_COMPANIES)
        credits_lbl = QLabel(f"Powered by {credits_text}")
        credits_lbl.setObjectName("Credits")
        credits_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(credits_lbl)

    # --- Страница 0: Приветственное окно (Авто / Вручную) ---

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        title = QLabel("Добро пожаловать в AURA 5.0")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Перед запуском программа проверит, какие инструменты установлены на этом ПК, "
            "чтобы помощнице давались только рабочие команды. "
            "Отдельные модули ты сможешь подключать в любой момент в меню настроек."
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        lay.addSpacing(4)

        # Карточка 1: Вручную (рекомендуется для новичков)
        manual_card = QFrame()
        manual_card.setObjectName("ChoiceCard")
        m_lay = QVBoxLayout(manual_card)
        m_lay.setContentsMargins(16, 14, 16, 14)
        m_lay.setSpacing(6)

        m_head = QHBoxLayout()
        m_title = QLabel("Настроить вручную")
        m_title.setObjectName("Section")
        m_rec = QLabel("(для новичков рекомендуется вручную)")
        m_rec.setObjectName("Recommend")
        m_head.addWidget(m_title)
        m_head.addSpacing(6)
        m_head.addWidget(m_rec)
        m_head.addStretch()
        m_lay.addLayout(m_head)

        m_desc = QLabel(
            "Программа просканирует ПК и расставит переключатели сама, а ты сможешь "
            "проверить каждый пункт, задать имя помощницы и открыть пошаговую инструкцию."
        )
        m_desc.setObjectName("Hint")
        m_desc.setWordWrap(True)
        m_lay.addWidget(m_desc)

        m_btn_row = QHBoxLayout()
        m_btn_row.addStretch()
        manual_btn = QPushButton("Выбрать вручную")
        manual_btn.setObjectName("MacPrimary")
        manual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        manual_btn.clicked.connect(lambda: self.stack.setCurrentIndex(1))
        m_btn_row.addWidget(manual_btn)
        m_lay.addLayout(m_btn_row)
        lay.addWidget(manual_card)

        # Карточка 2: Автоматически
        auto_card = QFrame()
        auto_card.setObjectName("ChoiceCard")
        a_lay = QVBoxLayout(auto_card)
        a_lay.setContentsMargins(16, 14, 16, 14)
        a_lay.setSpacing(6)

        a_title = QLabel("Настроить автоматически")
        a_title.setObjectName("Section")
        a_lay.addWidget(a_title)

        a_desc = QLabel(
            "Мгновенная автопроверка системы: AURA сама определит установленные программы "
            "(VS Code, FFmpeg, MPV, yt-dlp, микрофон, pyautogui), сохранит конфигурацию и сразу запустится."
        )
        a_desc.setObjectName("Hint")
        a_desc.setWordWrap(True)
        a_lay.addWidget(a_desc)

        a_btn_row = QHBoxLayout()
        a_btn_row.addStretch()
        auto_btn = QPushButton("Проверить и запустить")
        auto_btn.setObjectName("MacSecondary")
        auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        auto_btn.clicked.connect(self._on_auto_setup)
        a_btn_row.addWidget(auto_btn)
        a_lay.addLayout(a_btn_row)
        lay.addWidget(auto_card)

        # Переключатель «Открыть пошаговую инструкцию после запуска»
        guide_card = QFrame()
        guide_card.setObjectName("Card")
        g_lay = QHBoxLayout(guide_card)
        g_lay.setContentsMargins(16, 10, 16, 10)
        g_lbl = QLabel("Открыть пошаговую инструкцию сразу после настройки")
        g_lbl.setStyleSheet("font-size: 12px; color: #E5E5EA;")
        self.welcome_guide_switch = MacToggleSwitch(checked=True)
        g_lay.addWidget(g_lbl, stretch=1)
        g_lay.addWidget(self.welcome_guide_switch)
        lay.addWidget(guide_card)

        lay.addStretch()

        bottom = QHBoxLayout()
        exit_btn = QPushButton("Выход")
        exit_btn.setObjectName("MacSecondary")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        bottom.addWidget(exit_btn)
        bottom.addStretch()
        lay.addLayout(bottom)

        return page

    # --- Страница 1: Ручная проверка ПК и имени ---

    def _build_manual_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        title = QLabel("Настройка ПК и имени")
        title.setObjectName("Title")
        lay.addWidget(title)

        sub = QLabel(
            "Переключатели выставлены автоматически по результатам проверки этого ПК. "
            "Модули (Telegram, Второй мозг, голос и др.) включаются в ПКМ → Настройки → Модули."
        )
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(12)

        # 1. Имя помощницы
        name_card = QFrame()
        name_card.setObjectName("Card")
        n_lay = QVBoxLayout(name_card)
        n_lay.setContentsMargins(16, 12, 16, 12)
        n_lay.setSpacing(6)
        n_title = QLabel("Имя помощницы")
        n_title.setObjectName("Section")
        n_lay.addWidget(n_title)
        self.name_input = QLineEdit(get_assistant_name())
        self.name_input.setPlaceholderText("Например: Аура")
        self.name_input.setMaxLength(30)
        n_lay.addWidget(self.name_input)
        body.addWidget(name_card)

        # 2. Программы на ПК (с macOS-тумблерами и бейджами)
        pc_card = QFrame()
        pc_card.setObjectName("Card")
        p_lay = QVBoxLayout(pc_card)
        p_lay.setContentsMargins(16, 12, 16, 12)
        p_lay.setSpacing(8)

        p_head = QHBoxLayout()
        p_title = QLabel("Доступные программы на этом ПК")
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
            row.setSpacing(10)

            lbl = QLabel(label)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 12px; color: #F5F5F7;")
            row.addWidget(lbl, stretch=1)

            found = bool(detected.get(tool_id, False))
            badge = QLabel("найдено" if found else "нет")
            badge.setObjectName("BadgeOk" if found else "BadgeNo")
            self._tool_badges[tool_id] = badge
            row.addWidget(badge)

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

        if not self._is_reconfigure:
            guide_card = QFrame()
            guide_card.setObjectName("Card")
            g_lay = QHBoxLayout(guide_card)
            g_lay.setContentsMargins(16, 10, 16, 10)
            g_lbl = QLabel("Открыть пошаговую инструкцию после запуска")
            g_lbl.setStyleSheet("font-size: 12px; color: #E5E5EA;")
            self.manual_guide_switch = MacToggleSwitch(checked=True)
            g_lay.addWidget(g_lbl, stretch=1)
            g_lay.addWidget(self.manual_guide_switch)
            body.addWidget(guide_card)
        else:
            self.manual_guide_switch = None

        body.addStretch()
        scroll.setWidget(content)
        lay.addWidget(scroll, stretch=1)

        # Нижние кнопки
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        if not self._is_reconfigure:
            back_btn = QPushButton("Назад")
            back_btn.setObjectName("MacSecondary")
            back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            back_btn.clicked.connect(lambda: self.stack.setCurrentIndex(0))
            btn_row.addWidget(back_btn)
        else:
            cancel_btn = QPushButton("Отмена")
            cancel_btn.setObjectName("MacSecondary")
            cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cancel_btn.clicked.connect(self.reject)
            btn_row.addWidget(cancel_btn)

        btn_row.addStretch()

        save_btn = QPushButton("Сохранить" if self._is_reconfigure else "Готово и запустить")
        save_btn.setObjectName("MacPrimary")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_manual_save)
        btn_row.addWidget(save_btn)
        lay.addLayout(btn_row)

        return page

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
        detected = detect_pc_capabilities()
        set_pc_tools(detected)
        mark_setup_completed()
        self.wants_guide = self.welcome_guide_switch.isChecked()
        self.accept()

    def _on_manual_save(self) -> None:
        set_assistant_name(self.name_input.text())
        tools = {tid: sw.isChecked() for tid, sw in self._tool_switches.items()}
        set_pc_tools(tools)
        mark_setup_completed()
        if self.manual_guide_switch is not None:
            self.wants_guide = self.manual_guide_switch.isChecked()
        else:
            self.wants_guide = False
        self.accept()
