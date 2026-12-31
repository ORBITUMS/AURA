"""Отдельное окно настроек AURA в стиле macOS: динамические темы, кнопка + для своих модулей и права доступа."""

import threading

from PyQt6.QtGui import QColor
from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION, CREDITS_COMPANIES, EMOTION_DESCRIPTIONS, IDLE_TIMEOUT_MIN, MEMORY_SLOTS_COUNT, TG_PREFIX_STYLES, USER_MODULES_DIR, get_active_memory_slot
from core.event_bus import event_bus
from core.logger import get_recent_logs
from core.module_manager import (
    ModuleSpec,
    TELEGRAM_MODULE_IDS,
    get_assistant_name,
    get_base_module,
    get_broken_custom_modules,
    get_modules_by_category,
    install_custom_module_file,
    install_custom_module_folder,
    is_module_enabled,
    is_paid_unlocked,
    remove_custom_module,
    set_assistant_name,
    unlock_paid_module,
)
from core.settings import get_access_mode, get_aura_tag, load_settings, update_settings
from modules.voxra_bridge import check_voxra_health, detect_voxra_dir, get_voxra_endpoint_info, start_voxra_background, sync_voxra_api_settings
from modules.wedding import get_wedding_pet_name, is_married, reset_marriage, set_wedding_pet_name
from modules.auto_updater import check_for_updates, download_and_apply_zip_update, get_installed_commit
from modules.eye_care import EyeCareTracker
from modules.api_llm import load_custom_api_config, save_custom_api_config
from modules.global_hotkey import HOTKEY_LABELS, get_all_hotkeys, get_hotkey_combo, is_hotkey_enabled, set_hotkey_combo, set_hotkey_enabled
from modules.scenarios import add_scenario, delete_scenario, load_scenarios
from modules.file_manager import (
    get_self_mod_chat_mode,
    is_confirm_enabled,
    is_self_mod_enabled,
    set_confirm_enabled,
    set_self_mod_chat_mode,
    set_self_mod_enabled,
)
from modules.obsidian_sync import get_obsidian_config, save_obsidian_config
from modules.tg_watcher import get_watcher_address_mode, set_watcher_address_mode
from modules.desktop_shortcut import create_desktop_shortcut
from modules.game_pingpong import is_pingpong_blur_enabled, set_pingpong_blur_enabled
from modules.letter_swap import get_letter_swap_chance, set_letter_swap_chance
from modules.memology import get_memology_config, save_memology_config
from modules.window_watcher import is_context_hint_enabled, is_quiet_mode_enabled
from ui.setup_wizard import CollapsibleSubBlock, MacToggleSwitch, PinkComboBox, PinkHoverNavButton, PinkParticleSlider

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_SETTINGS_STYLE = f"""
QWidget#SettingsRoot, QDialog#AddModDialog {{
    background-color: #1A181E;
    color: #F5F5F7;
    font-family: {_FONT_STACK};
}}
QFrame#Sidebar {{
    background-color: #221D26;
    border-right: 1px solid rgba(255, 255, 255, 18);
}}
QLabel {{
    color: #F5F5F7;
    background: transparent;
}}
QLabel#SideBrand {{
    font-size: 22px;
    font-weight: 700;
    color: #FFFFFF;
    padding: 4px 8px;
}}
QLabel#SideSection {{
    font-size: 13px;
    font-weight: 800;
    color: #FFB3D9;
    background-color: rgba(255, 111, 168, 28);
    border: 1px solid rgba(255, 142, 192, 95);
    border-radius: 8px;
    padding: 6px 12px;
    margin-top: 8px;
    margin-bottom: 4px;
    letter-spacing: 0.9px;
}}
QLabel#PageTitle {{
    font-size: 36px;
    font-weight: 700;
    color: #FFFFFF;
}}
QLabel#Section {{
    font-size: 15px;
    font-weight: 700;
    color: #FFD6EB;
    padding-bottom: 2px;
}}
QLabel#Hint {{
    font-size: 11px;
    color: #8E8E93;
}}
QLabel#ResBadge {{
    background-color: rgba(255, 111, 168, 34);
    border: 1px solid rgba(255, 142, 192, 115);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 600;
    color: #FFE4F0;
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
QFrame#Divider {{
    background-color: rgba(255, 255, 255, 15);
    max-height: 1px;
    min-height: 1px;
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
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton#MacPrimary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF6FA8, stop:1 #FF99C2);
}}
QPushButton#PlusBtn {{
    background-color: #FF6FA8;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 6px 14px;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#PlusBtn:hover {{
    background-color: #FF88B8;
}}
QPushButton#MacSecondary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #D64587, stop:1 #FF6FA8);
    color: #FFFFFF;
    border: 1.5px solid rgba(255, 214, 234, 175);
    border-radius: 9px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 700;
}}
QPushButton#MacSecondary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #EB5499, stop:1 #FF8CC0);
    border: 1.5px solid #FFFFFF;
    color: #FFFFFF;
}}
QPushButton#MacDanger {{
    background-color: rgba(255, 69, 58, 36);
    color: #FF6961;
    border: 1px solid rgba(255, 69, 58, 100);
    border-radius: 9px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton#MacDanger:hover {{
    background-color: rgba(255, 69, 58, 60);
    color: #FFFFFF;
}}
QPushButton#MiniDel {{
    background-color: rgba(255, 69, 58, 28);
    color: #FF7B73;
    border: 1px solid rgba(255, 69, 58, 80);
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#MiniDel:hover {{
    background-color: rgba(255, 69, 58, 60);
    color: #FFFFFF;
}}
QLineEdit, QPlainTextEdit {{
    background-color: #1A181E;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 30);
    border-radius: 9px;
    padding: 7px 10px;
    font-size: 12.5px;
}}
QLineEdit:focus, QPlainTextEdit:focus {{
    border: 1.5px solid #FF8EC0;
}}
QComboBox {{
    background-color: rgba(74, 34, 58, 232);
    color: #FFE4F0;
    border: 1px solid rgba(255, 142, 192, 115);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    min-width: 165px;
}}
QComboBox:hover {{
    border: 1px solid #FFB3D4;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: #2B2430;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 30);
    selection-background-color: #FF6FA8;
    outline: 0;
}}
QRadioButton {{
    color: #F5F5F7;
    font-size: 12.5px;
    spacing: 10px;
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 2px solid #FF8EC0;
    background-color: rgba(34, 24, 34, 220);
}}
QRadioButton::indicator:checked {{
    border: 2px solid #FFB3D4;
    background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0.0 #FFFFFF, stop:0.38 #FFE4F0, stop:0.46 #FF6FA8, stop:1.0 #FF5C9E);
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
    width: 7px;
    margin: 4px 0px;
}}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 58);
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""




def _apply_pink_glow(widget: QWidget, radius: float = 16.0, alpha: int = 165) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(radius)
    eff.setOffset(0.0, 0.0)
    eff.setColor(QColor(255, 111, 168, alpha))
    widget.setGraphicsEffect(eff)


_MODULE_THEMES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "comms",
        "Telegram и коммуникации",
        ("telegram", "tg_remote_bot", "comm_hub"),
    ),
    (
        "media_voice",
        "Голос, зрение и медиа",
        ("soundcloud", "voice_input", "wake_word", "whisper_handsfree", "screen_ocr_tools", "web_summarizer", "screen_control"),
    ),
    (
        "system_pc",
        "Система, ПК и автоматизация",
        ("browser_agent", "pc_control", "shell_agent", "clipboard_sense", "anomaly_monitor", "file_manager", "window_control", "window_watcher", "global_hotkey", "resource_monitor", "auto_updater"),
    ),
    (
        "dev_docs",
        "Разработка и документы (Dev Co-Pilot)",
        ("dev_copilot", "doc_reader"),
    ),
    (
        "brain_day",
        "Интеллект, память и расписание",
        ("proactive_brain", "semantic_memory", "agent_planner", "second_brain", "obsidian_sync", "timers_notes", "google_search", "scenarios"),
    ),
    (
        "vibe_care",
        "Атмосфера, HUD и забота",
        ("jarvis_hud", "wedding", "idle_chat", "eye_care", "stream_mode", "memology", "letter_swap"),
    ),
)

_MODULE_HASHTAGS: dict[str, str] = {
    "telegram": "#тг #телеграм #телеграмм #tg #чат #группы #сообщения #наблюдатель",
    "tg_remote_bot": "#тг #телеграм #tg #бот #удалёнка #телефон #команды //",
    "comm_hub": "#календарь #почта #imap #ics #встречи #тг #правила #контакты",
    "soundcloud": "#ск #sc #саундклауд #soundcloud #музыка #треки #лайки #плейлист",
    "voice_input": "#микрофон #голос #stt #речь #диктовка",
    "wake_word": "#отклик #имя #микрофон #голос #перебивание #wakeword",
    "whisper_handsfree": "#whisper #виспер #офлайн #handsfree #звонок #созвон #мьют #голос",
    "screen_ocr_tools": "#скрин #область #ocr #текст #перевод #переводчик #экран",
    "web_summarizer": "#youtube #ютуб #видео #субтитры #статья #выжимка #пересказ",
    "screen_control": "#мышь #клик #экран #сетка #клавиатура #pyautogui",
    "browser_agent": "#браузер #сайты #вкладки #url #поиск #web #chrome #firefox",
    "pc_control": "#пк #яркость #звук #наушники #wifi #bluetooth #сон #выключение #workspace #загрузки #дубли",
    "shell_agent": "#терминал #shell #bash #powershell #консоль #команды #джарвис",
    "clipboard_sense": "#буфер #clipboard #ошибка #traceback #ссылка #перевод",
    "anomaly_monitor": "#cpu #ram #батарея #перегрев #процесс #монитор #джарвис",
    "file_manager": "#файлы #папки #поиск #замена #перенос #самомодуль",
    "window_control": "#окна #закрыть #приложения #программы",
    "window_watcher": "#окно #контекст #тихий #игры #ide #vscode",
    "global_hotkey": "#хоткей #клавиши #горячие #alt #ctrl #hotkey",
    "resource_monitor": "#ресурсы #cpu #ram #память #мониторинг",
    "auto_updater": "#обновление #github #git #zip #апдейт",
    "dev_copilot": "#dev #git #github #гит #гитхаб #логи #код #rag #порты #туннель #pinggy #ревью",
    "doc_reader": "#pdf #docx #xlsx #csv #word #excel #таблицы #учебник #документы",
    "proactive_brain": "#брифинг #погода #хронология #день #cron #привычки #расписание #obsidian",
    "semantic_memory": "#память #поиск #семантика #memory #obsidian #обсидиан",
    "agent_planner": "#план #агент #agent #инструменты #песочница #sys_cmd",
    "second_brain": "#второймозг #память #сжатие #чат #архив",
    "obsidian_sync": "#obsidian #обсидиан #заметки #vault #волт",
    "timers_notes": "#таймер #заметки #дела #напоминалка #будильник",
    "google_search": "#google #гугл #поиск #интернет #ссылки",
    "scenarios": "#сценарии #триггеры #быстрые #команды #макросы",
    "jarvis_hud": "#hud #джарвис #jarvis #телеметрия #виджет #cpu #ram #gpu",
    "wedding": "#свадьба #любовь #романтика #нежность #ласково",
    "idle_chat": "#бездействие #скучно #болтовня #реплики",
    "eye_care": "#глаза #20-20-20 #здоровье #перерыв #отдых",
    "stream_mode": "#стрим #stream #комментарии #экран #соведущий",
    "memology": "#мемы #tiktok #тикток #сленг #шутки",
    "letter_swap": "#опечатки #печать #текст #живой",
}


def _make_card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(9)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("Section")
        lay.addWidget(lbl)
    return card, lay



def _make_sub_block(expanded: bool = True) -> tuple[CollapsibleSubBlock, QVBoxLayout]:
    w = CollapsibleSubBlock(expanded=expanded)
    return w, w.content_layout


def _add_divider(lay: QVBoxLayout) -> None:
    d = QFrame()
    d.setObjectName("Divider")
    lay.addWidget(d)


def _add_toggle_row(
    lay: QVBoxLayout,
    title: str,
    subtitle: str,
    checked: bool,
    on_toggle,
    enabled: bool = True,
) -> MacToggleSwitch:
    row = QHBoxLayout()
    row.setSpacing(12)

    col = QVBoxLayout()
    col.setSpacing(2)
    t = QLabel(title)
    t.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
    col.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("Hint")
        s.setWordWrap(True)
        col.addWidget(s)
    row.addLayout(col, stretch=1)

    sw = MacToggleSwitch(checked=checked)
    sw.setEnabled(enabled)
    sw.toggled.connect(on_toggle)
    row.addWidget(sw, alignment=Qt.AlignmentFlag.AlignVCenter)
    lay.addLayout(row)
    return sw


def _add_combo_row(
    lay: QVBoxLayout,
    title: str,
    options: list[tuple[object, str]],
    current,
    on_change,
) -> QComboBox:
    row = QHBoxLayout()
    row.setSpacing(12)
    lbl = QLabel(title)
    lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
    row.addWidget(lbl, stretch=1)

    cb = PinkComboBox()
    cur_idx = 0
    for idx, (val, text) in enumerate(options):
        cb.addItem(text, val)
        if val == current:
            cur_idx = idx
    cb.setCurrentIndex(cur_idx)
    cb.currentIndexChanged.connect(lambda i: on_change(cb.itemData(i)))
    row.addWidget(cb)
    lay.addLayout(row)
    return cb


def _wrap_page(title: str, widgets: list[QWidget], header_extra: QWidget | None = None) -> QWidget:
    outer = QWidget()
    root = QVBoxLayout(outer)
    root.setContentsMargins(22, 18, 20, 16)
    root.setSpacing(12)

    hdr_row = QHBoxLayout()
    hdr = QLabel(title)
    hdr.setObjectName("PageTitle")
    hdr_row.addWidget(hdr)
    hdr_row.addStretch()
    if header_extra is not None:
        hdr_row.addWidget(header_extra)
    root.addLayout(hdr_row)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    body_w = QWidget()
    body = QVBoxLayout(body_w)
    body.setContentsMargins(0, 0, 6, 0)
    body.setSpacing(12)
    for w in widgets:
        body.addWidget(w)
    body.addStretch()
    scroll.setWidget(body_w)
    root.addWidget(scroll, stretch=1)
    return outer


class SettingsWindow(QWidget):
    """Окно настроек AURA: базовые разделы + плавно появляющиеся темы для включённых модулей."""
    _upd_check_sig = pyqtSignal(bool, dict)
    _upd_apply_sig = pyqtSignal(bool, str, int)

    def __init__(self, overlay):
        super().__init__(None)
        self._ov = overlay
        self.setObjectName("SettingsRoot")
        self.setWindowTitle(f"AURA {APP_VERSION} — Настройки")
        self.setMinimumSize(940, 720)
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            tw = min(1320, max(960, int(geo.width() * 0.70)))
            th = min(1200, max(740, int(geo.height() * 0.88)))
            self.resize(tw, th)
            self.move(geo.x() + (geo.width() - tw) // 2, geo.y() + (geo.height() - th) // 2)
        else:
            self.resize(1220, 980)
        self.setStyleSheet(_SETTINGS_STYLE)

        self._res_timer = QTimer(self)
        self._res_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._res_timer.setInterval(2500)
        self._res_timer.timeout.connect(self._update_resources_label)

        self._res_lbl: QLabel | None = None
        self._custom_list_layout: QVBoxLayout | None = None
        self._dynamic_nav: dict[str, tuple[QPushButton, int, QPropertyAnimation]] = {}
        self._upd_check_sig.connect(self._on_update_checked)
        self._upd_apply_sig.connect(self._on_update_applied)
        self._build_ui()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_dynamic_tabs(animated=False)
        self._rebuild_history_list()
        QTimer.singleShot(120, self._update_resources_label)
        if not self._res_timer.isActive():
            self._res_timer.start()

    def hideEvent(self, event) -> None:
        self._res_timer.stop()
        super().hideEvent(event)

    def _update_resources_label(self) -> None:
        if self._res_lbl is not None:
            if is_module_enabled("resource_monitor"):
                self._res_lbl.setText(self._ov._resource_monitor.format_summary())
            else:
                self._res_lbl.setText("Мониторинг ресурсов выключен в разделе «Модули»")

    def _add_nav_item(self, lay: QVBoxLayout, label: str, widget: QWidget, checked: bool = False) -> tuple[QPushButton, int]:
        idx = self.stack.addWidget(widget)
        btn = PinkHoverNavButton(label)
        btn.setChecked(checked)
        btn.clicked.connect(lambda _c, i=idx: self.stack.setCurrentIndex(i))
        self._nav_group.addButton(btn, idx)
        lay.addWidget(btn)
        return btn, idx

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(340)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(12, 16, 12, 14)
        s_lay.setSpacing(3)

        brand = QLabel(f"AURA {APP_VERSION}")
        brand.setObjectName("SideBrand")
        s_lay.addWidget(brand)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.stack = QStackedWidget()

        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_container = QWidget()
        nav_lay = QVBoxLayout(nav_container)
        nav_lay.setContentsMargins(0, 4, 2, 4)
        nav_lay.setSpacing(3)

        base_sec_lbl = QLabel("✦ ОСНОВНОЕ")
        base_sec_lbl.setObjectName("SideSection")
        _apply_pink_glow(base_sec_lbl, radius=18.0, alpha=150)
        nav_lay.addWidget(base_sec_lbl)

        base_pages = [
            ("Общие", self._build_general_page()),
            ("Модули", self._build_modules_page()),
            ("Голос (TTS / RVC)", self._build_voice_page()),
            ("Музыка и YouTube", self._build_media_page()),
            ("Память", self._build_memory_page()),
            ("История", self._build_history_page()),
            ("Экран и Интерфейс", self._build_ui_page()),
        ]
        for idx, (label, widget) in enumerate(base_pages):
            self._add_nav_item(nav_lay, label, widget, checked=(idx == 0))

        self._mod_sec_lbl = QLabel("✦ МОДУЛИ")
        self._mod_sec_lbl.setObjectName("SideSection")
        _apply_pink_glow(self._mod_sec_lbl, radius=18.0, alpha=150)
        nav_lay.addWidget(self._mod_sec_lbl)

        dynamic_defs = [
            ("wedding", "Свадьба ♡", self._build_wedding_page()),
            ("google_search", "Поиск в Google", self._build_google_page()),
            ("telegram", "Telegram", self._build_telegram_page()),
            ("file_manager", "Файлы и пути", self._build_file_manager_page()),
            ("obsidian_sync", "Obsidian", self._build_obsidian_page()),
            ("second_brain", "Второй мозг", self._build_second_brain_page()),
            ("voice_mic", "Микрофон и Отклик", self._build_mic_page()),
            ("timers_notes", "Таймеры и Заметки", self._build_timers_notes_page()),
            ("idle_chat", "Бездействие", self._build_idle_page()),
            ("soundcloud", "SoundCloud", self._build_soundcloud_page()),
            ("global_hotkey", "Глобальный хоткей", self._build_hotkey_page()),
            ("eye_care", "Забота о глазах", self._build_eye_care_page()),
            ("auto_updater", "Автообновление", self._build_updater_page()),
            ("scenarios", "Сценарии", self._build_scenarios_page()),
            ("window_control", "Закрытие окон", self._build_window_control_page()),
            ("letter_swap", "Опечатки при печати", self._build_letter_swap_page()),
            ("memology", "Мемология (TikTok)", self._build_memology_page()),
            ("window_watcher", "Активное окно", self._build_window_watcher_page()),
        ]
        for tab_key, label, widget in dynamic_defs:
            btn, page_idx = self._add_nav_item(nav_lay, label, widget, checked=False)
            anim = QPropertyAnimation(btn, b"maximumHeight", self)
            anim.setDuration(210)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._dynamic_nav[tab_key] = (btn, page_idx, anim)

        self._nav_lay = nav_lay
        _covered_ids = set(self._dynamic_nav.keys()) | {"voice_input", "wake_word", "soundcloud"}
        for spec in get_modules_by_category("extra") + get_modules_by_category("custom"):
            if spec.settings_schema and spec.id not in _covered_ids:
                self._register_custom_dynamic_tab(spec)

        nav_lay.addStretch()
        nav_scroll.setWidget(nav_container)
        s_lay.addWidget(nav_scroll, stretch=1)

        guide_btn = QPushButton("Инструкция")
        guide_btn.setObjectName("MacSecondary")
        guide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        guide_btn.clicked.connect(self._ov.open_guide_window)
        s_lay.addWidget(guide_btn)

        s_lay.addSpacing(4)
        credits = QLabel("  •  ".join(CREDITS_COMPANIES))
        credits.setObjectName("Credits")
        credits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lay.addWidget(credits)

        root.addWidget(sidebar)
        root.addWidget(self.stack, stretch=1)

        self._sync_dynamic_tabs(animated=False)

    def _build_custom_module_settings_page(self, spec: ModuleSpec) -> QWidget:
        card, lay = _make_card(f"Настройки модуля «{spec.title}»")
        if spec.description:
            desc = QLabel(spec.description)
            desc.setObjectName("Hint")
            desc.setWordWrap(True)
            lay.addWidget(desc)
            _add_divider(lay)

        saved = load_settings()
        for idx, item in enumerate(spec.settings_schema):
            key = str(item.get("key", "")).strip()
            label = str(item.get("label", key)).strip()
            stype = str(item.get("type", "text")).strip().lower()
            default = item.get("default", "")
            cur_val = saved.get(key, default)

            if stype == "bool":
                _add_toggle_row(
                    lay,
                    label,
                    str(item.get("hint", "")),
                    bool(cur_val),
                    lambda ch, k=key: update_settings(**{k: bool(ch)}),
                )
            elif stype == "choice" and isinstance(item.get("options"), (list, tuple)):
                opts = [(opt[0], str(opt[1])) if isinstance(opt, (list, tuple)) and len(opt) >= 2 else (opt, str(opt)) for opt in item["options"]]
                _add_combo_row(
                    lay,
                    label,
                    opts,
                    cur_val,
                    lambda val, k=key: update_settings(**{k: val}),
                )
            else:
                row = QHBoxLayout()
                row.setSpacing(8)
                lbl = QLabel(label)
                lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
                edit = QLineEdit(str(cur_val))
                save_b = QPushButton("Сохранить")
                save_b.setObjectName("MacSecondary")
                save_b.setCursor(Qt.CursorShape.PointingHandCursor)
                save_b.clicked.connect(lambda _c, k=key, ed=edit: update_settings(**{k: ed.text().strip()}))
                row.addWidget(lbl)
                row.addWidget(edit, stretch=1)
                row.addWidget(save_b)
                lay.addLayout(row)

            if idx < len(spec.settings_schema) - 1:
                _add_divider(lay)

        return _wrap_page(spec.title, [card])

    def _register_custom_dynamic_tab(self, spec: ModuleSpec) -> None:
        page = self._build_custom_module_settings_page(spec)
        idx = self.stack.addWidget(page)
        btn = PinkHoverNavButton(spec.title)
        btn.clicked.connect(lambda _c, i=idx: self.stack.setCurrentIndex(i))
        self._nav_group.addButton(btn, idx)
        insert_pos = max(0, self._nav_lay.count() - 1) if hasattr(self, "_nav_lay") else 0
        self._nav_lay.insertWidget(insert_pos, btn)
        anim = QPropertyAnimation(btn, b"maximumHeight", self)
        anim.setDuration(210)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._dynamic_nav[spec.id] = (btn, idx, anim)

    def _is_dynamic_tab_active(self, tab_key: str) -> bool:
        if tab_key == "voice_mic":
            return is_module_enabled("voice_input") or is_module_enabled("wake_word")
        return is_module_enabled(tab_key)

    def _sync_dynamic_tabs(self, animated: bool = True) -> None:
        any_visible = False
        cur_page = self.stack.currentIndex()

        for tab_key, (btn, page_idx, anim) in self._dynamic_nav.items():
            should_show = self._is_dynamic_tab_active(tab_key)
            if should_show:
                any_visible = True

            if not animated:
                anim.stop()
                btn.setMaximumHeight(36 if should_show else 0)
                btn.setVisible(should_show)
                if not should_show and cur_page == page_idx:
                    self.stack.setCurrentIndex(1)
                continue

            if should_show:
                if not btn.isVisible() or btn.maximumHeight() < 36:
                    anim.stop()
                    try:
                        anim.finished.disconnect()
                    except Exception:
                        pass
                    btn.setMaximumHeight(0)
                    btn.show()
                    anim.setStartValue(0)
                    anim.setEndValue(36)
                    anim.start()
            else:
                if btn.isVisible():
                    anim.stop()
                    try:
                        anim.finished.disconnect()
                    except Exception:
                        pass
                    anim.setStartValue(btn.height())
                    anim.setEndValue(0)
                    anim.finished.connect(btn.hide)
                    anim.start()
                    if cur_page == page_idx:
                        self.stack.setCurrentIndex(1)

        self._mod_sec_lbl.setVisible(any_visible)

    def _on_module_toggled(self, mod_id: str, checked: bool) -> None:
        self._ov._toggle_extra_module(mod_id, checked)
        event_bus.on_module_toggled.emit(mod_id, bool(checked))
        self._sync_dynamic_tabs(animated=True)
        self._update_resources_label()
        if hasattr(self, '_pp_blur_box'):
            self._pp_blur_box.set_expanded(is_module_enabled('game_pingpong'), animated=True)

    # --- 1. Общие ---

    def _build_general_page(self) -> QWidget:
        name_card, n_lay = _make_card("Имя помощницы и поле ввода")
        row = QHBoxLayout()
        row.setSpacing(8)
        self._name_edit = QLineEdit(get_assistant_name())
        self._name_edit.setMaxLength(30)
        save_name_btn = QPushButton("Применить")
        save_name_btn.setObjectName("MacPrimary")
        save_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_name_btn.clicked.connect(self._apply_name)
        row.addWidget(self._name_edit, stretch=1)
        row.addWidget(save_name_btn)
        n_lay.addLayout(row)

        _add_divider(n_lay)
        tag_lbl = QLabel("Единый тег (над баблом Ауры и подпись в Telegram)")
        tag_lbl.setObjectName("Hint")
        n_lay.addWidget(tag_lbl)

        cur_tag = get_aura_tag()
        tag_pre_cb = PinkComboBox()
        cur_t_idx = 0
        for idx_t, st_t in enumerate(TG_PREFIX_STYLES):
            tag_pre_cb.addItem(st_t, st_t)
            if st_t == cur_tag:
                cur_t_idx = idx_t
        tag_pre_cb.setCurrentIndex(cur_t_idx)
        tag_pre_cb.currentIndexChanged.connect(
            lambda _i: (self._aura_tag_edit.setText(str(tag_pre_cb.currentData() or "")), self._apply_aura_tag())
        )
        n_lay.addWidget(tag_pre_cb)

        tag_row = QHBoxLayout()
        tag_row.setSpacing(8)
        self._aura_tag_edit = QLineEdit(cur_tag)
        self._aura_tag_edit.setMaxLength(40)
        self._aura_tag_edit.setPlaceholderText("~-~「Aura」-~-")
        save_tag_btn = QPushButton("Применить")
        save_tag_btn.setObjectName("MacPrimary")
        save_tag_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_tag_btn.clicked.connect(self._apply_aura_tag)
        tag_row.addWidget(self._aura_tag_edit, stretch=1)
        tag_row.addWidget(save_tag_btn)
        n_lay.addLayout(tag_row)

        _add_divider(n_lay)
        ph_lbl = QLabel("Надпись в поле ввода (оставь пустым для авто)")
        ph_lbl.setObjectName("Hint")
        n_lay.addWidget(ph_lbl)

        ph_row = QHBoxLayout()
        ph_row.setSpacing(8)
        self._ph_edit = QLineEdit(self._ov._input_placeholder)
        self._ph_edit.setPlaceholderText(f"По умолчанию: Написать {get_assistant_name()}...")
        self._ph_edit.setMaxLength(60)
        save_ph_btn = QPushButton("Применить")
        save_ph_btn.setObjectName("MacSecondary")
        save_ph_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_ph_btn.clicked.connect(lambda: self._ov._set_input_placeholder(self._ph_edit.text()))
        ph_row.addWidget(self._ph_edit, stretch=1)
        ph_row.addWidget(save_ph_btn)
        n_lay.addLayout(ph_row)

        _add_divider(n_lay)
        _add_combo_row(
            n_lay,
            "Размер персонажа на экране",
            [(0.75, "75% (компактный)"), (0.85, "85%"), (1.0, "100% (стандарт)"), (1.15, "115%"), (1.3, "130%"), (1.5, "150% (крупный)")],
            self._ov._sprite_scale,
            self._ov._select_sprite_scale,
        )

        _add_divider(n_lay)
        self._sak_cnt_box, sak_cnt_lay = _make_sub_block()
        sak_row = QHBoxLayout()
        sak_row.setSpacing(10)
        self._sak_cnt_lbl = QLabel(f"Количество лепестков: {self._ov._sakura_count}")
        self._sak_cnt_lbl.setFixedWidth(185)
        self._sak_cnt_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self._sak_slider = PinkParticleSlider(value=int(self._ov._sakura_count), parent=self, min_val=10, max_val=120)
        self._sak_slider.valueChanged.connect(lambda v: (self._sak_cnt_lbl.setText(f"Количество лепестков: {v}"), self._ov._select_sakura_count(v)))
        sak_row.addWidget(self._sak_cnt_lbl)
        sak_row.addWidget(self._sak_slider, stretch=1)
        sak_cnt_lay.addLayout(sak_row)

        spr_row = QHBoxLayout()
        spr_row.setSpacing(10)
        self._sak_spr_lbl = QLabel(f"Разлёт (объём): {self._ov._sakura_spread}%")
        self._sak_spr_lbl.setFixedWidth(185)
        self._sak_spr_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self._sak_spr_slider = PinkParticleSlider(value=int(self._ov._sakura_spread), parent=self, min_val=10, max_val=100)
        self._sak_spr_slider.valueChanged.connect(lambda v: (self._sak_spr_lbl.setText(f"Разлёт (объём): {v}%"), self._ov._select_sakura_spread(v)))
        spr_row.addWidget(self._sak_spr_lbl)
        spr_row.addWidget(self._sak_spr_slider, stretch=1)
        sak_cnt_lay.addLayout(spr_row)

        wind_row = QHBoxLayout()
        wind_row.setSpacing(10)
        self._sak_wind_lbl = QLabel(f"Сила ветра: {self._ov._sakura_wind_speed}%")
        self._sak_wind_lbl.setFixedWidth(185)
        self._sak_wind_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self._sak_wind_slider = PinkParticleSlider(value=int(self._ov._sakura_wind_speed), parent=self, min_val=0, max_val=100)
        self._sak_wind_slider.valueChanged.connect(lambda v: (self._sak_wind_lbl.setText(f"Сила ветра: {v}%"), self._ov._select_sakura_wind_speed(v)))
        wind_row.addWidget(self._sak_wind_lbl)
        wind_row.addWidget(self._sak_wind_slider, stretch=1)
        sak_cnt_lay.addLayout(wind_row)

        def _on_sakura_toggle(ch: bool) -> None:
            self._ov._toggle_sakura_petals(ch)
            self._sak_cnt_box.set_expanded(bool(ch), animated=True)

        _add_toggle_row(
            n_lay,
            "Лепестки сакуры с порывистым ветром",
            "Из-под окна ответа Ауры плавно летят и крутятся лепестки сакуры с живыми порывами ветра.",
            bool(self._ov._sakura_enabled),
            _on_sakura_toggle,
        )
        self._sak_cnt_box.set_expanded(bool(self._ov._sakura_enabled), animated=False)
        n_lay.addWidget(self._sak_cnt_box)

        # Права управления (кто может отдавать команды)
        sec_card, sec_lay = _make_card("Кто может управлять помощницей")
        _add_combo_row(
            sec_lay,
            "Режим доступа в чатах",
            [
                ("owner_only", "Только хозяин (не ведётся на //выкл от чужих)"),
                ("everyone", "Все собеседники (кроме паролей и опасных команд)"),
            ],
            get_access_mode(),
            lambda val: update_settings(access_mode=str(val)),
        )
        _add_divider(sec_lay)
        nick_lbl = QLabel("Имя/ник хозяина в групповых чатах Telegram (через запятую, необязательно)")
        nick_lbl.setObjectName("Hint")
        sec_lay.addWidget(nick_lbl)
        nick_row = QHBoxLayout()
        self._owner_nick_edit = QLineEdit(str(load_settings().get("owner_tg_name", "")))
        self._owner_nick_edit.setPlaceholderText("Например: Имя или @ник")
        save_nick_btn = QPushButton("Сохранить")
        save_nick_btn.setObjectName("MacSecondary")
        save_nick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_nick_btn.clicked.connect(
            lambda: update_settings(owner_tg_name=self._owner_nick_edit.text().strip())
        )
        nick_row.addWidget(self._owner_nick_edit, stretch=1)
        nick_row.addWidget(save_nick_btn)
        sec_lay.addLayout(nick_row)

        res_card, r_lay = _make_card("Потребление ресурсов")
        self._res_lbl = QLabel("Загрузка...")
        self._res_lbl.setObjectName("ResBadge")
        r_lay.addWidget(self._res_lbl)

        pc_card, p_lay = _make_card("Проверка программ на ПК")
        p_hint = QLabel("Повторно просканировать VS Code, FFmpeg, MPV, yt-dlp, микрофон и pyautogui.")
        p_hint.setObjectName("Hint")
        p_hint.setWordWrap(True)
        p_lay.addWidget(p_hint)

        wiz_btn = QPushButton("Открыть мастер проверки ПК…")
        wiz_btn.setObjectName("MacSecondary")
        wiz_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        wiz_btn.clicked.connect(self._ov._open_setup_wizard)
        p_lay.addWidget(wiz_btn)

        desk_btn = QPushButton("Создать ярлык AURA на Рабочем столе (Win / Linux)")
        desk_btn.setObjectName("MacPrimary")
        desk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        desk_btn.clicked.connect(self._on_create_desktop_shortcut)
        p_lay.addWidget(desk_btn)

        debug_card, d_lay = _make_card("Сброс и отладка")
        d_hint = QLabel(
            "Стирает настройки, память (memory.json / memory_old.json), заметки, таймеры и статус первого запуска, "
            "после чего сразу открывает самое первое приветственное окно. Вход в DeepSeek и Telegram сохраняется."
        )
        d_hint.setObjectName("Hint")
        d_hint.setWordWrap(True)
        d_lay.addWidget(d_hint)

        factory_btn = QPushButton("Полный сброс (стереть всё и открыть приветствие)")
        factory_btn.setObjectName("MacDanger")
        factory_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        factory_btn.clicked.connect(self._on_factory_reset_clicked)
        log_row = QHBoxLayout()
        log_row.setSpacing(8)
        open_log_btn = QPushButton("Открыть лог (aura.log)")
        open_log_btn.setObjectName("MacSecondary")
        open_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_log_btn.clicked.connect(self._ov._open_log_file)
        log_row.addWidget(open_log_btn, stretch=1)

        copy_log_btn = QPushButton("Скопировать последние логи")
        copy_log_btn.setObjectName("MacSecondary")
        copy_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_log_btn.clicked.connect(self._on_copy_logs_clicked)
        log_row.addWidget(copy_log_btn, stretch=1)
        d_lay.addLayout(log_row)

        _add_divider(d_lay)
        d_lay.addWidget(factory_btn)

        return _wrap_page("Общие", [name_card, sec_card, res_card, pc_card, debug_card])

    def _on_copy_logs_clicked(self) -> None:
        text = get_recent_logs(max_lines=140)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self._ov._set_bot_text("Скопировала последние логи в буфер обмена!")

    def _on_factory_reset_clicked(self) -> None:
        res = QMessageBox.question(
            self,
            "Полный сброс AURA",
            "Стереть все настройки, память, заметки и таймеры и открыть самое первое приветственное окно?\n\n"
            "Вход в аккаунты DeepSeek и Telegram в Chromium останется нетронутым.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res == QMessageBox.StandardButton.Yes:
            self._ov._factory_reset()

    def _apply_aura_tag(self) -> None:
        raw = self._aura_tag_edit.text().strip()
        if not raw:
            return
        self._ov._select_aura_tag(raw)
        self._ov._set_bot_text(f"Общий тег обновлён: {raw}")

    def _apply_name(self) -> None:
        raw = self._name_edit.text().strip()
        if not raw:
            return
        new_name = set_assistant_name(raw)
        self._ov.input_box.setPlaceholderText(self._ov._get_input_placeholder())
        self._ov._vn_box.refresh_name()
        if hasattr(self._ov, '_name_badge') and self._ov._name_badge:
            self._ov._name_badge.refresh_name()
        self._ov._sync_wake_word()
        self._ov._set_bot_text(f"Теперь меня зовут {new_name}!")

    # --- 2. Модули (с кнопкой + для добавления своих модулей) ---

    def _build_modules_page(self) -> QWidget:
        plus_wrap = QWidget()
        pw_lay = QHBoxLayout(plus_wrap)
        pw_lay.setContentsMargins(0, 0, 0, 0)
        pw_lay.setSpacing(6)
        plus_btn = QPushButton("+ Модуль (.py)")
        plus_btn.setObjectName("PlusBtn")
        plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_btn.clicked.connect(self._open_add_custom_module)
        pw_lay.addWidget(plus_btn)

        folder_btn = QPushButton("+ Папка модуля")
        folder_btn.setObjectName("MacSecondary")
        folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        folder_btn.clicked.connect(self._open_add_custom_module_folder)
        pw_lay.addWidget(folder_btn)

        base_card, b_lay = _make_card("Базовый движок (взаимоисключающий)")
        base_group = QButtonGroup(self)
        base_group.setExclusive(True)
        cur_base = get_base_module()
        for spec in get_modules_by_category("base"):
            rb = QRadioButton(spec.title)
            rb.setChecked(spec.id == cur_base)
            rb.toggled.connect(lambda checked, mid=spec.id: checked and (self._ov._select_base_module(mid), self._local_llm_box.set_expanded(mid == "local_llm", animated=True), self._api_llm_box.set_expanded(mid == "api_llm", animated=True), self._vision_outer_box.set_expanded(mid in ("local_llm", "api_llm"), animated=True)))
            base_group.addButton(rb)
            b_lay.addWidget(rb)
            desc = QLabel(f"    {spec.description}")
            desc.setObjectName("Hint")
            desc.setWordWrap(True)
            b_lay.addWidget(desc)

        cfg = load_custom_api_config()
        self._local_llm_box, loc_box_lay = _make_sub_block()
        _add_divider(loc_box_lay)
        loc_lbl = QLabel("Настройки Локальной LLM (Ollama / LM Studio)")
        loc_lbl.setObjectName("Hint")
        loc_box_lay.addWidget(loc_lbl)
        loc_row = QHBoxLayout()
        loc_row.setSpacing(6)
        self._local_url_edit = QLineEdit(cfg.local_llm_url)
        self._local_url_edit.setPlaceholderText("http://localhost:11434/v1")
        self._local_model_edit = QLineEdit(cfg.local_llm_model)
        self._local_model_edit.setPlaceholderText("Модель (например llama3.2 / qwen2.5)")
        save_loc_btn = QPushButton("Сохранить")
        save_loc_btn.setObjectName("MacPrimary")
        save_loc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_loc_btn.clicked.connect(self._save_llm_api_settings)
        loc_row.addWidget(self._local_url_edit, stretch=2)
        loc_row.addWidget(self._local_model_edit, stretch=1)
        loc_row.addWidget(save_loc_btn)
        loc_box_lay.addLayout(loc_row)
        b_lay.addWidget(self._local_llm_box)

        self._api_llm_box, api_box_lay = _make_sub_block()
        _add_divider(api_box_lay)
        api_lbl = QLabel("Настройки LLM по API (OpenAI-совместимый)")
        api_lbl.setObjectName("Hint")
        api_box_lay.addWidget(api_lbl)
        api_row = QHBoxLayout()
        api_row.setSpacing(6)
        self._api_url_edit = QLineEdit(cfg.llm_url)
        self._api_url_edit.setPlaceholderText("https://api.openai.com/v1")
        self._api_model_edit = QLineEdit(cfg.llm_model)
        self._api_model_edit.setPlaceholderText("Модель (например gpt-4o-mini)")
        api_row.addWidget(self._api_url_edit, stretch=2)
        api_row.addWidget(self._api_model_edit, stretch=1)
        api_box_lay.addLayout(api_row)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self._api_key_edit = QLineEdit(cfg.llm_api_key)
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setPlaceholderText("API-ключ (sk-...)")
        save_llm_btn = QPushButton("Сохранить")
        save_llm_btn.setObjectName("MacPrimary")
        save_llm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_llm_btn.clicked.connect(self._save_llm_api_settings)
        key_row.addWidget(self._api_key_edit, stretch=1)
        key_row.addWidget(save_llm_btn)
        api_box_lay.addLayout(key_row)

        # Быстрый выбор из 3 API-моделей по ПКМ на персонаже
        _add_divider(api_box_lay)
        self._rmb_models_box, rmb_lay = _make_sub_block()

        def _on_rmb_sw_toggle(ch: bool) -> None:
            update_settings(custom_llm_rmb_switcher=bool(ch))
            self._rmb_models_box.set_expanded(bool(ch), animated=True)

        _add_toggle_row(
            api_box_lay,
            "Выбор модели по ПКМ (3 пресета)",
            "Позволяет мгновенно переключаться между 3 моделями прямо в меню ПКМ по персонажу (в меню видны названия моделей).",
            bool(cfg.llm_rmb_switcher),
            _on_rmb_sw_toggle,
        )

        self._api_slot1_edit = QLineEdit(cfg.llm_model_slot_1 or cfg.llm_model)
        self._api_slot1_edit.setPlaceholderText("Модель 1 (основная, напр. qwen4-35b-a3b-256k)")
        self._api_slot2_edit = QLineEdit(cfg.llm_model_slot_2)
        self._api_slot2_edit.setPlaceholderText("Модель 2 (напр. deepseek-v4.1-flash-1214)")
        self._api_slot3_edit = QLineEdit(cfg.llm_model_slot_3)
        self._api_slot3_edit.setPlaceholderText("Модель 3 (напр. claude-sonnet-5.6)")

        for idx_s, ed_s in enumerate((self._api_slot1_edit, self._api_slot2_edit, self._api_slot3_edit), start=1):
            srow = QHBoxLayout()
            srow.setSpacing(8)
            slbl = QLabel(f"Слот {idx_s}:")
            slbl.setFixedWidth(56)
            slbl.setStyleSheet("font-size: 12px; color: #FFD6EB; font-weight: 600;")
            srow.addWidget(slbl)
            srow.addWidget(ed_s, stretch=1)
            rmb_lay.addLayout(srow)

        _add_toggle_row(
            rmb_lay,
            "При старте всегда включать модель из слота 1",
            "По умолчанию включено: даже если ты переключалась на дорогую модель, при следующем запуске снова будет базовая модель 1.",
            bool(cfg.llm_always_start_slot_1),
            lambda ch: update_settings(custom_llm_always_start_slot_1=bool(ch)),
        )
        save_slots_btn = QPushButton("Сохранить модели для ПКМ")
        save_slots_btn.setObjectName("MacPrimary")
        save_slots_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_slots_btn.clicked.connect(self._save_llm_api_settings)
        rmb_lay.addWidget(save_slots_btn)

        self._rmb_models_box.set_expanded(bool(cfg.llm_rmb_switcher), animated=False)
        api_box_lay.addWidget(self._rmb_models_box)
        b_lay.addWidget(self._api_llm_box)

        # Отдельная Vision-модель для скриншотов и фото (экономия бюджета + общая история без base64)
        self._vision_outer_box, vis_out_lay = _make_sub_block()
        _add_divider(vis_out_lay)
        self._vision_fields_box, vis_f_lay = _make_sub_block()

        def _on_vis_toggle(ch: bool) -> None:
            update_settings(vision_model_enabled=bool(ch))
            self._vision_fields_box.set_expanded(bool(ch), animated=True)

        _add_toggle_row(
            vis_out_lay,
            "Отдельная Vision-модель для скриншотов и фото",
            "Текст обрабатывает дешёвая/локальная модель, а картинки и скрины — указанная Vision-модель (в общую историю сохраняется только текст без base64).",
            bool(cfg.vision_enabled),
            _on_vis_toggle,
        )
        v_row1 = QHBoxLayout()
        v_row1.setSpacing(6)
        self._vis_url_edit = QLineEdit(cfg.vision_url)
        self._vis_url_edit.setPlaceholderText("Vision URL (пусто = как у основной, напр. https://openrouter.ai/api/v1)")
        self._vis_model_edit = QLineEdit(cfg.vision_model)
        self._vis_model_edit.setPlaceholderText("Vision модель (напр. gemini-2.5-flash / gpt-4o-mini)")
        v_row1.addWidget(self._vis_url_edit, stretch=2)
        v_row1.addWidget(self._vis_model_edit, stretch=1)
        vis_f_lay.addLayout(v_row1)

        v_row2 = QHBoxLayout()
        v_row2.setSpacing(6)
        self._vis_key_edit = QLineEdit(cfg.vision_api_key)
        self._vis_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._vis_key_edit.setPlaceholderText("Vision API-ключ (оставь пустым, если ключ тот же)")
        save_vis_btn = QPushButton("Сохранить")
        save_vis_btn.setObjectName("MacPrimary")
        save_vis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_vis_btn.clicked.connect(self._save_llm_api_settings)
        v_row2.addWidget(self._vis_key_edit, stretch=1)
        v_row2.addWidget(save_vis_btn)
        vis_f_lay.addLayout(v_row2)

        self._vision_fields_box.set_expanded(bool(cfg.vision_enabled), animated=False)
        vis_out_lay.addWidget(self._vision_fields_box)
        _add_divider(vis_out_lay)
        _add_toggle_row(
            vis_out_lay,
            "Native OpenAI Tool Calling (JSON-схемы инструментов)",
            "Для API / Local LLM: передаёт строгие JSON-схемы инструментов (tools) с валидацией аргументов. Если модель не поддерживает tools — автоматический откат на теговый режим.",
            bool(cfg.llm_native_tools),
            lambda ch: update_settings(custom_llm_native_tools=bool(ch)),
        )
        b_lay.addWidget(self._vision_outer_box)

        self._local_llm_box.set_expanded(cur_base == "local_llm", animated=False)
        self._api_llm_box.set_expanded(cur_base == "api_llm", animated=False)
        self._vision_outer_box.set_expanded(cur_base in ("local_llm", "api_llm"), animated=False)

        # Плавный поиск по модулям и #хештегам
        search_card, sr_lay = _make_card("Поиск модулей по названию и #хештегам")
        sr_row = QHBoxLayout()
        sr_row.setSpacing(8)
        self._mod_search_edit = QLineEdit()
        self._mod_search_edit.setPlaceholderText("Начни вводить: тг, ск, голос, гит, hud, pdf, календарь, #бот…")
        self._mod_search_edit.textChanged.connect(self._on_module_search_changed)
        clr_sr = QPushButton("Сброс")
        clr_sr.setObjectName("MacSecondary")
        clr_sr.setCursor(Qt.CursorShape.PointingHandCursor)
        clr_sr.clicked.connect(self._mod_search_edit.clear)
        sr_row.addWidget(self._mod_search_edit, stretch=1)
        sr_row.addWidget(clr_sr)
        sr_lay.addLayout(sr_row)

        all_extras = get_modules_by_category("extra")
        spec_by_id = {m.id: m for m in all_extras}
        # Подмодули Telegram живут внутри вкладки «Telegram», поэтому в общем списке их не дублируем
        sub_tg_skip = set(TELEGRAM_MODULE_IDS) - {"telegram"}

        self._mod_search_groups: list[tuple[CollapsibleSubBlock, list[tuple[CollapsibleSubBlock, str]]]] = []
        placed_ids: set[str] = set()
        theme_wrappers: list[QWidget] = []

        def _make_module_row_block(mid: str, title: str, desc: str) -> tuple[CollapsibleSubBlock, str]:
            tags = _MODULE_HASHTAGS.get(mid, f"#{mid}")
            blk = CollapsibleSubBlock(expanded=True, parent=self)
            row_lay = blk.content_layout
            row_lay.setContentsMargins(0, 4, 0, 4)
            row_lay.setSpacing(3)
            _add_toggle_row(
                row_lay,
                title,
                f"{desc}\n{tags}",
                is_module_enabled(mid),
                lambda checked, m_id=mid: self._on_module_toggled(m_id, checked),
            )
            _add_divider(row_lay)
            hay = f"{mid} {title} {desc} {tags}".lower()
            return blk, hay

        for _theme_key, theme_title, mod_ids in _MODULE_THEMES:
            group_entries: list[tuple[CollapsibleSubBlock, str]] = []
            card_w, card_lay = _make_card(f"✦ {theme_title}")
            for mid in mod_ids:
                if mid in sub_tg_skip or mid in placed_ids:
                    continue
                if mid == "telegram":
                    blk, hay = _make_module_row_block(
                        "telegram",
                        "Telegram (все функции: чат, группы, голосовые, файлы, наблюдатель)",
                        "Один общий модуль Telegram Web. Все подмодули и автоответ настраиваются во вкладке «Telegram» слева.",
                    )
                    group_entries.append((blk, hay))
                    card_lay.addWidget(blk)
                    placed_ids.add(mid)
                elif mid in spec_by_id:
                    sp = spec_by_id[mid]
                    blk, hay = _make_module_row_block(sp.id, sp.title, sp.description)
                    group_entries.append((blk, hay))
                    card_lay.addWidget(blk)
                    placed_ids.add(mid)

            if group_entries:
                grp_wrap = CollapsibleSubBlock(expanded=True, parent=self)
                grp_wrap.content_layout.setContentsMargins(0, 0, 0, 0)
                grp_wrap.content_layout.addWidget(card_w)
                self._mod_search_groups.append((grp_wrap, group_entries))
                theme_wrappers.append(grp_wrap)

        # Любые оставшиеся extra-модули, не попавшие в тематики
        leftover_entries: list[tuple[CollapsibleSubBlock, str]] = []
        leftover_card, lo_lay = _make_card("✦ Прочие модули")
        for sp in all_extras:
            if sp.id in placed_ids or sp.id in sub_tg_skip:
                continue
            blk, hay = _make_module_row_block(sp.id, sp.title, sp.description)
            leftover_entries.append((blk, hay))
            lo_lay.addWidget(blk)
            placed_ids.add(sp.id)
        if leftover_entries:
            lo_wrap = CollapsibleSubBlock(expanded=True, parent=self)
            lo_wrap.content_layout.setContentsMargins(0, 0, 0, 0)
            lo_wrap.content_layout.addWidget(leftover_card)
            self._mod_search_groups.append((lo_wrap, leftover_entries))
            theme_wrappers.append(lo_wrap)

        # Карточка пользовательских модулей (оставляем нетронутой и без тематик!)
        custom_card, c_lay = _make_card("Пользовательские модули (modules/custom)")
        self._custom_list_layout = QVBoxLayout()
        self._custom_list_layout.setSpacing(8)
        c_lay.addLayout(self._custom_list_layout)
        self._rebuild_custom_modules_list()

        paid_card, p_lay = _make_card("Расширенные модули и мини-игры")
        self._paid_list_layout = QVBoxLayout()
        self._paid_list_layout.setSpacing(8)
        p_lay.addLayout(self._paid_list_layout)
        self._rebuild_paid_modules_list()
        self._pp_blur_box, pp_lay = _make_sub_block()
        _add_divider(pp_lay)
        _add_toggle_row(
            pp_lay,
            "Пинг-Понг: размывать фон во время игры",
            "Если включено — рабочий стол мягко блюрится позади поля; если выключено — игра полностью прозрачна поверх приложений.",
            is_pingpong_blur_enabled(),
            set_pingpong_blur_enabled,
        )
        self._pp_blur_box.set_expanded(is_module_enabled("game_pingpong"), animated=False)
        p_lay.addWidget(self._pp_blur_box)

        return _wrap_page(
            "Модули",
            [search_card, base_card, *theme_wrappers, custom_card, paid_card],
            header_extra=plus_wrap,
        )

    def _on_module_search_changed(self, raw_query: str) -> None:
        tokens = [t.lstrip("#") for t in (raw_query or "").strip().lower().split() if t.lstrip("#")]
        for grp_wrap, entries in getattr(self, "_mod_search_groups", []):
            any_hit = False
            for row_blk, hay in entries:
                matched = (not tokens) or all(tok in hay for tok in tokens)
                if matched:
                    any_hit = True
                row_blk.set_expanded(matched, animated=True)
            grp_wrap.set_expanded(any_hit, animated=True)

    def _rebuild_custom_modules_list(self) -> None:
        if self._custom_list_layout is None:
            return
        while self._custom_list_layout.count():
            item = self._custom_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    sw = sub.takeAt(0).widget()
                    if sw is not None:
                        sw.deleteLater()

        broken = get_broken_custom_modules()
        for err_item in broken:
            err_box = QFrame()
            err_box.setStyleSheet(
                "QFrame { background-color: rgba(255, 69, 58, 28); border: 1px solid rgba(255, 95, 86, 130); border-radius: 10px; }"
            )
            eb_lay = QVBoxLayout(err_box)
            eb_lay.setContentsMargins(10, 8, 10, 8)
            eb_lay.setSpacing(2)
            et = QLabel(f"Ошибка модуля: {err_item['file']}")
            et.setStyleSheet("font-size: 12px; font-weight: 700; color: #FF8A85;")
            ed = QLabel(err_item["error"])
            ed.setWordWrap(True)
            ed.setStyleSheet("font-size: 11px; color: #FFD1D0;")
            eb_lay.addWidget(et)
            eb_lay.addWidget(ed)
            self._custom_list_layout.addWidget(err_box)

        customs = get_modules_by_category("custom")
        if not customs and not broken:
            empty = QLabel("Пока нет своих модулей — нажми «+ Подключить модуль (.py)» справа сверху. Название, описание, инструкция и настройки берутся прямо из файла модуля.")
            empty.setObjectName("Hint")
            empty.setWordWrap(True)
            self._custom_list_layout.addWidget(empty)
            return

        for idx, spec in enumerate(customs):
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel(spec.title)
            t.setStyleSheet("font-size: 12.5px; color: #FFFFFF; font-weight: 600;")
            col.addWidget(t)
            s = QLabel(spec.description)
            s.setObjectName("Hint")
            s.setWordWrap(True)
            col.addWidget(s)
            row.addLayout(col, stretch=1)

            del_btn = QPushButton("Удалить")
            del_btn.setObjectName("MiniDel")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _c, mid=spec.id: self._delete_custom_module(mid))
            row.addWidget(del_btn)

            sw = MacToggleSwitch(checked=is_module_enabled(spec.id))
            sw.toggled.connect(lambda checked, mid=spec.id: self._on_module_toggled(mid, checked))
            row.addWidget(sw)

            self._custom_list_layout.addWidget(row_w)
            if idx < len(customs) - 1:
                div = QFrame()
                div.setObjectName("Divider")
                self._custom_list_layout.addWidget(div)


    def _rebuild_paid_modules_list(self) -> None:
        if not hasattr(self, "_paid_list_layout"):
            return
        while self._paid_list_layout.count():
            item = self._paid_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        paid_list = get_modules_by_category("paid")
        for idx, spec in enumerate(paid_list):
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel(f"★ {spec.title}")
            t.setStyleSheet("font-size: 12.5px; color: #FFFFFF; font-weight: 600;")
            col.addWidget(t)
            s = QLabel(spec.description)
            s.setObjectName("Hint")
            s.setWordWrap(True)
            col.addWidget(s)
            row.addLayout(col, stretch=1)

            if spec.is_stub:
                sw = MacToggleSwitch(checked=False)
                sw.setEnabled(False)
                row.addWidget(sw)
            elif not is_paid_unlocked(spec.id):
                buy_btn = QPushButton("Купить")
                buy_btn.setObjectName("PlusBtn")
                buy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                buy_btn.clicked.connect(lambda _c, mid=spec.id: self._on_buy_paid_module(mid))
                row.addWidget(buy_btn)
            else:
                if spec.id in ("game_pingpong", "game_blackjack"):
                    play_btn = QPushButton("Играть!")
                    play_btn.setObjectName("MacPrimary")
                    play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    play_btn.clicked.connect(lambda _c, mid=spec.id: self._ov._launch_game_module(mid))
                    row.addWidget(play_btn)
                sw = MacToggleSwitch(checked=is_module_enabled(spec.id))
                sw.toggled.connect(lambda checked, mid=spec.id: self._on_module_toggled(mid, checked))
                row.addWidget(sw)

            self._paid_list_layout.addWidget(row_w)
            if idx < len(paid_list) - 1:
                div = QFrame()
                div.setObjectName("Divider")
                self._paid_list_layout.addWidget(div)

    def _on_buy_paid_module(self, mod_id: str) -> None:
        if unlock_paid_module(mod_id):
            self._rebuild_paid_modules_list()
            self._ov._refresh_module_ui()
            self._ov.set_emotion("happy")
            self._ov._set_bot_text("Модуль разблокирован! Можно играть прямо сейчас ♡")

    def _open_add_custom_module_folder(self) -> None:
        dir_path = QFileDialog.getExistingDirectory(
            self,
            "Подключить папку с модулем (вместе с JSON)",
            str(USER_MODULES_DIR),
        )
        if not dir_path:
            return
        ok, msg, spec = install_custom_module_folder(dir_path)
        if ok:
            self._rebuild_custom_modules_list()
            if spec and spec.settings_schema and spec.id not in self._dynamic_nav:
                self._register_custom_dynamic_tab(spec)
            self._sync_dynamic_tabs(animated=True)
            self._ov._refresh_module_ui()
            QMessageBox.information(self, "Папка модуля подключена", msg)
        else:
            QMessageBox.warning(self, "Ошибка подключения", msg)

    def _open_add_custom_module(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Подключить самостоятельный модуль (.py)",
            str(USER_MODULES_DIR),
            "Python Modules (*.py)",
        )
        if not file_path:
            return
        ok, msg, spec = install_custom_module_file(file_path)
        if ok:
            self._rebuild_custom_modules_list()
            if spec and spec.settings_schema and spec.id not in self._dynamic_nav:
                self._register_custom_dynamic_tab(spec)
            self._sync_dynamic_tabs(animated=True)
            self._ov._refresh_module_ui()
            QMessageBox.information(self, "Модуль подключён", msg)
        else:
            QMessageBox.warning(self, "Ошибка подключения", msg)


    def _save_llm_api_settings(self) -> None:
        cfg = load_custom_api_config()
        cfg.local_llm_url = self._local_url_edit.text().strip()
        cfg.local_llm_model = self._local_model_edit.text().strip()
        cfg.llm_url = self._api_url_edit.text().strip()
        cfg.llm_model = self._api_model_edit.text().strip()
        cfg.llm_api_key = self._api_key_edit.text().strip()
        if hasattr(self, "_vis_url_edit"):
            cfg.vision_url = self._vis_url_edit.text().strip()
            cfg.vision_model = self._vis_model_edit.text().strip()
            cfg.vision_api_key = self._vis_key_edit.text().strip()
        if hasattr(self, "_api_slot1_edit"):
            cfg.llm_model_slot_1 = self._api_slot1_edit.text().strip()
            cfg.llm_model_slot_2 = self._api_slot2_edit.text().strip()
            cfg.llm_model_slot_3 = self._api_slot3_edit.text().strip()
        save_custom_api_config(cfg)
        self._ov._set_bot_text("Настройки ядра ИИ сохранены!")

    def _delete_custom_module(self, mod_id: str) -> None:
        ok, _msg = remove_custom_module(mod_id)
        if ok:
            self._rebuild_custom_modules_list()
            self._ov._refresh_module_ui()

    # --- 3. Голос (TTS / RVC) ---

    def _build_voice_page(self) -> QWidget:
        cfg_v = load_custom_api_config()
        raw_vm = str(load_settings().get("voice_engine_mode", cfg_v.voice_mode) or "local").strip().lower()
        cur_vmode = raw_vm if raw_vm in ("local", "voxra", "api") else "local"
        tts_card, t_lay = _make_card("Синтез речи и выбор способа озвучки")

        self._voice_body_box, vb_lay = _make_sub_block()
        self._voice_local_box, vl_lay = _make_sub_block()
        self._voice_voxra_box, vx_lay = _make_sub_block()
        self._voice_api_box, va_lay = _make_sub_block()

        def _on_voice_on_toggle(checked: bool) -> None:
            self._set_voice_enabled(checked)
            self._voice_body_box.set_expanded(bool(checked), animated=True)

        _add_toggle_row(
            t_lay,
            "Включить озвучку",
            "Отключает или включает голос помощницы.",
            not self._ov._voice_muted,
            _on_voice_on_toggle,
        )

        _add_divider(vb_lay)

        def _on_vmode_change(val) -> None:
            m = str(val)
            update_settings(voice_engine_mode=m, voxra_autostart=(m == "voxra"))
            self._voice_local_box.set_expanded(m == "local", animated=True)
            self._voice_voxra_box.set_expanded(m == "voxra", animated=True)
            self._voice_api_box.set_expanded(m == "api", animated=True)
            if m == "voxra":
                self._sync_and_start_voxra_async()

        _add_combo_row(
            vb_lay,
            "Способ озвучки",
            [
                ("local", "Локальный синтез (Silero TTS / RVC v2)"),
                ("voxra", "VOXRA Studio (автозапуск в фоне + авто-API)"),
                ("api", "Свой TTS API (OpenAI-совместимый)"),
            ],
            cur_vmode,
            _on_vmode_change,
        )
        _add_divider(vb_lay)
        _add_combo_row(
            vb_lay,
            "Громкость голоса",
            [(v, f"{v}%") for v in (20, 40, 60, 80, 100)],
            self._ov._voice_volume,
            self._ov._select_voice_volume,
        )

        # Локальные настройки (Silero / RVC)
        _add_divider(vl_lay)
        _add_combo_row(
            vl_lay,
            "Пресет голоса",
            self._ov.worker.get_voice_presets(),
            self._ov._current_preset,
            self._ov._select_preset,
        )
        _add_divider(vl_lay)
        _add_combo_row(
            vl_lay,
            "Тон RVC (pitch)",
            [(p, f"{p:+d}") for p in (-4, -2, 0, 2, 4, 6, 8)],
            self._ov._rvc_pitch,
            self._ov._select_rvc_pitch,
        )
        _add_divider(vl_lay)
        _add_toggle_row(
            vl_lay,
            "Аудио-эффекты эмоций",
            "Лёгкая эквализация под настроение (радость, смущение, любовь).",
            self._ov._emotion_fx,
            self._ov._toggle_emotion_fx,
        )
        _add_divider(vl_lay)
        rvc_btn = QPushButton("Открыть папку голосов (assets/rvc)")
        rvc_btn.setObjectName("MacSecondary")
        rvc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rvc_btn.clicked.connect(self._ov._open_rvc_dir)
        vl_lay.addWidget(rvc_btn)

        react_btn = QPushButton("Открыть папку звуковых реакций (assets/reactions: смех и ня)")
        react_btn.setObjectName("MacSecondary")
        react_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        react_btn.clicked.connect(self._ov._open_reactions_dir)
        vl_lay.addWidget(react_btn)

        clr_cache_btn = QPushButton("Очистить кэш аудиофраз (tts_cache)")
        clr_cache_btn.setObjectName("MacSecondary")
        clr_cache_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clr_cache_btn.clicked.connect(self._ov._clear_tts_cache)
        vl_lay.addWidget(clr_cache_btn)

        # Настройки API голоса
        _add_divider(va_lay)
        vapi_lbl = QLabel("Настройки голоса по API (/v1/audio/speech)")
        vapi_lbl.setObjectName("Hint")
        va_lay.addWidget(vapi_lbl)

        self._vapi_url = QLineEdit(cfg_v.voice_url)
        self._vapi_url.setPlaceholderText("https://api.openai.com/v1/audio/speech")
        va_lay.addWidget(self._vapi_url)

        vrow2 = QHBoxLayout()
        vrow2.setSpacing(6)
        self._vapi_key = QLineEdit(cfg_v.voice_api_key)
        self._vapi_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._vapi_key.setPlaceholderText("API-ключ голоса")
        self._vapi_model = QLineEdit(cfg_v.voice_model)
        self._vapi_model.setPlaceholderText("tts-1")
        self._vapi_name = QLineEdit(cfg_v.voice_name)
        self._vapi_name.setPlaceholderText("nova")
        save_vapi = QPushButton("Сохранить")
        save_vapi.setObjectName("MacPrimary")
        save_vapi.setCursor(Qt.CursorShape.PointingHandCursor)
        save_vapi.clicked.connect(self._save_voice_api_settings)
        vrow2.addWidget(self._vapi_key, stretch=2)
        vrow2.addWidget(self._vapi_model, stretch=1)
        vrow2.addWidget(self._vapi_name, stretch=1)
        vrow2.addWidget(save_vapi)
        va_lay.addLayout(vrow2)

        # Настройки VOXRA Studio (автозапуск в фоне и автоподхват API)
        _add_divider(vx_lay)
        vx_info = QLabel(
            "При старте AURA автоматически подхватывает ключ и порт из VOXRA/data/settings.json "
            "и запускает API-сервер VOXRA в фоне (без открытия окна студии). При выходе из AURA сервер сам останавливается."
        )
        vx_info.setObjectName("Hint")
        vx_info.setWordWrap(True)
        vx_lay.addWidget(vx_info)

        det_dir = detect_voxra_dir()
        vx_dir_row = QHBoxLayout()
        vx_dir_row.setSpacing(6)
        self._voxra_dir_edit = QLineEdit(str(det_dir) if det_dir else str(load_settings().get("voxra_dir", "")))
        self._voxra_dir_edit.setPlaceholderText("Путь к папке VOXRA (например /home/user/Work/Me/VOXRA)")
        pick_vx = QPushButton("Выбрать…")
        pick_vx.setObjectName("MacSecondary")
        pick_vx.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_vx.clicked.connect(self._pick_voxra_dir)
        vx_dir_row.addWidget(self._voxra_dir_edit, stretch=1)
        vx_dir_row.addWidget(pick_vx)
        vx_lay.addLayout(vx_dir_row)

        host_vx, port_vx, _k_vx = get_voxra_endpoint_info(det_dir)
        self._voxra_status_lbl = QLabel(f"VOXRA API: проверка (http://{host_vx}:{port_vx})…")

        def _bg_voxra_chk(h=host_vx, p=port_vx) -> None:
            up = check_voxra_health(h, p, timeout=0.5)
            txt = f"VOXRA API: ● Активен (http://{h}:{p})" if up else f"VOXRA API: ○ Не запущен (http://{h}:{p})"
            QTimer.singleShot(0, lambda t=txt: hasattr(self, "_voxra_status_lbl") and self._voxra_status_lbl.setText(t))

        threading.Thread(target=_bg_voxra_chk, daemon=True).start()
        self._voxra_status_lbl.setObjectName("ResBadge")
        vx_lay.addWidget(self._voxra_status_lbl)

        vx_btn_row = QHBoxLayout()
        vx_btn_row.setSpacing(8)
        vx_conn_btn = QPushButton("Подключить и запустить VOXRA в фоне")
        vx_conn_btn.setObjectName("MacPrimary")
        vx_conn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        vx_conn_btn.clicked.connect(self._sync_and_start_voxra_async)
        vx_btn_row.addWidget(vx_conn_btn, stretch=1)
        vx_lay.addLayout(vx_btn_row)

        self._voice_local_box.set_expanded(cur_vmode == "local", animated=False)
        self._voice_voxra_box.set_expanded(cur_vmode == "voxra", animated=False)
        self._voice_api_box.set_expanded(cur_vmode == "api", animated=False)
        vb_lay.addWidget(self._voice_local_box)
        vb_lay.addWidget(self._voice_voxra_box)
        vb_lay.addWidget(self._voice_api_box)

        self._voice_body_box.set_expanded(not self._ov._voice_muted, animated=False)
        t_lay.addWidget(self._voice_body_box)

        return _wrap_page("Голос (TTS / RVC)", [tts_card])

    def _pick_voxra_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Выбери папку проекта VOXRA")
        if d:
            self._voxra_dir_edit.setText(d)
            update_settings(voxra_dir=d)
            self._sync_and_start_voxra_async()

    def _sync_and_start_voxra_async(self) -> None:
        from pathlib import Path as _P
        raw_d = self._voxra_dir_edit.text().strip() if hasattr(self, "_voxra_dir_edit") else ""
        root = _P(raw_d).expanduser() if raw_d else detect_voxra_dir()
        if hasattr(self, "_voxra_status_lbl"):
            self._voxra_status_lbl.setText("VOXRA API: Подключаюсь и поднимаю сервер в фоне…")

        def _bg() -> None:
            ok_s, msg_s = sync_voxra_api_settings(root, set_mode_voxra=True)
            if not ok_s:
                QTimer.singleShot(0, lambda m=msg_s: hasattr(self, "_voxra_status_lbl") and self._voxra_status_lbl.setText(f"VOXRA API: {m}"))
                return
            ok_r, msg_r = start_voxra_background(root, wait_sec=14.0)
            QTimer.singleShot(0, lambda ok=ok_r, m=msg_r: (
                hasattr(self, "_voxra_status_lbl") and self._voxra_status_lbl.setText(f"VOXRA API: {'● ' if ok else '○ '}{m}"),
                self._ov._set_bot_text(m),
            ))

        threading.Thread(target=_bg, daemon=True).start()

    def _save_voice_api_settings(self) -> None:
        cfg = load_custom_api_config()
        cfg.voice_url = self._vapi_url.text().strip()
        cfg.voice_api_key = self._vapi_key.text().strip()
        cfg.voice_model = self._vapi_model.text().strip() or "tts-1"
        cfg.voice_name = self._vapi_name.text().strip() or "nova"
        save_custom_api_config(cfg)
        self._ov._set_bot_text("Настройки API голоса сохранены!")

    def _set_voice_enabled(self, enabled: bool) -> None:
        self._ov._voice_muted = not bool(enabled)
        self._ov.worker.set_muted(self._ov._voice_muted)

    # --- 4. Музыка и YouTube ---

    def _build_media_page(self) -> QWidget:
        card, lay = _make_card("Музыка, YouTube и SoundCloud")
        mvol_row = QHBoxLayout()
        mvol_row.setSpacing(10)
        self._media_vol_lbl = QLabel(f"Общая громкость: {self._ov._music_volume}%")
        self._media_vol_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self._media_vol_slider = PinkParticleSlider(value=int(self._ov._music_volume), parent=self)
        self._media_vol_slider.valueChanged.connect(lambda v: event_bus.on_music_volume_changed.emit(int(v)))
        self._media_vol_slider.sliderReleased.connect(self._ov._select_music_volume)
        mvol_row.addWidget(self._media_vol_lbl)
        mvol_row.addWidget(self._media_vol_slider, stretch=1)
        lay.addLayout(mvol_row)
        _add_divider(lay)

        self._yt_local_box, ytl_lay = _make_sub_block()
        self._yt_win_box, ytw_lay = _make_sub_block()

        def _sync_yt_vis() -> None:
            is_local_yt = self._ov._yt_player in ("ffplay", "mpv")
            self._yt_local_box.set_expanded(is_local_yt, animated=self.isVisible())
            self._yt_win_box.set_expanded(is_local_yt and (not self._ov._yt_audio_only), animated=self.isVisible())

        def _on_yt_player(val) -> None:
            self._ov._select_yt_player(str(val))
            _sync_yt_vis()

        def _on_yt_audio(ch: bool) -> None:
            self._ov._toggle_yt_audio_only(ch)
            _sync_yt_vis()

        _add_combo_row(
            lay,
            "YouTube плеер",
            [
                ("browser", "Браузер (сразу видео, рекомендуется для Windows)"),
                ("ffplay", "ffplay (мини-окно)"),
                ("mpv", "mpv (лёгкое окно)"),
            ],
            self._ov._yt_player,
            _on_yt_player,
        )

        _add_divider(ytl_lay)
        _add_toggle_row(
            ytl_lay,
            "YouTube: только звук",
            "Воспроизводить только аудио без окна видео (для ffplay / mpv).",
            self._ov._yt_audio_only,
            _on_yt_audio,
        )
        _add_divider(ytw_lay)
        _add_combo_row(
            ytw_lay,
            "Размер мини-окна YouTube",
            [(s, s) for s in ("480x270", "640x360", "854x480", "1280x720")],
            self._ov._yt_window_size,
            self._ov._select_yt_window_size,
        )
        ytl_lay.addWidget(self._yt_win_box)
        lay.addWidget(self._yt_local_box)
        _sync_yt_vis()

        _add_divider(lay)
        _add_combo_row(
            lay,
            "Куки браузера для yt-dlp",
            [
                ("firefox", "Firefox"),
                ("chrome", "Chrome"),
                ("edge", "Edge"),
                ("chromium", "Chromium"),
                ("opera", "Opera"),
                ("brave", "Brave"),
                ("", "Выключено"),
            ],
            self._ov._yt_cookies_browser,
            self._ov._select_yt_cookies_browser,
        )
        return _wrap_page("Музыка и YouTube", [card])

    # --- 5. Память ---

    def _build_memory_page(self) -> QWidget:
        mem_card, m_lay = _make_card("Долгосрочная память и сохранённые ссылки")
        self._mem_rem_box, mr_lay = _make_sub_block()
        _add_divider(mr_lay)
        _add_combo_row(
            mr_lay,
            "Повтор инструкций и памяти",
            [(n, f"Каждые {n} сообщ.") for n in (2, 3, 5, 7, 10)],
            self._ov._remind_every,
            self._ov._select_remind_every,
        )
        _add_toggle_row(
            m_lay,
            "Долгосрочная память (memory.json)",
            "Помощница запоминает факты, команды // и ссылки на твои страницы (например TikTok, GitHub) и открывает их по просьбе.",
            self._ov._memory_enabled,
            lambda ch: (self._ov._toggle_memory_enabled(ch), self._mem_rem_box.set_expanded(bool(ch), animated=True)),
        )
        self._mem_rem_box.set_expanded(bool(self._ov._memory_enabled), animated=False)
        m_lay.addWidget(self._mem_rem_box)

        slot_card, sl_lay = _make_card("Ячейки памяти (1 / 2 / 3)")
        sl_hint = QLabel(
            "У каждой ячейки свой отдельный memory.json, заметки, таймеры, сценарии и свой чат в DeepSeek "
            "(«Чат с Аурой 1 / 2 / 3»). При очистке ячейки старый чат переименовывается в случайный #хэш."
        )
        sl_hint.setObjectName("Hint")
        sl_hint.setWordWrap(True)
        sl_lay.addWidget(sl_hint)
        _add_divider(sl_lay)
        _add_combo_row(
            sl_lay,
            "Активная ячейка памяти",
            [(i, f"Ячейка #{i} (Чат с {get_assistant_name()} {i})") for i in range(1, MEMORY_SLOTS_COUNT + 1)],
            get_active_memory_slot(),
            self._on_memory_slot_selected,
        )

        actions_card, a_lay = _make_card("Управление текущей ячейкой")
        buttons = [
            ("Новый чат DeepSeek (факты ячейки сохранятся)", "MacPrimary", self._ov._on_reset_memory),
            ("Открыть memory.json текущей ячейки", "MacSecondary", self._ov._open_memory_file),
            ("Открыть глобальную память (global_memory.json — общая для всех чатов)", "MacSecondary", self._ov._open_global_memory_file),
            ("Стереть память ячейки (чат → #хэш и начать заново)", "MacDanger", self._ov._clear_current_slot_memory),
        ]
        for title, obj_name, fn in buttons:
            btn = QPushButton(title)
            btn.setObjectName(obj_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(fn)
            a_lay.addWidget(btn)

        return _wrap_page("Память", [slot_card, mem_card, actions_card])

    def _on_memory_slot_selected(self, slot: int) -> None:
        self._ov._switch_memory_slot(int(slot))
        event_bus.on_memory_slot_changed.emit(int(slot))

    # --- 6. Экран и Интерфейс ---

    def _build_ui_page(self) -> QWidget:
        card, lay = _make_card("Оверлей, скриншоты и браузер")
        _add_combo_row(
            lay,
            "Стиль интерфейса",
            [
                ("vn_pixel", "Пиксельный розовый VN (по умолчанию)"),
                ("neko_pixel", "Пиксельный Неко (Котик)"),
                ("cyber_mono", "Пиксельный Монохром / Терминал"),
                ("classic", "Классический тёмный (macOS)"),
            ],
            self._ov._chat_style,
            self._ov._select_chat_style,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Скрывать окно чата (поле ввода)",
            "По умолчанию включено: строка ввода под ответом скрывается сама и появляется при наведении или клике на персонажа.",
            self._ov._autohide_chat_input,
            self._ov._toggle_autohide_chat_input,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Показывать кнопки скриншота («глазик» и «фотоаппарат»)",
            "Выключи, если используешь текстовую LLM по API без Vision-модели и не хочешь случайно отправлять скриншоты.",
            bool(load_settings().get("show_screen_buttons", True)),
            self._ov._toggle_screen_buttons,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Кастомное меню по ПКМ (в стиле скина)",
            "Красивое пиксельное/тематическое меню при правом клике по персонажу (под каждый из 4 скинов своё). Выключи для стандартного меню.",
            bool(load_settings().get("custom_context_menu", True)),
            lambda ch: update_settings(custom_context_menu=bool(ch)),
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Задержка фотоаппарата (скрин с задержкой)",
            [(s, f"{s} сек") for s in (1, 2, 3, 5, 8, 10)],
            self._ov._delayed_screen_sec,
            self._ov._select_delayed_screen_sec,
        )

        _add_divider(lay)
        self._watch_int_box, wi_lay = _make_sub_block()
        _add_divider(wi_lay)
        _add_combo_row(
            wi_lay,
            "Интервал наблюдения",
            [(m, f"{m} минут") for m in (2, 5, 10, 15, 30)],
            self._ov._watch_interval_min,
            self._ov._select_watch_interval,
        )
        _add_toggle_row(
            lay,
            "Режим наблюдения",
            "Периодически смотрит экран и коротко комментирует, чем ты занят.",
            self._ov._watch_mode,
            lambda ch: (self._ov._toggle_watch_mode(ch), self._watch_int_box.set_expanded(bool(ch), animated=True)),
        )
        self._watch_int_box.set_expanded(bool(self._ov._watch_mode), animated=False)
        lay.addWidget(self._watch_int_box)
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Показывать браузер (Chromium)",
            "Включи, чтобы войти в DeepSeek / Telegram или пройти капчу.",
            self._ov._show_browser,
            self._ov._toggle_show_browser,
        )
        return _wrap_page("Экран и Интерфейс", [card])

    # ==========================================================
    # ДИНАМИЧЕСКИЕ РАЗДЕЛЫ МОДУЛЕЙ (появляются при включении)
    # ==========================================================

    def _build_wedding_page(self) -> QWidget:
        card, lay = _make_card("Модуль «Свадьба ♡»")
        status_txt = (
            "Статус: вы женаты ♡ — нежный режим активен!"
            if is_married()
            else "Статус: ожидает предложения 💍 — нажми ПКМ по персонажу → «Сделать предложение 💍» (одноразовая кнопка)."
        )
        self._wedding_status_lbl = QLabel(status_txt)
        self._wedding_status_lbl.setObjectName("ResBadge")
        self._wedding_status_lbl.setWordWrap(True)
        lay.addWidget(self._wedding_status_lbl)

        desc = QLabel(
            "После предложения помощница будет называть тебя выбранным ласковым обращением и общаться ещё теплее."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._pet_edit = QLineEdit(get_wedding_pet_name())
        self._pet_edit.setPlaceholderText("дорогой / любимый / солнышко")
        self._pet_edit.setMaxLength(30)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("PlusBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._apply_wedding_pet_name)
        row.addWidget(self._pet_edit, stretch=1)
        row.addWidget(save_btn)
        lay.addLayout(row)

        if is_married():
            _add_divider(lay)
            reset_btn = QPushButton("Сбросить статус предложения")
            reset_btn.setObjectName("MacSecondary")
            reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            reset_btn.clicked.connect(self._on_reset_marriage)
            lay.addWidget(reset_btn)

        return _wrap_page("Свадьба ♡", [card])

    def _on_reset_marriage(self) -> None:
        reset_marriage()
        self._wedding_status_lbl.setText(
            "Статус: ожидает предложения 💍 — нажми ПКМ по персонажу → «Сделать предложение 💍»."
        )

    def _apply_wedding_pet_name(self) -> None:
        val = set_wedding_pet_name(self._pet_edit.text())
        self._ov._set_bot_text(f"Хорошо, {val} ♡ Буду звать тебя именно так!")
        self._ov.set_emotion("love")
        self._ov.show_heart()

    def _build_google_page(self) -> QWidget:
        card, lay = _make_card("Поиск в Google (AI Mode) и ссылки из памяти")
        desc = QLabel(
            "• Напиши «загугли ...» или «найди в гугле ...» — сразу откроется Google AI Mode (udm=50) с твоим запросом.\n"
            "• Сохраняй ссылки в память («запомни мой TikTok: https://...»), а потом просто проси «открой мой тик ток» — "
            "она сама найдёт ссылку в memory.json и откроет нужную страницу в браузере."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        return _wrap_page("Поиск в Google", [card])

    def _build_telegram_page(self) -> QWidget:
        card, lay = _make_card("Настройки модуля Telegram Web")
        _add_toggle_row(
            lay,
            "Разрешить доступ к Telegram",
            "Общий переключатель взаимодействия с Telegram Web.",
            self._ov._tg_enabled,
            self._ov._toggle_tg_enabled,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Автономно писать без спроса",
            "Разрешить отправку сообщений через [TG_SEND] по инициативе модели.",
            self._ov._tg_auto,
            self._ov._toggle_tg_auto,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Подписывать сообщения в Telegram общим тегом",
            f"Добавляет сверху общий тег («{get_aura_tag()}»). Сам тег настраивается в разделе «Общие» (единый с баблом).",
            self._ov._tg_prefix,
            self._ov._toggle_tg_prefix,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Отключить звуки Telegram в Chromium (тихий ТГ)",
            "Глушит уведомления и аудио только на вкладке Telegram Web, не затрагивая музыку из SoundCloud.",
            bool(load_settings().get("tg_mute_audio", True)),
            lambda ch: update_settings(tg_mute_audio=bool(ch)),
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Время режима общения",
            [(m, f"{m} минут") for m in (2, 5, 10, 15, 30)],
            self._ov._chat_duration_min,
            self._ov._set_chat_duration,
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Глубина чтения истории",
            [(n, f"{n} сообщений") for n in (5, 10, 15, 20, 30)],
            self._ov._tg_history_limit,
            self._ov._set_tg_history_limit,
        )
        _add_divider(lay)
        open_tg = QPushButton("Открыть Telegram Web")
        open_tg.setObjectName("MacSecondary")
        open_tg.setCursor(Qt.CursorShape.PointingHandCursor)
        open_tg.clicked.connect(self._ov.worker.open_telegram)
        lay.addWidget(open_tg)



        sub_card, s_lay = _make_card("Функции и подмодули Telegram")
        _add_toggle_row(
            s_lay,
            "Голосовые в Telegram (MP3)",
            "Синтезирует речь текущим голосом в MP3 и отправляет в диалог.",
            is_module_enabled("tg_voice"),
            lambda ch: self._on_module_toggled("tg_voice", ch),
        )
        _add_divider(s_lay)
        _add_toggle_row(
            s_lay,
            "Отправка файлов с ПК в Telegram",
            "Ищет нужный файл на ПК по описанию и отправляет в выбранный чат (только для хозяина).",
            is_module_enabled("tg_files"),
            lambda ch: self._on_module_toggled("tg_files", ch),
        )
        _add_divider(s_lay)
        _add_toggle_row(
            s_lay,
            "Анализ всей переписки Telegram",
            "Выгружает текстовые сообщения из чата (без файлов) для разбора.",
            is_module_enabled("tg_full_history"),
            lambda ch: (self._on_module_toggled("tg_full_history", ch), self._tg_hist_card.setVisible(bool(ch))),
        )
        _add_divider(s_lay)
        self._tg_watch_box, tgw_lay = _make_sub_block()
        _add_divider(tgw_lay)
        _add_combo_row(
            tgw_lay,
            "Обращение наблюдателя",
            [("ты", "На «ты» (Тебе написали…)"), ("вы", "На «вы» (Вам написали…)"), ("wedding", "Как в модуле Свадьба")],
            get_watcher_address_mode(),
            lambda val: set_watcher_address_mode(str(val)),
        )
        _add_divider(tgw_lay)
        _add_toggle_row(
            tgw_lay,
            "Автоматически отвечать тем, кто напишет (без спроса)",
            "Если включено — при новом сообщении в Telegram (личка или группа) Аура сама прочитает и ответит без вопроса «Посмотреть? Ответить?».",
            bool(load_settings().get("tg_watcher_auto_reply", False)),
            lambda ch: update_settings(tg_watcher_auto_reply=bool(ch)),
        )
        _add_toggle_row(
            s_lay,
            "Наблюдатель входящих (без ИИ)",
            "Следит за новыми сообщениями в Telegram и спрашивает: «посмотреть?», затем «ответить?» (да/нет без ИИ).",
            is_module_enabled("tg_watcher"),
            lambda ch: (self._on_module_toggled("tg_watcher", ch), self._tg_watch_box.set_expanded(bool(ch), animated=True)),
        )
        self._tg_watch_box.set_expanded(is_module_enabled("tg_watcher"), animated=False)
        s_lay.addWidget(self._tg_watch_box)

        self._tg_hist_card, h_lay = _make_card("Анализ всей переписки (только текст, без файлов)")
        hist_card = self._tg_hist_card
        hist_card.setVisible(is_module_enabled("tg_full_history"))
        self._tgh_chat_edit = QLineEdit()
        self._tgh_chat_edit.setPlaceholderText("Название чата или имя собеседника в Telegram")
        h_lay.addWidget(self._tgh_chat_edit)

        self._tgh_limit_cb = PinkComboBox()
        for val, text in (
            (50, "Последние 50 сообщений"),
            (100, "Последние 100 сообщений"),
            (200, "Последние 200 сообщений"),
            (500, "Последние 500 сообщений"),
            (0, "Вся доступная переписка"),
        ):
            self._tgh_limit_cb.addItem(text, val)
        self._tgh_limit_cb.setCurrentIndex(2)
        h_lay.addWidget(self._tgh_limit_cb)

        self._tgh_task_edit = QLineEdit()
        self._tgh_task_edit.setPlaceholderText("Задача (например: расскажи об этом человеке)")
        h_lay.addWidget(self._tgh_task_edit)

        run_hist_btn = QPushButton("Проанализировать переписку")
        run_hist_btn.setObjectName("MacPrimary")
        run_hist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_hist_btn.clicked.connect(self._on_run_tg_full_history)
        h_lay.addWidget(run_hist_btn)

        return _wrap_page("Telegram", [card, sub_card, hist_card])

    def _build_tg_voice_page(self) -> QWidget:
        card, lay = _make_card("Голосовые сообщения в Telegram (MP3)")
        desc = QLabel(
            "Модуль синтезирует речь текущим выбранным голосом (Silero или RVC v2), "
            "конвертирует в MP3 через ffmpeg и отправляет аудиофайл прямо в чат Telegram.\n\n"
            "Как пользоваться: просто напиши «отправь голосовое в чат ... со словами ...» "
            "или в режиме общения в Telegram она сможет сама отвечать голосовыми."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        return _wrap_page("Голосовые в ТГ", [card])

    def _build_tg_files_page(self) -> QWidget:
        card, lay = _make_card("Отправка файлов с ПК в Telegram")
        desc = QLabel(
            "Помощница умеет сама искать нужный файл на ПК по примерному описанию "
            "(Рабочий стол, Документы, Загрузки, Изображения, папка проекта и сохранённые пути в памяти) "
            "и отправлять его в указанный чат Telegram.\n\n"
            "Примеры запросов:\n"
            "• «Отправь Даше конспект по охране труда»\n"
            "• «Скинь фото кота в чат ...»\n"
            "• «Отправь в Избранное мой файл memory.json»\n\n"
            "Безопасность: отправка файлов с ПК доступна только хозяину и заблокирована для других собеседников в Telegram."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        return _wrap_page("Файлы в ТГ", [card])

    def _build_second_brain_page(self) -> QWidget:
        card, lay = _make_card("Настройки «Второго мозга»")
        desc = QLabel(
            "Когда число ответов в чате достигает выбранного порога, открывается вторая вкладка DeepSeek, "
            "сжимает историю диалога, переносит новые факты в memory.json и запускает свежий чат."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Запускать Второй мозг каждые",
            [(n, f"{n} ответов") for n in (50, 75, 100)],
            self._ov._second_brain_every,
            self._ov._select_second_brain_every,
        )
        return _wrap_page("Второй мозг", [card])

    def _build_mic_page(self) -> QWidget:
        card, lay = _make_card("Микрофон, режимы записи и отклик по имени")
        s = load_settings()
        cur_mode = str(s.get("stt_mode", "auto_smart") or "auto_smart")
        if cur_mode not in ("auto_smart", "toggle", "fast"):
            cur_mode = "auto_smart"

        self._stt_auto_box, stt_auto_lay = _make_sub_block()

        def _on_stt_mode_change(val) -> None:
            m = str(val)
            update_settings(stt_mode=m)
            self._stt_auto_box.set_expanded(m != "toggle", animated=True)

        _add_combo_row(
            lay,
            "Режим голосового ввода",
            [
                ("auto_smart", "Умная пауза (стабильный, не обрывает речь)"),
                ("toggle", "Ручной (нажал → говоришь → нажал снова)"),
                ("fast", "Быстрые команды (короткая пауза 0.9 сек)"),
            ],
            cur_mode,
            _on_stt_mode_change,
        )

        _add_divider(stt_auto_lay)
        cur_sens = str(s.get("stt_sensitivity", "auto") or "auto")
        _add_combo_row(
            stt_auto_lay,
            "Чувствительность к голосу (шумоподавление)",
            [
                ("auto", "Авто (адаптивная медиана шума)"),
                ("high", "Высокая (тихий микрофон / шёпот)"),
                ("medium", "Средняя (обычная комната)"),
                ("low", "Низкая (шумный ПК / вентиляторы)"),
            ],
            cur_sens if cur_sens in ("auto", "high", "medium", "low") else "auto",
            lambda val: update_settings(stt_sensitivity=str(val)),
        )
        _add_divider(stt_auto_lay)
        cur_pause = float(s.get("stt_pause_sec", 2.2))
        _add_combo_row(
            stt_auto_lay,
            "Пауза тишины до отправки",
            [(1.2, "1.2 сек (быстро)"), (1.8, "1.8 сек"), (2.2, "2.2 сек (рекомендуется)"), (3.0, "3.0 сек (спокойно)"), (4.0, "4.0 сек (длинные паузы)")],
            cur_pause if cur_pause in (1.2, 1.8, 2.2, 3.0, 4.0) else 2.2,
            lambda val: update_settings(stt_pause_sec=float(val)),
        )
        self._stt_auto_box.set_expanded(cur_mode != "toggle", animated=False)
        lay.addWidget(self._stt_auto_box)

        _add_divider(lay)
        cur_max = int(float(s.get("stt_max_sec", 25)))
        _add_combo_row(
            lay,
            "Макс. длина одной фразы",
            [(15, "15 сек"), (25, "25 сек (стандарт)"), (45, "45 сек"), (60, "60 сек")],
            cur_max if cur_max in (15, 25, 45, 60) else 25,
            lambda val: update_settings(stt_max_sec=int(val)),
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            f"Откликаться на имя («{get_assistant_name()}»)",
            "Фоновое прослушивание и перебивание: скажи её имя, чтобы мгновенно перебить озвучку. Повторный клик по микрофону останавливает запись.",
            is_module_enabled("wake_word"),
            self._ov._toggle_wake_word,
        )
        return _wrap_page("Микрофон и Отклик", [card])

    def _build_timers_notes_page(self) -> QWidget:
        card, lay = _make_card("Таймеры, напоминалки и заметки")
        _add_combo_row(
            lay,
            "Напоминать о невыполненных заметках каждые",
            [(m, f"{m} минут") for m in (15, 30, 60, 120)],
            self._ov._notes_ping_min if self._ov._notes_ping_min in (15, 30, 60, 120) else 60,
            self._set_notes_ping,
        )
        _add_divider(lay)
        btn = QPushButton("Открыть файл заметок (notes.json)")
        btn.setObjectName("MacSecondary")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self._ov._open_notes_file)
        lay.addWidget(btn)
        return _wrap_page("Таймеры и Заметки", [card])

    def _set_notes_ping(self, minutes: int) -> None:
        self._ov._notes_ping_min = max(5, int(minutes))
        update_settings(notes_ping_minutes=self._ov._notes_ping_min)
        if is_module_enabled("timers_notes"):
            self._ov._notes_ping_timer.start(self._ov._notes_ping_min * 60 * 1000)

    def _build_idle_page(self) -> QWidget:
        card, lay = _make_card("Реакция на бездействие")
        cur = int(load_settings().get("idle_timeout_min", IDLE_TIMEOUT_MIN))
        _add_combo_row(
            lay,
            "Писать случайную реплику через",
            [(m, f"{m} минут тишины") for m in (5, 10, 15, 20, 30, 60)],
            cur if cur in (5, 10, 15, 20, 30, 60) else 10,
            lambda val: update_settings(idle_timeout_min=int(val)),
        )
        return _wrap_page("Бездействие", [card])

    def _build_soundcloud_page(self) -> QWidget:
        card, lay = _make_card("Модуль SoundCloud")
        _add_combo_row(
            lay,
            "Способ воспроизведения SoundCloud",
            [
                ("auto", "Авто (mpv / прямой поток ffplay / браузер)"),
                ("mpv", "mpv (лучше всего на Linux и Windows)"),
                ("ffplay", "ffplay (прямой поток, без окна)"),
                ("chromium", "Встроенный Chromium (вход в аккаунт + Избранное)"),
                ("browser", "Внешний браузер ОС"),
            ],
            self._ov._sc_player,
            self._ov._select_sc_player,
        )
        _add_divider(lay)
        sc_s = load_settings()
        cur_lm = str(sc_s.get("sc_likes_mode", "auto") or "auto")
        _add_combo_row(
            lay,
            "Как видеть Избранное (лайки) SoundCloud",
            [
                ("auto", "Авто (Chromium → фоллбэк на ник yt-dlp)"),
                ("chromium", "Через аккаунт во встроенном Chromium"),
                ("ytdlp", "Публичные лайки по нику (через yt-dlp)"),
            ],
            cur_lm if cur_lm in ("auto", "chromium", "ytdlp") else "auto",
            lambda val: update_settings(sc_likes_mode=str(val)),
        )
        sc_u_row = QHBoxLayout()
        sc_u_row.setSpacing(6)
        self._sc_user_edit = QLineEdit(str(sc_s.get("sc_username", "") or ""))
        self._sc_user_edit.setPlaceholderText("Ник или ссылка профиля SoundCloud (для публичных лайков)")
        save_sc_u = QPushButton("Сохранить")
        save_sc_u.setObjectName("MacSecondary")
        save_sc_u.setCursor(Qt.CursorShape.PointingHandCursor)
        save_sc_u.clicked.connect(lambda: (update_settings(sc_username=self._sc_user_edit.text().strip()), self._ov._set_bot_text("Профиль SoundCloud сохранён!")))
        sc_u_row.addWidget(self._sc_user_edit, stretch=1)
        sc_u_row.addWidget(save_sc_u)
        lay.addLayout(sc_u_row)
        _add_divider(lay)
        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        self._sc_vol_lbl = QLabel(f"Громкость SoundCloud: {self._ov._music_volume}%")
        self._sc_vol_lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        self._sc_settings_slider = PinkParticleSlider(value=int(self._ov._music_volume), parent=self)
        self._sc_settings_slider.valueChanged.connect(lambda v: (self._sc_vol_lbl.setText(f"Громкость SoundCloud: {v}%"), event_bus.on_music_volume_changed.emit(int(v))))
        self._sc_settings_slider.sliderReleased.connect(self._ov._select_music_volume)
        event_bus.on_music_volume_changed.connect(self._on_sync_sc_vol)
        vol_row.addWidget(self._sc_vol_lbl)
        vol_row.addWidget(self._sc_settings_slider, stretch=1)
        lay.addLayout(vol_row)
        _add_divider(lay)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        for lbl_txt, cmd_name in (
            ("⏮ Предыдущий", "music_prev"),
            ("⏯ Пауза", "music_pause"),
            ("⏭ Следующий", "music_next"),
            ("⏹ Стоп", "music_stop"),
        ):
            b = QPushButton(lbl_txt)
            b.setObjectName("MacSecondary")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, cn=cmd_name: self._ov._run_quick_sys_cmd(cn))
            ctrl_row.addWidget(b, stretch=1)
        lay.addLayout(ctrl_row)

        _add_divider(lay)
        hint = QLabel(
            "Если на Windows не слышно SoundCloud в фоне — выбери «Браузер» или установи mpv (`winget install mpv.net`). "
            "Включается фразой «включи музыку в ск фонк» или «включи на саундклауд ...»."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Показывать мини-интерфейс SoundCloud",
            "Плавающая панель управления треками, плейлистами и аккаунтом (стилизуется под все скины).",
            bool(load_settings().get("sc_show_gui", True)),
            self._ov._toggle_sc_gui,
        )
        sc_acc_btn = QPushButton("Войти в аккаунт SoundCloud во встроенном Chromium")
        sc_acc_btn.setObjectName("MacPrimary")
        sc_acc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sc_acc_btn.clicked.connect(self._ov._open_soundcloud_chromium)
        lay.addWidget(sc_acc_btn)
        return _wrap_page("SoundCloud", [card])

    def _build_hotkey_page(self) -> QWidget:
        card, lay = _make_card("Глобальные горячие клавиши")
        desc = QLabel(
            "Работают из любого окна или игры. Любой хоткей можно отдельно выключить тумблером справа "
            "или задать свою комбинацию (alt+a, ctrl+alt+m, f9) и нажать «Сохранить».\n"
            "На Linux требуется пакет pynput (pip install pynput)."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)

        self._hk_edits: dict[str, QLineEdit] = {}
        self._hk_switches: dict[str, MacToggleSwitch] = {}
        current_all = get_all_hotkeys()
        for idx, (action, label) in enumerate(HOTKEY_LABELS.items()):
            row = QHBoxLayout()
            row.setSpacing(10)
            lbl = QLabel(label)
            lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
            row.addWidget(lbl, stretch=1)

            enabled = is_hotkey_enabled(action)
            ed = QLineEdit(current_all.get(action, ""))
            ed.setFixedWidth(150)
            ed.setPlaceholderText("alt+a")
            ed.setEnabled(enabled)
            self._hk_edits[action] = ed
            row.addWidget(ed)

            sw = MacToggleSwitch(checked=enabled)
            sw.toggled.connect(lambda ch, a=action, edit=ed: self._on_single_hotkey_toggled(a, ch, edit))
            self._hk_switches[action] = sw
            row.addWidget(sw, alignment=Qt.AlignmentFlag.AlignVCenter)

            lay.addLayout(row)
            if idx < len(HOTKEY_LABELS) - 1:
                _add_divider(lay)

        _add_divider(lay)
        save_all = QPushButton("Сохранить все горячие клавиши")
        save_all.setObjectName("MacPrimary")
        save_all.setCursor(Qt.CursorShape.PointingHandCursor)
        save_all.clicked.connect(self._apply_all_hotkeys)
        lay.addWidget(save_all)

        return _wrap_page("Глобальные хоткеи", [card])

    def _on_single_hotkey_toggled(self, action: str, checked: bool, edit: QLineEdit) -> None:
        set_hotkey_enabled(action, bool(checked))
        edit.setEnabled(bool(checked))
        self._ov._reload_global_hotkey()

    def _apply_all_hotkeys(self) -> None:
        for action, ed in self._hk_edits.items():
            clean = set_hotkey_combo(ed.text(), action=action)
            ed.setText(clean)
            if action in self._hk_switches:
                self._hk_switches[action].setChecked(is_hotkey_enabled(action))
        self._ov._reload_global_hotkey()
        self._ov._set_bot_text("Горячие клавиши обновлены!")

    def _build_eye_care_page(self) -> QWidget:
        card, lay = _make_card("Таймер 20-20-20 и забота о глазах")
        desc = QLabel(
            "Мягкое напоминание со спрайтом sleepy.png или idea.png: "
            "каждые 20 минут предлагает отвести взгляд от монитора на 20 секунд."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)

        cur_work = EyeCareTracker.get_work_minutes()
        _add_combo_row(
            lay,
            "Напоминать каждые",
            [(15, "15 минут"), (20, "20 минут (20-20-20)"), (30, "30 минут"), (45, "45 минут")],
            cur_work if cur_work in (15, 20, 30, 45) else 20,
            lambda val: update_settings(eye_care_work_min=int(val)),
        )
        _add_divider(lay)
        cur_break = EyeCareTracker.get_break_seconds()
        _add_combo_row(
            lay,
            "Длительность перерыва",
            [(15, "15 секунд"), (20, "20 секунд (20-20-20)"), (30, "30 секунд")],
            cur_break if cur_break in (15, 20, 30) else 20,
            lambda val: update_settings(eye_care_break_sec=int(val)),
        )
        _add_divider(lay)
        reset_btn = QPushButton("Сбросить отсчёт таймера 20-20-20")
        reset_btn.setObjectName("MacSecondary")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self._ov._reset_eye_care_timer)
        lay.addWidget(reset_btn)

        return _wrap_page("Забота о глазах", [card])

    def _build_updater_page(self) -> QWidget:
        card, lay = _make_card("Автообновление из GitHub (ORBITUMS/AURA)")
        cur_sha = get_installed_commit()
        sha_txt = cur_sha[:7] if cur_sha else "ещё не проверялось"
        self._upd_status_lbl = QLabel(f"Текущая версия: AURA {APP_VERSION} (коммит: {sha_txt})")
        self._upd_status_lbl.setObjectName("ResBadge")
        self._upd_status_lbl.setWordWrap(True)
        lay.addWidget(self._upd_status_lbl)

        hint = QLabel(
            "Скачивает свежий ZIP ветки main репозитория ORBITUMS/AURA и обновляет код проекта в один клик. "
            "Твои данные (browser_profile/, голоса RVC, музыка, модели, .venv и modules/custom/) не затрагиваются."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        _add_divider(lay)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._upd_check_btn = QPushButton("Проверить обновления")
        self._upd_check_btn.setObjectName("MacSecondary")
        self._upd_check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._upd_check_btn.clicked.connect(self._on_check_updates_clicked)
        btn_row.addWidget(self._upd_check_btn, stretch=1)

        self._upd_install_btn = QPushButton("Обновить из GitHub (ZIP)")
        self._upd_install_btn.setObjectName("PlusBtn")
        self._upd_install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._upd_install_btn.clicked.connect(self._on_apply_update_clicked)
        btn_row.addWidget(self._upd_install_btn, stretch=1)
        lay.addLayout(btn_row)

        self._upd_restart_btn = QPushButton("Перезапустить AURA для применения")
        self._upd_restart_btn.setObjectName("MacPrimary")
        self._upd_restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._upd_restart_btn.clicked.connect(self._ov._restart_app)
        self._upd_restart_btn.hide()
        lay.addWidget(self._upd_restart_btn)

        return _wrap_page("Автообновление", [card])

    def _on_check_updates_clicked(self) -> None:
        self._upd_check_btn.setEnabled(False)
        self._upd_status_lbl.setText("Проверяю свежий коммит ORBITUMS/AURA на GitHub…")

        def _bg() -> None:
            ok, info = check_for_updates()
            self._upd_check_sig.emit(ok, info)

        threading.Thread(target=_bg, daemon=True).start()

    def _on_update_checked(self, ok: bool, info: dict) -> None:
        self._upd_check_btn.setEnabled(True)
        if not ok:
            self._upd_status_lbl.setText(str(info.get("error", "Ошибка проверки обновлений.")))
            return
        if info.get("has_update"):
            self._upd_status_lbl.setText(
                f"Доступно обновление! Коммит {info['short_sha']} ({info['date']})\n"
                f"Изменение: {info['message']}"
            )
            self._ov._set_bot_text(f"Нашла свежее обновление на GitHub ({info['short_sha']})! Можно обновиться в Настройках.")
        else:
            self._upd_status_lbl.setText(
                f"У тебя уже самая свежая версия (коммит {info['short_sha']}, {info['date']})."
            )

    def _on_apply_update_clicked(self) -> None:
        self._upd_check_btn.setEnabled(False)
        self._upd_install_btn.setEnabled(False)
        self._upd_status_lbl.setText("Скачиваю ZIP-архив ORBITUMS/AURA и обновляю файлы…")

        def _bg() -> None:
            ok, msg, count = download_and_apply_zip_update()
            self._upd_apply_sig.emit(ok, msg, count)

        threading.Thread(target=_bg, daemon=True).start()

    def _on_update_applied(self, ok: bool, msg: str, _count: int) -> None:
        self._upd_check_btn.setEnabled(True)
        self._upd_install_btn.setEnabled(True)
        self._upd_status_lbl.setText(msg)
        if ok:
            self._upd_restart_btn.show()
            self._ov.set_emotion("happy")
            self._ov._set_bot_text("Обновление скачано и установлено! Нажми «Перезапустить AURA» в настройках.")

    def _build_scenarios_page(self) -> QWidget:
        add_card, a_lay = _make_card("Добавить сценарий (мгновенный ответ или задание Ауре)")
        self._scen_trigger = QLineEdit()
        self._scen_trigger.setPlaceholderText("Фраза-триггер (например: доброе утро или режим работы)")
        a_lay.addWidget(self._scen_trigger)

        self._scen_mode = PinkComboBox()
        self._scen_mode.addItem("Мгновенный ответ (без ИИ, 0.05 сек)", "reply")
        self._scen_mode.addItem("Отправить задание Ауре (она выполнит действия через ИИ)", "prompt")
        a_lay.addWidget(self._scen_mode)

        self._scen_reply = QLineEdit()
        self._scen_reply.setPlaceholderText("Ответ помощницы ИЛИ инструкция, что ей сделать (например: открой VS Code и поставь таймер 25м)")
        a_lay.addWidget(self._scen_reply)

        emo_row = QHBoxLayout()
        emo_row.setSpacing(8)
        self._scen_emo = PinkComboBox()
        for em, desc in EMOTION_DESCRIPTIONS.items():
            self._scen_emo.addItem(f"{em} — {desc}", em)
        add_btn = QPushButton("Добавить")
        add_btn.setObjectName("MacPrimary")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_scenario_clicked)
        emo_row.addWidget(self._scen_emo, stretch=2)
        emo_row.addWidget(add_btn, stretch=1)
        a_lay.addLayout(emo_row)

        list_card, l_lay = _make_card("Сохранённые сценарии текущей ячейки")
        self._scen_list_layout = QVBoxLayout()
        self._scen_list_layout.setSpacing(8)
        l_lay.addLayout(self._scen_list_layout)
        self._rebuild_scenarios_list()

        return _wrap_page("Сценарии", [add_card, list_card])

    def _rebuild_scenarios_list(self) -> None:
        if not hasattr(self, "_scen_list_layout"):
            return
        while self._scen_list_layout.count():
            item = self._scen_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        items = load_scenarios()
        if not items:
            lbl = QLabel("Сценариев пока нет — добавь первый выше!")
            lbl.setObjectName("Hint")
            self._scen_list_layout.addWidget(lbl)
            return
        for idx, it in enumerate(items):
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            tag = '⚡ Задание ИИ' if it.get('mode') == 'prompt' else it['emotion']
            txt = QLabel(f"«{it['trigger']}» → [{tag}] {it['reply']}")
            txt.setWordWrap(True)
            txt.setStyleSheet("font-size: 12px; color: #F5F5F7;")
            row.addWidget(txt, stretch=1)
            del_b = QPushButton("Удалить")
            del_b.setObjectName("MiniDel")
            del_b.setCursor(Qt.CursorShape.PointingHandCursor)
            del_b.clicked.connect(lambda _c, i=idx: self._on_del_scenario_clicked(i))
            row.addWidget(del_b)
            self._scen_list_layout.addWidget(row_w)

    def _on_add_scenario_clicked(self) -> None:
        ok, msg = add_scenario(
            self._scen_trigger.text(),
            self._scen_reply.text(),
            str(self._scen_emo.currentData() or "happy"),
            mode=str(self._scen_mode.currentData() or "reply"),
        )
        if ok:
            self._scen_trigger.clear()
            self._scen_reply.clear()
            self._rebuild_scenarios_list()
        self._ov._set_bot_text(msg)

    def _on_del_scenario_clicked(self, idx: int) -> None:
        ok, msg = delete_scenario(idx)
        if ok:
            self._rebuild_scenarios_list()
        self._ov._set_bot_text(msg)

    def _build_window_control_page(self) -> QWidget:
        card, lay = _make_card("Закрытие окон и программ")
        desc = QLabel(
            "Помощница может закрывать открытые окна и приложения по фразам вроде:\n"
            "• «закрой браузер» / «закрой хром»\n"
            "• «закрой блокнот» / «выключи спотифай»\n"
            "• «закрой VS Code»\n\n"
            "Системные процессы, сама AURA и её браузер DeepSeek защищены от случайного закрытия."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        return _wrap_page("Закрытие окон", [card])

    def _build_tg_full_history_page(self) -> QWidget:
        card, lay = _make_card("Анализ всей переписки Telegram (только текст, без файлов)")
        desc = QLabel(
            "Выгружает выбранное число текстовых сообщений (или всю доступную переписку) из чата Telegram "
            "без картинок и файлов и отправляет помощнице на разбор."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)

        self._tgh_chat_edit = QLineEdit()
        self._tgh_chat_edit.setPlaceholderText("Название чата или имя собеседника в Telegram")
        lay.addWidget(self._tgh_chat_edit)

        self._tgh_limit_cb = PinkComboBox()
        for val, text in (
            (50, "Последние 50 сообщений"),
            (100, "Последние 100 сообщений"),
            (200, "Последние 200 сообщений"),
            (500, "Последние 500 сообщений"),
            (0, "Вся доступная переписка"),
        ):
            self._tgh_limit_cb.addItem(text, val)
        self._tgh_limit_cb.setCurrentIndex(2)
        lay.addWidget(self._tgh_limit_cb)

        self._tgh_task_edit = QLineEdit()
        self._tgh_task_edit.setPlaceholderText("Задача (например: расскажи об этом человеке / было ли что-то про экзамен)")
        lay.addWidget(self._tgh_task_edit)

        run_btn = QPushButton("Проанализировать переписку")
        run_btn.setObjectName("MacPrimary")
        run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_btn.clicked.connect(self._on_run_tg_full_history)
        lay.addWidget(run_btn)

        return _wrap_page("Анализ чата ТГ", [card])

    def _on_run_tg_full_history(self) -> None:
        chat = self._tgh_chat_edit.text().strip()
        if not chat:
            self._ov._set_bot_text("Укажи название чата в Telegram!")
            return
        limit = int(self._tgh_limit_cb.currentData() or 0)
        task = self._tgh_task_edit.text().strip()
        self._ov._run_tg_full_history(chat, limit, task)

    def _build_file_manager_page(self) -> QWidget:
        card, lay = _make_card("Управление файлами, папками и самосозданием модулей")
        _add_toggle_row(
            lay,
            "Спрашивать «Это тот файл?» перед изменением",
            "Если включено — перед заменой текста, перезаписью или переносом помощница уточняет файл (ответ «да»/«нет» голосом или текстом без ИИ).",
            is_confirm_enabled(),
            set_confirm_enabled,
        )
        _add_divider(lay)
        self._fm_sm_box, fmsm_lay = _make_sub_block()
        _add_divider(fmsm_lay)
        _add_combo_row(
            fmsm_lay,
            "Где писать код нового модуля",
            [
                ("separate", "В отдельной вкладке DeepSeek (не засоряет основной чат — рекомендуется)"),
                ("same", "В том же текущем чате DeepSeek"),
            ],
            get_self_mod_chat_mode(),
            lambda val: set_self_mod_chat_mode(str(val)),
        )
        _add_toggle_row(
            lay,
            "Разрешить Ауре создавать модули для самой себя",
            "По просьбе «создай модуль ...» генерирует готовый Python-модуль в modules/custom/ и сразу подключает его.",
            is_self_mod_enabled(),
            lambda ch: (set_self_mod_enabled(ch), self._fm_sm_box.set_expanded(bool(ch), animated=True)),
        )
        self._fm_sm_box.set_expanded(is_self_mod_enabled(), animated=False)
        lay.addWidget(self._fm_sm_box)
        _add_divider(lay)
        hint = QLabel(
            "Запомненные пути и пояснения сохраняются в отдельный файл file_paths.json внутри текущей ячейки памяти."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        open_fp = QPushButton("Открыть file_paths.json")
        open_fp.setObjectName("MacSecondary")
        open_fp.setCursor(Qt.CursorShape.PointingHandCursor)
        open_fp.clicked.connect(self._ov._open_file_paths_json)
        lay.addWidget(open_fp)
        return _wrap_page("Файлы и пути", [card])

    def _build_obsidian_page(self) -> QWidget:
        cfg = get_obsidian_config()
        cur_m = cfg["mode"] if cfg["mode"] in ("vault", "uri", "rest_api") else "vault"
        card, lay = _make_card("Подключение к Obsidian (3 варианта)")

        self._obs_vault_box, ov_lay = _make_sub_block()
        self._obs_uri_box, ou_lay = _make_sub_block()
        self._obs_api_box, oa_lay = _make_sub_block()

        def _sync_obs_vis(mode_str: str) -> None:
            self._obs_vault_box.set_expanded(mode_str == "vault", animated=self.isVisible())
            self._obs_uri_box.set_expanded(mode_str in ("vault", "uri"), animated=self.isVisible())
            self._obs_vname_edit.setVisible(mode_str == "uri")
            self._obs_api_box.set_expanded(mode_str == "rest_api", animated=self.isVisible())

        self._obs_mode_cb = _add_combo_row(
            lay,
            "Способ подключения",
            [
                ("vault", "1. Прямая папка Vault (.md, без плагинов — рекомендуется)"),
                ("uri", "2. Obsidian URI (obsidian:// — открывает в приложении)"),
                ("rest_api", "3. Local REST API (плагин obsidian-local-rest-api)"),
            ],
            cur_m,
            lambda val: (save_obsidian_config(mode=str(val)), _sync_obs_vis(str(val))),
        )
        _add_divider(lay)

        v_row = QHBoxLayout()
        v_row.setSpacing(6)
        self._obs_vault_edit = QLineEdit(cfg["vault_path"])
        self._obs_vault_edit.setPlaceholderText("Путь к папке Obsidian Vault (например /home/user/Obsidian)")
        pick_v = QPushButton("Выбрать…")
        pick_v.setObjectName("MacSecondary")
        pick_v.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_v.clicked.connect(self._pick_obsidian_vault)
        v_row.addWidget(self._obs_vault_edit, stretch=1)
        v_row.addWidget(pick_v)
        ov_lay.addLayout(v_row)
        lay.addWidget(self._obs_vault_box)

        f_row = QHBoxLayout()
        f_row.setSpacing(6)
        self._obs_vname_edit = QLineEdit(cfg["vault_name"])
        self._obs_vname_edit.setPlaceholderText("Имя Vault (для obsidian:// URI)")
        self._obs_folder_edit = QLineEdit(cfg["default_folder"])
        self._obs_folder_edit.setPlaceholderText("Папка заметок (AURA)")
        f_row.addWidget(self._obs_vname_edit, stretch=1)
        f_row.addWidget(self._obs_folder_edit, stretch=1)
        ou_lay.addLayout(f_row)
        lay.addWidget(self._obs_uri_box)

        api_row = QHBoxLayout()
        api_row.setSpacing(6)
        self._obs_url_edit = QLineEdit(cfg["api_url"])
        self._obs_url_edit.setPlaceholderText("http://127.0.0.1:27123")
        self._obs_tok_edit = QLineEdit(cfg["api_token"])
        self._obs_tok_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._obs_tok_edit.setPlaceholderText("Токен Local REST API")
        api_row.addWidget(self._obs_url_edit, stretch=1)
        api_row.addWidget(self._obs_tok_edit, stretch=1)
        oa_lay.addLayout(api_row)
        lay.addWidget(self._obs_api_box)

        _sync_obs_vis(cur_m)

        save_obs = QPushButton("Сохранить настройки Obsidian")
        save_obs.setObjectName("MacPrimary")
        save_obs.setCursor(Qt.CursorShape.PointingHandCursor)
        save_obs.clicked.connect(self._save_obsidian_settings)
        lay.addWidget(save_obs)
        return _wrap_page("Obsidian", [card])

    def _pick_obsidian_vault(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Выбери папку Obsidian Vault")
        if d:
            self._obs_vault_edit.setText(d)

    def _save_obsidian_settings(self) -> None:
        save_obsidian_config(
            mode=str(self._obs_mode_cb.currentData() or "vault"),
            vault_path=self._obs_vault_edit.text(),
            vault_name=self._obs_vname_edit.text(),
            default_folder=self._obs_folder_edit.text(),
            api_url=self._obs_url_edit.text(),
            api_token=self._obs_tok_edit.text(),
        )
        self._ov._set_bot_text("Настройки Obsidian сохранены!")

    def _on_sync_sc_vol(self, val: int) -> None:
        v = int(val)
        if hasattr(self, "_sc_settings_slider"):
            self._sc_settings_slider.setValue(v)
        if hasattr(self, "_sc_vol_lbl"):
            self._sc_vol_lbl.setText(f"Громкость SoundCloud: {v}%")
        if hasattr(self, "_media_vol_slider"):
            self._media_vol_slider.setValue(v)
        if hasattr(self, "_media_vol_lbl"):
            self._media_vol_lbl.setText(f"Общая громкость: {v}%")

    def _on_create_desktop_shortcut(self) -> None:
        ok, msg = create_desktop_shortcut()
        if ok:
            QMessageBox.information(self, "Ярлык создан", msg)
        else:
            QMessageBox.warning(self, "Ошибка", msg)

    def _build_history_page(self) -> QWidget:
        card, lay = _make_card("Полная история диалога (до 200 сообщений, сохраняется сразу)")
        hint = QLabel("Сюда мгновенно записываются все сообщения и ответы (обновляется в реальном времени и сохраняется в chat_history.json).")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        _add_divider(lay)
        self._hist_layout = QVBoxLayout()
        self._hist_layout.setSpacing(8)
        lay.addLayout(self._hist_layout)
        self._rebuild_history_list()
        return _wrap_page("История", [card])

    def _rebuild_history_list(self) -> None:
        if not hasattr(self, "_hist_layout"):
            return
        while self._hist_layout.count():
            item = self._hist_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        entries = self._ov.get_chat_history()
        if not entries:
            lbl = QLabel("История пока пуста — напиши Ауре пару сообщений!")
            lbl.setObjectName("Hint")
            self._hist_layout.addWidget(lbl)
            return
        for ts, role, text in reversed(entries):
            box = QFrame()
            box.setObjectName("HistCard")
            is_user = (role == "Ты")
            bg = "rgba(58, 42, 64, 195)" if is_user else "rgba(36, 26, 42, 220)"
            box.setStyleSheet(f"QFrame#HistCard {{ background-color: {bg}; border: none; border-radius: 10px; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 8, 12, 8)
            bl.setSpacing(3)
            role_lbl = "Ты" if is_user else f"{get_assistant_name()} • {EMOTION_DESCRIPTIONS.get(role, role)}"
            hdr = QLabel(f"{ts}  •  {role_lbl}")
            hdr.setStyleSheet("border: none; background: transparent; font-size: 10.5px; color: #FFB3D4; font-weight: 700;")
            body = QLabel(text)
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            body.setStyleSheet("border: none; background: transparent; font-size: 12px; color: #FFF5FA;")
            bl.addWidget(hdr)
            bl.addWidget(body)
            self._hist_layout.addWidget(box)

    def _build_letter_swap_page(self) -> QWidget:
        card, lay = _make_card("Опечатки при быстрой печати (я→ч, ю→б и др.)")
        hint = QLabel(
            "Имитирует живые опечатки, как будто помощница иногда торопится и промахивается по соседним клавишам. "
            "По умолчанию 20% — текст остаётся легко читаемым."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        _add_divider(lay)

        cur_ch = get_letter_swap_chance()
        row = QHBoxLayout()
        row.setSpacing(10)
        lbl = QLabel(f"Шанс опечатки: {cur_ch}%")
        lbl.setFixedWidth(165)
        lbl.setStyleSheet("font-size: 12.5px; color: #F5F5F7;")
        sl = PinkParticleSlider(value=cur_ch, parent=self, min_val=5, max_val=100)
        sl.valueChanged.connect(lambda v: (lbl.setText(f"Шанс опечатки: {v}%"), set_letter_swap_chance(int(v))))
        row.addWidget(lbl)
        row.addWidget(sl, stretch=1)
        lay.addLayout(row)
        return _wrap_page("Опечатки при печати", [card])

    def _build_memology_page(self) -> QWidget:
        cfg = get_memology_config()
        card, lay = _make_card("Мемология (20 мемов TikTok)")
        _add_combo_row(
            lay,
            "Частота мемов в речи",
            [("low", "Редко (раз в 6–7 фраз)"), ("medium", "Средне (раз в 3–4 фразы)"), ("high", "Часто (почти через раз)")],
            cfg["freq"],
            lambda val: save_memology_config(freq=str(val)),
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Разрешить загадочный ответ «не скажу»",
            "Иногда на несерьёзный вопрос помощница хитро ответит «не скажу».",
            cfg["allow_refuse"],
            lambda ch: save_memology_config(allow_refuse=bool(ch)),
        )
        _add_divider(lay)
        lbl = QLabel("Свои дополнительные мемы (через запятую):")
        lbl.setObjectName("Hint")
        lay.addWidget(lbl)
        row = QHBoxLayout()
        self._memo_custom_edit = QLineEdit(cfg["custom_memes"])
        self._memo_custom_edit.setPlaceholderText("Например: пикми, чилловый, йоу")
        save_b = QPushButton("Сохранить")
        save_b.setObjectName("MacPrimary")
        save_b.setCursor(Qt.CursorShape.PointingHandCursor)
        save_b.clicked.connect(lambda: save_memology_config(custom_memes=self._memo_custom_edit.text()))
        row.addWidget(self._memo_custom_edit, stretch=1)
        row.addWidget(save_b)
        lay.addLayout(row)
        return _wrap_page("Мемология", [card])

    def _build_window_watcher_page(self) -> QWidget:
        card, lay = _make_card("Контекст активного окна (Window Watcher)")
        _add_toggle_row(
            lay,
            "Автоматический «Тихий режим» в IDE и играх",
            "Если открыт VS Code, PyCharm, Cursor или полноэкранная игра — не отвлекает болтовнёй при бездействии.",
            is_quiet_mode_enabled(),
            lambda ch: update_settings(ww_auto_quiet=bool(ch)),
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Передавать название активного окна при смене",
            "Без спама по таймеру: название окна аккуратно подмешивается к твоему следующему сообщению (раз в 3 минуты или при смене приложения).",
            is_context_hint_enabled(),
            lambda ch: update_settings(ww_send_context=bool(ch)),
        )
        return _wrap_page("Активное окно", [card])
