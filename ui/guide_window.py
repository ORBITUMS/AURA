"""Отдельное окно пошаговой инструкции по запуску и настройке модулей AURA 5.0."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import CREDITS_COMPANIES

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_GUIDE_STYLE = f"""
QWidget#GuideRoot {{
    background-color: #1C1C1E;
    color: #F5F5F7;
    font-family: {_FONT_STACK};
}}
QLabel {{
    color: #E5E5EA;
    background: transparent;
}}
QLabel#TopNotice {{
    background-color: rgba(10, 132, 255, 36);
    border: 1px solid rgba(10, 132, 255, 110);
    border-radius: 10px;
    padding: 10px 14px;
    color: #FFFFFF;
    font-size: 13px;
    font-weight: 700;
}}
QLabel#Title {{
    font-size: 20px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#Body {{
    font-size: 12.5px;
    color: #D1D1D6;
    line-height: 1.45;
}}
QLabel#Credits {{
    font-size: 11px;
    color: #636366;
}}
QFrame#Card {{
    background-color: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 14px;
}}
QFrame#SegmentedBar {{
    background-color: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 10px;
}}
QPushButton.SegBtn {{
    background: transparent;
    color: #AEAEB2;
    border: none;
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton.SegBtn:checked {{
    background-color: #48484A;
    color: #FFFFFF;
}}
QPushButton.SegBtn:hover:!checked {{
    color: #FFFFFF;
}}
QPushButton#MacPrimary {{
    background-color: #0A84FF;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#MacPrimary:hover {{
    background-color: #2894FF;
}}
QPushButton#MacSecondary {{
    background-color: #3A3A3C;
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 13px;
}}
QPushButton#MacSecondary:hover {{
    background-color: #48484A;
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


def _make_card(title: str, html_body: str) -> QFrame:
    card = QFrame()
    card.setObjectName("Card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 13, 16, 13)
    lay.setSpacing(6)

    t = QLabel(title)
    t.setObjectName("CardTitle")
    t.setWordWrap(True)
    lay.addWidget(t)

    b = QLabel(html_body)
    b.setObjectName("Body")
    b.setWordWrap(True)
    b.setTextFormat(Qt.TextFormat.RichText)
    b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lay.addWidget(b)
    return card


def _wrap_scroll(cards: list[QFrame]) -> QScrollArea:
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
    return scroll


class GuideWindow(QWidget):
    """Отдельное немодальное окно инструкции: можно держать открытым рядом с AURA и идти по шагам."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("GuideRoot")
        self.setWindowTitle("AURA 5.0 — Пошаговая инструкция")
        self.setMinimumSize(580, 600)
        self.resize(620, 660)
        self.setStyleSheet(_GUIDE_STYLE)
        self._tab_buttons: list[QPushButton] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)

        # Самая верхняя строка жирным шрифтом
        top_notice = QLabel("Инструкция всегда доступна в самом низу настроек (ПКМ → Настройки → Инструкция)!")
        top_notice.setObjectName("TopNotice")
        top_notice.setWordWrap(True)
        top_notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(top_notice)

        title = QLabel("Как настроить AURA 5.0 шаг за шагом")
        title.setObjectName("Title")
        root.addWidget(title)

        # Сегментированная панель в стиле macOS
        seg_bar = QFrame()
        seg_bar.setObjectName("SegmentedBar")
        seg_lay = QHBoxLayout(seg_bar)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(4)

        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        tabs = [
            "1. Первый запуск",
            "2. Голос и RVC",
            "3. Все модули",
            "4. Кнопки и команды",
        ]
        for idx, name in enumerate(tabs):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setProperty("class", "SegBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _c, i=idx: self._select_tab(i))
            self._tab_group.addButton(btn, idx)
            self._tab_buttons.append(btn)
            seg_lay.addWidget(btn)
        root.addWidget(seg_bar)

        # Страницы
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_step1_page())
        self.stack.addWidget(self._build_step2_page())
        self.stack.addWidget(self._build_step3_page())
        self.stack.addWidget(self._build_step4_page())
        root.addWidget(self.stack, stretch=1)

        # Навигация по шагам
        nav = QHBoxLayout()
        nav.setSpacing(10)

        self.prev_btn = QPushButton("← Назад")
        self.prev_btn.setObjectName("MacSecondary")
        self.prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_btn.clicked.connect(self._on_prev)
        nav.addWidget(self.prev_btn)

        nav.addStretch()

        self.next_btn = QPushButton("Далее →")
        self.next_btn.setObjectName("MacPrimary")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self._on_next)
        nav.addWidget(self.next_btn)

        close_btn = QPushButton("Закрыть")
        close_btn.setObjectName("MacSecondary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        nav.addWidget(close_btn)
        root.addLayout(nav)

        credits = QLabel(f"Powered by {'  •  '.join(CREDITS_COMPANIES)}")
        credits.setObjectName("Credits")
        credits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(credits)

        self._sync_nav_buttons()

    def _select_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self._tab_buttons):
            self._tab_buttons[index].setChecked(True)
        self._sync_nav_buttons()

    def _sync_nav_buttons(self) -> None:
        idx = self.stack.currentIndex()
        self.prev_btn.setEnabled(idx > 0)
        self.next_btn.setEnabled(idx < self.stack.count() - 1)

    def _on_prev(self) -> None:
        idx = self.stack.currentIndex()
        if idx > 0:
            self._select_tab(idx - 1)

    def _on_next(self) -> None:
        idx = self.stack.currentIndex()
        if idx < self.stack.count() - 1:
            self._select_tab(idx + 1)

    # --- Вкладка 1: Первый запуск ---

    def _build_step1_page(self) -> QScrollArea:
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
                "Нажми <b>ПКМ по персонажу → Настройки → Показывать браузер (Chromium)</b> и сними галочку.<br>"
                "Браузер уйдёт в тихий фоновый режим, а на экране останется только оверлей AURA.",
            ),
            _make_card(
                "Шаг 4. Где включать модули и менять имя",
                "Все модули подключаются в любой момент через <b>ПКМ → Настройки → Модули (AURA 5.0)</b>.<br>"
                "Сменить имя помощницы можно через <b>ПКМ → Настройки → Сменить имя</b> — или просто попроси её об этом в чате!",
            ),
        ]
        return _wrap_scroll(cards)

    # --- Вкладка 2: Голос и RVC ---

    def _build_step2_page(self) -> QScrollArea:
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
        return _wrap_scroll(cards)

    # --- Вкладка 3: Подробно про каждый модуль ---

    def _build_step3_page(self) -> QScrollArea:
        cards = [
            _make_card(
                "Базовые модули (взаимоисключающие)",
                "• <b>DeepSeek Web (Chromium)</b> — основной бесплатный движок через браузер. Работает по умолчанию.<br>"
                "• <b>Своя LLM + свой API голоса</b> — заглушка для подключения собственных API-ключей в будущих версиях.",
            ),
            _make_card(
                "Telegram Web",
                "<b>Что делает:</b> читает до 30 сообщений в чатах, отправляет сообщения, умеет общаться в режиме чата (строго через команду, без случайного слива текста) и раз в 3–10 сообщений может кидать <code>@gif</code>, <code>@pic</code>, <code>@vid</code>, <code>@sticker</code> или <code>@wiki</code>.<br>"
                "<b>Как настроить:</b> войди в Telegram Web (Шаг 2), затем в <b>ПКМ → Настройки → Telegram</b> включи доступ, подпись и автономную отправку по желанию.",
            ),
            _make_card(
                "Голосовой ввод (микрофон) — отдельный модуль",
                "<b>Что делает:</b> добавляет кнопку микрофона рядом с полем ввода — нажимаешь, говоришь фразу, и она отправляется как текст.<br>"
                "<b>Как настроить:</b> нужны библиотеки <code>SpeechRecognition</code> и <code>PyAudio</code> (на Linux сначала <code>sudo apt install portaudio19-dev</code>). Включи модуль в <b>Настройки → Модули</b>.",
            ),
            _make_card(
                "Отклик по имени — отдельный модуль",
                "<b>Что делает:</b> слушает микрофон в фоне и отзывается, когда ты произносишь её текущее имя (например, «Аура, поставь таймер на 5 минут»).<br>"
                "<b>Как настроить:</b> требует тот же микрофон (`SpeechRecognition` + `PyAudio`). Включается независимо от кнопки микрофона в <b>Настройки → Модули → Отклик по имени</b>.",
            ),
            _make_card(
                "Второй мозг",
                "<b>Что делает:</b> когда диалог становится длинным (каждые 50, 75 или 100 ответов), открывает вторую вкладку DeepSeek, делает выжимку, переносит важные факты в <code>memory.json</code> и начинает чистый чат без потери памяти.<br>"
                "<b>Как настроить:</b> включи в <b>Модули</b>, а интервал выбери в <b>Настройки → Память, заметки и мозг → Второй мозг</b>.",
            ),
            _make_card(
                "Таймеры, напоминалки и заметки",
                "<b>Что делает:</b> ставит локальные таймеры («поставь таймер на 10 минут на чай») — они срабатывают сами без DeepSeek со случайной фразой. Ведёт список дел в <code>notes.json</code> и раз в час мягко напоминает о невыполненных делах.<br>"
                "<b>Как настроить:</b> включён по умолчанию. Файл дел можно открыть через <b>Память, заметки и мозг → Открыть заметки</b>.",
            ),
            _make_card(
                "Режим стрима (1 мин) и Режим наблюдения",
                "<b>Что делают:</b> периодически смотрят экран и комментируют происходящее. «Режим стрима» — каждую минуту (для игр/стримов), «Режим наблюдения» — раз в 2–30 минут.<br>"
                "<b>Как настроить:</b> «Режим стрима» включается в <b>Модули</b>, «Режим наблюдения» — в <b>Экран и интерфейс</b>.",
            ),
            _make_card(
                "SoundCloud и YouTube",
                "<b>Что делают:</b> включают музыку из папки <code>assets/music/</code>, видео с YouTube и треки с SoundCloud («включи на саундклауд ...»).<br>"
                "<b>Как настроить:</b> для потокового звука нужны <code>yt-dlp</code> и <code>ffmpeg</code>. На Windows для YouTube рекомендуется плеер «Браузер» (видео сразу запускается).",
            ),
            _make_card(
                "Управление мышью по экрану",
                "<b>Что делает:</b> рисует поверх скриншота сетку <code>A1..L8</code>, кликает мышкой по нужной ячейке, печатает текст и сама проверяет результат повторным скриншотом.<br>"
                "<b>Как настроить:</b> нужен <code>pyautogui</code> (и на Linux X11 при ошибке доступа выполни <code>xhost +local:</code>). Включается в <b>Модули</b>.",
            ),
            _make_card(
                "Реакция на бездействие, Мониторинг ресурсов и UNO",
                "• <b>Реакция на бездействие:</b> через 10 минут тишины напишет случайную милую фразу (без DeepSeek).<br>"
                "• <b>Мониторинг ресурсов:</b> показывает расход CPU, RAM и GPU в самом верху меню <b>Настройки</b> (требует <code>psutil</code>).<br>"
                "• <b>UNO:</b> зарезервированный слот под будущий расширенный модуль.",
            ),
        ]
        return _wrap_scroll(cards)

    # --- Вкладка 4: Кнопки и команды ---

    def _build_step4_page(self) -> QScrollArea:
        cards = [
            _make_card(
                "Кнопки под персонажем",
                "• <b>Поле ввода + Enter</b> — обычное сообщение.<br>"
                "• <b>Микрофон</b> — голосовой ввод (если включён модуль <i>Голосовой ввод</i>).<br>"
                "• <b>Белый глазик</b> — мгновенно показать текущий экран.<br>"
                "• <b>Красный глазик</b> — скриншот с обратным отсчётом (1–10 сек, меняется в <b>Экран и интерфейс</b>). Успеешь свернуть окно или открыть игру!",
            ),
            _make_card(
                "Большое боковое окно и двойная память",
                "• Если спросить что-то подробное или длинное, рядом с персонажем откроется <b>боковое окно</b> с копированием текста (сторону можно менять кнопкой <code>⇄</code>).<br>"
                "• При нажатии <b>Новый чат</b> старая память не пропадает — она сохраняется в архив <code>memory_old.json</code>, откуда её всегда можно восстановить.",
            ),
            _make_card(
                "Полезные команды в чате",
                "• <code>//выкл</code> — попрощаться и закрыть программу.<br>"
                "• <code>//стоп</code> — остановить музыку и выйти из режима общения в Telegram.<br>"
                "• <code>//статистика</code> — развёрнутый итог диалога.<br>"
                "• <code>//стабильность</code> — оценка от 1 до 10, насколько ты её достал.<br>"
                "• Просьбы словами: <i>«поставь таймер на 5 минут»</i>, <i>«запиши дело купить хлеб»</i>, <i>«сделай громкость голоса 60»</i>, <i>«включи на SoundCloud ...»</i>.",
            ),
        ]
        return _wrap_scroll(cards)
