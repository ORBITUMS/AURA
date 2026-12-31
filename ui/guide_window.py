"""Окно пошаговой инструкции AURA: темы слева в столбик, кнопки Назад/Далее слева, автоподключение модулей."""

from html import escape

from PyQt6.QtGui import QColor
from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION, CREDITS_COMPANIES
from core.module_manager import get_enabled_module_guides
from ui.setup_wizard import PinkHoverNavButton

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_GUIDE_STYLE = f"""
QWidget#GuideRoot {{
    background-color: #1A181E;
    color: #F5F5F7;
    font-family: {_FONT_STACK};
}}
QFrame#Sidebar {{
    background-color: #221D26;
    border-right: 1px solid rgba(255, 255, 255, 18);
}}
QLabel {{
    color: #E5E5EA;
    background: transparent;
}}
QLabel#SideBrand {{
    font-size: 22px;
    font-weight: 700;
    color: #FFFFFF;
    padding: 4px 8px;
}}
QLabel#SideSection {{
    font-size: 12px;
    font-weight: 800;
    color: #FFB3D9;
    background-color: rgba(255, 111, 168, 24);
    border: 1px solid rgba(255, 142, 192, 85);
    border-radius: 7px;
    padding: 5px 10px;
    margin-top: 6px;
    margin-bottom: 3px;
    letter-spacing: 0.8px;
}}
QLabel#TopNotice {{
    background-color: rgba(255, 111, 168, 36);
    border: 1px solid rgba(255, 142, 192, 125);
    border-radius: 10px;
    padding: 9px 14px;
    color: #FFFFFF;
    font-size: 12.5px;
    font-weight: 700;
}}
QLabel#Title {{
    font-size: 38px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#CardTitle {{
    font-size: 15px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#CustomBadge {{
    background-color: rgba(255, 126, 179, 40);
    color: #FF9ECD;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 600;
}}
QLabel#Body {{
    font-size: 13.5px;
    color: #D1D1D6;
    line-height: 1.45;
}}
QLabel#Credits {{
    font-size: 10.5px;
    color: #636366;
}}
QFrame#Card {{
    background-color: #2B2430;
    border: 1px solid rgba(255, 174, 212, 42);
    border-radius: 14px;
}}
QPushButton.NavBtn {{
    background: transparent;
    color: #D1D1D6;
    border: none;
    border-radius: 9px;
    padding: 7px 12px;
    text-align: left;
    font-size: 12.5px;
    font-weight: 500;
}}
QPushButton.NavBtn:hover {{
    background-color: rgba(255, 111, 168, 36);
    color: #FFFFFF;
}}
QPushButton.NavBtn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5C9E, stop:1 #FF85B6);
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#MacPrimary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5C9E, stop:1 #FF85B6);
    color: #FFFFFF;
    border: none;
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton#MacPrimary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF6FA8, stop:1 #FF99C2);
}}
QPushButton#MacSecondary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #D64587, stop:1 #FF6FA8);
    color: #FFFFFF;
    border: 1.5px solid rgba(255, 214, 234, 175);
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 12.5px;
    font-weight: 700;
}}
QPushButton#MacSecondary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #EB5499, stop:1 #FF8CC0);
    border: 1.5px solid #FFFFFF;
    color: #FFFFFF;
}}
QPushButton#MacPrimary:disabled, QPushButton#MacSecondary:disabled {{
    background: rgba(130, 52, 92, 130);
    border: 1px solid rgba(255, 160, 204, 80);
    color: rgba(255, 224, 240, 140);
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
"""


def _make_card(title: str, html_body: str, badge_text: str = "") -> QFrame:
    card = QFrame()
    card.setObjectName("Card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 13, 16, 13)
    lay.setSpacing(6)

    head = QHBoxLayout()
    head.setSpacing(8)
    t = QLabel(title)
    t.setObjectName("CardTitle")
    t.setWordWrap(True)
    head.addWidget(t, stretch=1)
    if badge_text:
        b_lbl = QLabel(badge_text)
        b_lbl.setObjectName("CustomBadge")
        head.addWidget(b_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)
    lay.addLayout(head)

    b = QLabel(html_body)
    b.setObjectName("Body")
    b.setWordWrap(True)
    b.setTextFormat(Qt.TextFormat.RichText)
    b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lay.addWidget(b)
    return card


def _wrap_topic_page(topic_title: str, cards: list[QFrame]) -> QWidget:
    page = QWidget()
    root = QVBoxLayout(page)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(10)

    hdr = QLabel(topic_title)
    hdr.setObjectName("Title")
    root.addWidget(hdr)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 6, 0)
    lay.setSpacing(10)
    for c in cards:
        lay.addWidget(c)
    lay.addStretch()
    scroll.setWidget(box)
    root.addWidget(scroll, stretch=1)
    return page


class GuideWindow(QWidget):
    """Окно инструкции в стиле macOS: темы слева в столбик, кнопки Назад/Далее слева, плавные переходы."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("GuideRoot")
        self.setWindowTitle(f"AURA {APP_VERSION} — Пошаговая инструкция")
        self.setMinimumSize(840, 600)
        self.resize(900, 660)
        self.setStyleSheet(_GUIDE_STYLE)

        self._nav_items: list[tuple[str, QPushButton, QWidget]] = []
        self._dynamic_modules: dict[str, tuple[QPushButton, QWidget, QPropertyAnimation]] = {}
        self._page_anim: QPropertyAnimation | None = None

        self._build_ui()
        self.refresh_modules(animated=False)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_modules(animated=True)

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Левая боковая панель с темами в столбик ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(285)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(12, 16, 12, 14)
        s_lay.setSpacing(6)

        brand = QLabel(f"Инструкция {APP_VERSION}")
        brand.setObjectName("SideBrand")
        s_lay.addWidget(brand)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        self.stack = QStackedWidget()
        self._stack_opacity = QGraphicsOpacityEffect(self.stack)
        self._stack_opacity.setOpacity(1.0)
        self.stack.setGraphicsEffect(self._stack_opacity)

        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_container = QWidget()
        self._nav_lay = QVBoxLayout(nav_container)
        self._nav_lay.setContentsMargins(0, 2, 2, 4)
        self._nav_lay.setSpacing(3)

        base_sec = QLabel("✦ ОСНОВНОЕ")
        base_sec.setObjectName("SideSection")
        _g_eff1 = QGraphicsDropShadowEffect(base_sec); _g_eff1.setBlurRadius(14.0); _g_eff1.setOffset(0, 0); _g_eff1.setColor(QColor(255, 111, 168, 130)); base_sec.setGraphicsEffect(_g_eff1)
        self._nav_lay.addWidget(base_sec)

        base_topics = [
            ("step1", "1. Первый запуск", self._build_step1_page()),
            ("step2", "2. Голос и RVC", self._build_step2_page()),
            ("step4", "3. Кнопки и команды", self._build_step4_page()),
            ("requests", "4. О чём её можно попросить", self._build_requests_page()),
            ("step5", "5. Свои модули (+)", self._build_custom_dev_page()),
            ("api_vision", "6. API, Vision и файлы", self._build_api_vision_page()),
            ("jarvis", "7. JARVIS 6.0", self._build_jarvis_page()),
        ]
        for idx, (tid, title, page) in enumerate(base_topics):
            self._append_nav_topic(tid, title, page, checked=(idx == 0))

        self._mod_sec_lbl = QLabel("✦ АКТИВНЫЕ МОДУЛИ")
        self._mod_sec_lbl.setObjectName("SideSection")
        _g_eff2 = QGraphicsDropShadowEffect(self._mod_sec_lbl); _g_eff2.setBlurRadius(14.0); _g_eff2.setOffset(0, 0); _g_eff2.setColor(QColor(255, 111, 168, 130)); self._mod_sec_lbl.setGraphicsEffect(_g_eff2)
        self._nav_lay.addWidget(self._mod_sec_lbl)

        self._nav_lay.addStretch()
        nav_scroll.setWidget(nav_container)
        s_lay.addWidget(nav_scroll, stretch=1)

        # Кнопки Назад и Далее — слева внизу!
        nav_btns = QHBoxLayout()
        nav_btns.setSpacing(6)

        self.prev_btn = QPushButton("← Назад")
        self.prev_btn.setObjectName("MacSecondary")
        self.prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_btn.clicked.connect(self._on_prev)
        nav_btns.addWidget(self.prev_btn, stretch=1)

        self.next_btn = QPushButton("Далее →")
        self.next_btn.setObjectName("MacPrimary")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self._on_next)
        nav_btns.addWidget(self.next_btn, stretch=1)
        s_lay.addLayout(nav_btns)

        close_btn = QPushButton("Закрыть")
        close_btn.setObjectName("MacSecondary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        s_lay.addWidget(close_btn)

        credits = QLabel("  •  ".join(CREDITS_COMPANIES))
        credits.setObjectName("Credits")
        credits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lay.addWidget(credits)

        # --- Правая область контента ---
        right_panel = QWidget()
        r_lay = QVBoxLayout(right_panel)
        r_lay.setContentsMargins(22, 18, 22, 18)
        r_lay.setSpacing(12)

        r_lay.addWidget(self.stack, stretch=1)

        root.addWidget(sidebar)
        root.addWidget(right_panel, stretch=1)

        self._sync_nav_buttons()

    def _append_nav_topic(self, topic_id: str, title: str, page: QWidget, checked: bool = False) -> QPushButton:
        self.stack.addWidget(page)
        btn = PinkHoverNavButton(title)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setChecked(checked)
        btn.clicked.connect(lambda _c, w=page: self._select_page(w))
        self._nav_group.addButton(btn)
        self._nav_lay.addWidget(btn)
        self._nav_items.append((topic_id, btn, page))
        return btn

    def _visible_items(self) -> list[tuple[str, QPushButton, QWidget]]:
        return [(tid, btn, pg) for tid, btn, pg in self._nav_items if btn.isVisible()]


    def open_topic(self, topic_id: str) -> None:
        self.refresh_modules(animated=False)
        for tid, _btn, page in self._nav_items:
            if tid == topic_id:
                self._select_page(page)
                return

    def _select_page(self, target_page: QWidget) -> None:
        idx = self.stack.indexOf(target_page)
        if idx < 0:
            return
        for _tid, btn, pg in self._nav_items:
            if pg is target_page:
                btn.setChecked(True)
                break

        if idx == self.stack.currentIndex():
            self._sync_nav_buttons()
            return

        if self._page_anim is not None:
            self._page_anim.stop()

        fade_out = QPropertyAnimation(self._stack_opacity, b"opacity", self)
        fade_out.setDuration(110)
        fade_out.setStartValue(self._stack_opacity.opacity())
        fade_out.setEndValue(0.0)
        fade_out.setEasingCurve(QEasingCurve.Type.InOutQuad)

        def _switch_and_fade_in() -> None:
            self.stack.setCurrentWidget(target_page)
            self._sync_nav_buttons()
            fade_in = QPropertyAnimation(self._stack_opacity, b"opacity", self)
            fade_in.setDuration(170)
            fade_in.setStartValue(0.0)
            fade_in.setEndValue(1.0)
            fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._page_anim = fade_in
            fade_in.start()

        fade_out.finished.connect(_switch_and_fade_in)
        self._page_anim = fade_out
        fade_out.start()

    def _sync_nav_buttons(self) -> None:
        vis = self._visible_items()
        cur = self.stack.currentWidget()
        pos = next((i for i, (_tid, _b, pg) in enumerate(vis) if pg is cur), 0)
        self.prev_btn.setEnabled(pos > 0)
        self.next_btn.setEnabled(pos < len(vis) - 1)

    def _on_prev(self) -> None:
        vis = self._visible_items()
        cur = self.stack.currentWidget()
        pos = next((i for i, (_tid, _b, pg) in enumerate(vis) if pg is cur), 0)
        if pos > 0:
            self._select_page(vis[pos - 1][2])

    def _on_next(self) -> None:
        vis = self._visible_items()
        cur = self.stack.currentWidget()
        pos = next((i for i, (_tid, _b, pg) in enumerate(vis) if pg is cur), 0)
        if pos < len(vis) - 1:
            self._select_page(vis[pos + 1][2])

    def refresh_modules(self, animated: bool = True) -> None:
        """Автоматически добавляет/убирает темы включённых модулей в левом сайдбаре с плавной анимацией."""
        guides = get_enabled_module_guides()
        wanted_ids = [g["id"] for g in guides]
        wanted_set = set(wanted_ids)

        # 1. Скрываем/удаляем выключенные модули
        for mod_id in list(self._dynamic_modules.keys()):
            if mod_id in wanted_set:
                continue
            btn, page, anim = self._dynamic_modules.pop(mod_id)
            if self.stack.currentWidget() is page and self._nav_items:
                self._select_page(self._nav_items[0][2])

            self._nav_items = [it for it in self._nav_items if it[0] != mod_id]

            def _cleanup(b=btn, pg=page) -> None:
                self._nav_lay.removeWidget(b)
                self._nav_group.removeButton(b)
                b.deleteLater()
                self.stack.removeWidget(pg)
                pg.deleteLater()
                self._sync_nav_buttons()

            if animated and self.isVisible():
                anim.stop()
                try:
                    anim.finished.disconnect()
                except Exception:
                    pass
                anim.setStartValue(btn.height())
                anim.setEndValue(0)
                anim.finished.connect(_cleanup)
                anim.start()
            else:
                _cleanup()

        # 2. Добавляем новые включённые модули перед stretch в левой колонке
        for g in guides:
            mod_id = g["id"]
            if mod_id in self._dynamic_modules:
                continue

            badge = "Свой модуль" if g.get("category") == "custom" else ""
            body_html = escape(g["body"]).replace("\n", "<br>")
            card = _make_card(g["title"], body_html, badge_text=badge)
            page = _wrap_topic_page(g["title"], [card])
            self.stack.addWidget(page)

            btn = PinkHoverNavButton(g["title"])
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, w=page: self._select_page(w))
            self._nav_group.addButton(btn)

            insert_pos = max(0, self._nav_lay.count() - 1)
            self._nav_lay.insertWidget(insert_pos, btn)
            self._nav_items.append((mod_id, btn, page))

            anim = QPropertyAnimation(btn, b"maximumHeight", self)
            anim.setDuration(220)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._dynamic_modules[mod_id] = (btn, page, anim)

            if animated and self.isVisible():
                btn.setMaximumHeight(0)
                btn.show()
                anim.setStartValue(0)
                anim.setEndValue(36)
                anim.start()
            else:
                btn.setMaximumHeight(36)
                btn.show()

        self._mod_sec_lbl.setVisible(len(self._dynamic_modules) > 0)
        self._sync_nav_buttons()

    # --- Базовые страницы ---

    def _build_step1_page(self) -> QWidget:
        cards = [
            _make_card(
                "Шаг 1. Войди в аккаунт DeepSeek",
                "При первом запуске AURA откроет встроенный браузер <b>Chromium</b> со страницей <b>chat.deepseek.com</b>.<br>"
                "1) Зарегистрируйся или войди в свой аккаунт DeepSeek (почта или Google).<br>"
                "2) Как только откроется поле чата, AURA сама отправит приветствие и сохранит сессию в папке <code>browser_profile/</code>.",
            ),
            _make_card(
                "Шаг 2. Войди в Telegram Web (если нужен модуль Telegram)",
                "Во второй вкладке того же Chromium откроется <b>web.telegram.org/k/</b> (или открой через <b>ПКМ → Настройки → Telegram → Открыть Telegram Web</b>).<br>"
                "Отсканируй QR-код телефоном — после этого помощница сможет читать чаты, писать сообщения и общаться в режиме чата.",
            ),
            _make_card(
                "Шаг 3. Скрой браузер в фон",
                "Когда вход в DeepSeek (и Telegram) завершён:<br>"
                "Нажми <b>ПКМ по персонажу → Настройки → Экран и Интерфейс → Показывать браузер (Chromium)</b> и выключи тумблер.<br>"
                "Браузер уйдёт в тихий фоновый режим, а на экране останется только оверлей AURA.",
            ),
            _make_card(
                "Шаг 4. Права управления и самостоятельные модули",
                "В мастере запуска и в <b>Настройки → Общие</b> можно выбрать, кто управляет помощницей: "
                "<b>Только хозяин</b> (не реагирует на <code>//выкл</code> и <code>//статистика</code> от других) или <b>Все собеседники</b>.<br>"
                "Любые модули подключаются в <b>Настройки → Модули</b> (а свои — через кнопку <b>+</b>) и сами появляются в левом списке этой инструкции.",
            ),
            _make_card(
                "Шаг 5. Подключение SoundCloud (лайки и музыка)",
                "Есть два удобных способа, чтобы Аура видела твои треки и Избранное в SoundCloud:<br>"
                "• <b>Быстрый (без входа):</b> в окне приветствия или в <b>Настройки → SoundCloud</b> вставь ссылку на свой профиль "
                "(например <code>https://soundcloud.com/твой_ник</code>) — она сразу увидит все твои публичные лайки.<br>"
                "• <b>Полный доступ (через Chromium):</b> в <b>Настройки → SoundCloud</b> нажми "
                "<b>«Войти в аккаунт SoundCloud во встроенном Chromium»</b> и залогинься один раз — после этого Аура сможет включать "
                "любые треки, лайки и плейлисты прямо из твоего аккаунта по обычной просьбе.",
            ),
        ]
        return _wrap_topic_page("1. Первый запуск", cards)

    def _build_step2_page(self) -> QWidget:
        cards = [
            _make_card(
                "Обычный голос (Silero TTS)",
                "Работает сразу из коробки и полностью офлайн на CPU. При первом запуске модель <code>v4_ru.pt</code> скачивается автоматически в <code>assets/models/</code>.<br>"
                "Пресеты, громкость и аудио-эффекты эмоций настраиваются в <b>ПКМ → Настройки → Голос</b>.",
            ),
            _make_card(
                "Аниме-голоса RVC v2 (.pth и .index)",
                "1) Открой папку голосов через <b>ПКМ → Настройки → Голос → Открыть папку голосов (assets/rvc)</b>.<br>"
                "2) Скопируй туда свой файл <code>.pth</code> (и рядом <code>.index</code>, если он есть).<br>"
                "3) Снова открой меню <b>Пресет голоса</b> — новый голос появится там автоматически без перезапуска.<br>"
                "4) Высоту голоса подкрути в пункте <b>Тон RVC</b> (обычно +2..+6).",
            ),
            _make_card(
                "Файл rmvpe.pt",
                "Для работы RVC нужен файл <code>rmvpe.pt</code> в корне папки AURA — при первом запуске RVC скачает его автоматически (около 180 МБ). Распаковывать его не нужно.",
            ),
        ]
        return _wrap_topic_page("2. Голос и RVC", cards)

    def _build_step4_page(self) -> QWidget:
        cards = [
            _make_card(
                "Очередь запросов и кнопки под персонажем",
                "• <b>Очередь запросов</b> — если отправить сообщение, пока она ещё думает, оно встанет в очередь (слева от поля ввода загорится значок таймера).<br>"
                "• <b>Микрофон</b> — голосовой ввод.<br>"
                "• <b>Глазик</b> — мгновенно показать текущий экран.<br>"
                "• <b>Фотоаппарат</b> — скриншот с обратным отсчётом (1–10 сек).",
            ),
            _make_card(
                "Открытие файлов, Google AI-поиск и ссылки",
                "• Напиши <i>«открой свою память»</i>, <i>«открой memory_old.json»</i> или любой путь к файлу/папке — она откроет его системно (Windows и Linux) и запомнит путь в памяти.<br>"
                "• Напиши <i>«загугли ...»</i> — откроется <b>Google AI Mode</b>.<br>"
                "• Скажи <i>«запомни мой TikTok: https://...»</i>, а потом <i>«открой мой тик ток»</i> — откроет ссылку из памяти.",
            ),
            _make_card(
                "Полезные команды в чате",
                "• <code>//хелп</code> — вывести полный список вообще всех команд (без ИИ).<br>"
                "• <code>//и1</code> — активировать системную директиву высшего приоритета (Инструкция 1 со всеми возможностями AURA).<br>"
                "• <code>//выкл</code> — попрощаться и закрыть программу.<br>"
                "• <code>//стоп</code> — остановить музыку и выйти из режима общения в Telegram.<br>"
                "• <code>//статистика</code> — развёрнутый итог диалога.<br>"
                "• <code>//стабильность</code> — оценка от 1 до 10, насколько ты её достал.",
            ),
        ]
        return _wrap_topic_page("3. Кнопки и команды", cards)


    def _build_requests_page(self) -> QWidget:
        cards = [
            _make_card(
                "Файлы, папки и самосоздание модулей",
                "• <i>«Прочитай файл main.py и объясни, что там происходит»</i> — читает файл с ПК и разбирает его.<br>"
                "• <i>«Создай папку Проект на рабочем столе»</i> — создаёт папку и запоминает путь.<br>"
                "• <i>«Создай файл заметки.txt и запиши туда список дел...»</i> — создаёт и заполняет файл.<br>"
                "• <i>«Замени в файле ... слово X на Y»</i> / <i>«Перемести файл ... в ...»</i> — спрашивает «Это тот файл?» (ответ «да»/«нет» без ИИ).<br>"
                "• <i>«Создай для себя новый модуль ...»</i> — сама пишет и подключает модуль в <code>modules/custom/</code>.<br>"
                "• <i>«Перезапусти себя и потом продолжи...»</i> — перезапускает AURA и после старта вспоминает задачу.",
            ),
            _make_card(
                "Telegram и общение",
                "• <i>«Напиши [имя] в ТГ: привет!»</i> или <i>«Отправь от моего имени (без тега) ...»</i>.<br>"
                "• <i>«Отправь 10 сообщений подряд в чат ...»</i> — серийная отправка с имитацией живой печати.<br>"
                "• <i>«Режим общения с [имя] на 10 минут»</i> — сама отвечает в чате и шлёт гифки/стикеры.<br>"
                "• <i>«Просмотри 200 сообщений (или весь чат) с [имя] и расскажи о нём»</i> — выгружает текстовую историю.<br>"
                "• <i>«Отправь голосовое в чат ...»</i> и <i>«Отправь файл ... в чат ...»</i>.<br>"
                "• <i>Наблюдатель входящих:</i> сама сообщает о новых сообщениях и спрашивает «Посмотреть?» → «Ответить?».",
            ),
            _make_card(
                "Память, Глобальная память и Obsidian",
                "• <i>«Запомни, что ...»</i> / <i>«Запомни ссылку на мой GitHub: https://...»</i> — сохраняет в память текущей ячейки.<br>"
                "• <i>«Запиши в глобальную память, что ...»</i> — сохраняет в <code>global_memory.json</code> (будет помнить во всех чатах и ячейках!).<br>"
                "• <i>«Открой мой GitHub»</i> / <i>«Открой свою память»</i> — сразу открывает ссылку или файл.<br>"
                "• <i>«Запиши в обсидиан заметку Идеи: ...»</i> / <i>«Прочитай заметку ... из обсидиана»</i>.",
            ),
            _make_card(
                "Музыка, YouTube, SoundCloud и ПК",
                "• <i>«Включи на саундклауд фонк»</i> / <i>«Включи на ютубе ...»</i> / <i>«Пауза»</i> / <i>«Следующий трек»</i> / <i>«Сделай громкость 25»</i>.<br>"
                "• <i>«Загугли ...»</i> — открывает поиск Google AI Mode.<br>"
                "• <i>«Закрой браузер»</i> / <i>«Закрой все окна»</i> — закрывает нужное окно или сразу все (кроме AURA).<br>"
                "• <i>«Посмотри экран»</i> / <i>«Кликни на кнопку ...»</i> — зрение и управление мышью по сетке A1..L8.<br>"
                "• <i>«Поставь таймер на 15 минут чай»</i> / <i>«Запиши дело сдать лабу»</i> / <i>«Какие у меня дела?»</i>.<br>"
                "• <i>«Смени имя на ...»</i> / <i>«Сделай голос тише»</i> / <i>«//и1»</i> (системная инструкция 1).",
            ),
        ]
        return _wrap_topic_page("4. О чём её можно попросить", cards)

    def _build_custom_dev_page(self) -> QWidget:
        example_code = (
            "<code>MODULE_META = {<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'id': 'my_helper',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'title': 'Мой помощник',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'description': 'Короткое описание модуля.',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'guide_title': 'Мой помощник',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'guide_body': 'Текст инструкции, который сам появится слева.',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'prompt_hint': 'Подсказка для ИИ (необязательно).',<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;'settings': [<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{'key': 'my_opt', 'label': 'Включить фичу', 'type': 'bool', 'default': True},<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{'key': 'my_mode', 'label': 'Режим', 'type': 'choice', 'default': 'fast', 'options': [('fast', 'Быстрый'), ('deep', 'Точный')]},<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{'key': 'my_text', 'label': 'Своё поле', 'type': 'text', 'default': ''},<br>"
            "&nbsp;&nbsp;&nbsp;&nbsp;],<br>"
            "}</code>"
        )
        cards = [
            _make_card(
                "Как подключить свой модуль",
                "<b>Вариант А — один файл (.py):</b><br>"
                "1) Создай <code>.py</code> файл со словарём <code>MODULE_META</code> сверху.<br>"
                "2) Открой <b>ПКМ → Настройки → Модули</b> и нажми <b>«+ Модуль (.py)»</b>.<br><br>"
                "<b>Вариант Б — папка с модулем и собственным JSON:</b><br>"
                "1) Собери папку (например <code>my_mod/</code>) с файлом <code>module.py</code> (или <code>__init__.py</code>) и любыми соседними <code>.json</code>/ресурсами.<br>"
                "2) Нажми <b>«+ Папка модуля»</b> — AURA скопирует всю папку целиком в <code>modules/custom/my_mod/</code>, "
                "чтобы модуль хранил свои JSON-данные рядом с кодом (<code>Path(__file__).parent / 'data.json'</code>), "
                "и автоматически подключит его в Инструкцию и Настройки.",
            ),
            _make_card(
                "Обязательные и дополнительные поля MODULE_META",
                "• <b>id</b> — уникальный идентификатор латиницей (например <code>my_helper</code>).<br>"
                "• <b>title</b> — название модуля в списке настроек и в меню.<br>"
                "• <b>description</b> — короткое описание под названием.<br>"
                "• <b>guide_title</b> и <b>guide_body</b> — заголовок и текст для окна Инструкции.<br>"
                "• <b>prompt_hint</b> — инструкция для ИИ (добавляется в системный промпт, когда модуль включён).<br>"
                "• <b>settings</b> — список настроек для авто-вкладки: поддерживаются типы <code>bool</code> (тумблер), "
                "<code>choice</code> (выпадающий список) и <code>text</code> (текстовое поле). Все значения сохраняются в <code>settings.json</code>.",
            ),
            _make_card(
                "Готовый шаблон самостоятельного модуля (.py)",
                example_code,
            ),
        ]
        return _wrap_topic_page("5. Свои модули (+)", cards)

    def _build_api_vision_page(self) -> QWidget:
        cards = [
            _make_card(
                "Разделение на текстовую LLM и отдельную Vision-модель",
                "В <b>Настройки → Модули → Базовый движок</b> (при выборе <b>LLM по API</b> или <b>Локальная LLM</b>) можно включить "
                "<b>Отдельную Vision-модель для скриншотов и фото</b>:<br>"
                "• <b>Экономия бюджета:</b> обычную переписку ведёт дешёвая текстовая модель (например DeepSeek API или локальная Ollama), "
                "а при отправке скриншота или картинки автоматически подключается Vision-модель (например <code>gemini-2.5-flash</code> или <code>gpt-4o-mini</code>).<br>"
                "• <b>Единый характер и память:</b> обе модели получают один и тот же системный промпт и общую историю диалога.<br>"
                "• <b>Чистая история:</b> после ответа Vision-модели в <code>history</code> сохраняется только её текстовый ответ (без тяжёлой картинки в base64) — дальше снова работает дешёвая текстовая модель.",
            ),
            _make_card(
                "Native OpenAI Tool Calling (JSON-схемы инструментов)",
                "В <b>Настройки → Модули → Базовый движок</b> (для <b>LLM по API</b> и <b>Локальная LLM</b>) доступен тумблер "
                "<b>Native OpenAI Tool Calling</b>:<br>"
                "• Вместо хрупких квадратных тегов модель получает строгие JSON-схемы инструментов (<code>sys_cmd</code>, <code>tg_send</code>, <code>tg_file</code>, <code>file_write</code>, <code>memory_op</code> и др.) с проверкой типов аргументов.<br>"
                "• Если локальная модель или провайдер не поддерживают <code>tools</code>, AURA автоматически и без ошибок откатывается на классический теговый режим.",
            ),
            _make_card(
                "Перетаскивание файлов (Drag & Drop) прямо на Ауру",
                "Просто перетащи любой файл (код, текст, JSON, фото/скриншот) мышкой прямо на персонажа или панель чата:<br>"
                "• Слева от бабла Ауры появится <b>значок документа/картинки</b>.<br>"
                "• Наведи курсор на значок — появится <b>красный крестик ✕</b>, чтобы открепить файл.<br>"
                "• Напиши вопрос и нажми Enter: картинки уйдут в Vision-модель, а текстовые/кодовые файлы аккуратно прочитаются и передадутся в диалог.",
            ),
            _make_card(
                "Запуск приложений, закрытие YouTube и перебивание голосом",
                "• <b>Приложения:</b> скажи или напиши <i>«открой дискорд»</i>, <i>«открой стим»</i>, <i>«открой обсидиан»</i>, <i>«открой калькулятор»</i> — она запустит программу на Windows и Linux.<br>"
                "• <b>Мини-окно YouTube:</b> фраза <i>«закрой ютуб»</i> или <i>«закрой видео»</i> сразу закрывает открытое АУРОЙ окно mpv/ffplay.<br>"
                "• <b>Перебивание голосом:</b> если включён отклик по имени, просто скажи <i>«Аура»</i> (или нажми на микрофон) — она мгновенно замолчит и начнёт слушать.",
            ),
            _make_card(
                "Автоподключение VOXRA Studio (Голос)",
                "В <b>Настройки → Голос → Способ озвучки</b> выбери <b>VOXRA Studio (автозапуск в фоне + авто-API)</b> и укажи папку VOXRA.<br>"
                "AURA сама прочитает порт и API-ключ из <code>VOXRA/data/settings.json</code>, запустит сервер в фоне без окна студии (<code>--headless-api</code>) и остановит его при выходе.",
            ),
        ]
        return _wrap_topic_page("6. API, Vision и файлы", cards)

    def _build_jarvis_page(self) -> QWidget:
        cards = [
            _make_card(
                "Система, ОС, Workspaces и Безопасный Shell",
                "• <b>Shell-агент:</b> выполнение команд bash/PowerShell с подтверждением «да/нет» для опасных действий и защитой ОС.<br>"
                "• <b>Управление ПК:</b> «яркость 70%», «переключи звук», «заблокируй экран», «выключи ПК через 60 минут», «отмени выключение».<br>"
                "• <b>Workspaces:</b> «режим кода», «режим игры», «режим фокуса» — запуск нужных программ и музыки одной фразой.<br>"
                "• <b>Загрузки и Аномалии:</b> «разбери загрузки (и удали дубли)», фоновый контроль перегрева CPU/RAM (>90%) и заряда батареи.",
            ),
            _make_card(
                "Dev Co-Pilot и Документы (PDF / DOCX / XLSX / CSV)",
                "• <b>Git / GitHub / Логи / Код:</b> Watch-режим на логи, «посмотри git diff», «сделай коммит и пуш», поиск по всем проектам, ревью кода из буфера, «какие порты заняты», «подними туннель на порт 8000».<br>"
                "• <b>Документы:</b> просто перетащи PDF, DOCX, XLSX или CSV на персонажа — Аура прочитает его целиком.",
            ),
            _make_card(
                "Проактивный мозг, Память, Голос, Экран и Удалёнка",
                "• <b>День и память:</b> «брифинг», «что я делал сегодня?», «выгрузи итоги дня в обсидиан», Cron-расписание, семантический поиск по памяти + Obsidian, Agent Loop и песочница своих [SYS_CMD] инструментов.<br>"
                "• <b>Голос и зрение:</b> локальный <code>faster-whisper</code>, «включи голосовой звонок» (Hands-Free), авто-тишина при созвонах, «скрин области», «ocr области», «переведи область», суммаризатор YouTube/статей.<br>"
                "• <b>Коммуникации и HUD:</b> «проверь календарь», «проверь почту», стили Telegram по контактам, группы/автоответ без спроса, «включи hud» (JARVIS HUD-виджет) и Telegram-бот с командами на русском <code>//хелп</code> (все команды без ИИ), <code>//скрин</code> (чистый экран), <code>//скрин2</code> (экран с Аурой), <code>//статус</code>, <code>//пауза</code>, <code>//файл</code>, <code>//выкл</code> (отвечает прямо в тот же чат или группу).",
            ),
        ]
        return _wrap_topic_page("7. JARVIS 6.0", cards)
