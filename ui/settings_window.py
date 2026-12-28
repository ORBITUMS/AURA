"""Отдельное окно настроек AURA 5.6 в стиле macOS: динамические темы, кнопка + для своих модулей и права доступа."""

import threading

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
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

from config import APP_VERSION, CREDITS_COMPANIES, IDLE_TIMEOUT_MIN, TG_PREFIX_STYLES, USER_MODULES_DIR
from core.module_manager import (
    ModuleSpec,
    TELEGRAM_MODULE_IDS,
    get_assistant_name,
    get_base_module,
    get_modules_by_category,
    install_custom_module_file,
    is_module_enabled,
    remove_custom_module,
    set_assistant_name,
)
from core.settings import get_access_mode, load_settings, update_settings
from modules.wedding import get_wedding_pet_name, is_married, reset_marriage, set_wedding_pet_name
from modules.auto_updater import check_for_updates, download_and_apply_zip_update, get_installed_commit
from modules.eye_care import EyeCareTracker
from modules.global_hotkey import get_hotkey_combo, set_hotkey_combo
from ui.setup_wizard import MacToggleSwitch

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"

_SETTINGS_STYLE = f"""
QWidget#SettingsRoot, QDialog#AddModDialog {{
    background-color: #1C1C1E;
    color: #F5F5F7;
    font-family: {_FONT_STACK};
}}
QFrame#Sidebar {{
    background-color: #242426;
    border-right: 1px solid rgba(255, 255, 255, 18);
}}
QLabel {{
    color: #F5F5F7;
    background: transparent;
}}
QLabel#SideBrand {{
    font-size: 16px;
    font-weight: 700;
    color: #FFFFFF;
    padding: 4px 8px;
}}
QLabel#SideSection {{
    font-size: 10.5px;
    font-weight: 600;
    color: #8E8E93;
    padding: 8px 10px 2px 10px;
    letter-spacing: 0.5px;
}}
QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 700;
    color: #FFFFFF;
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
QLabel#ResBadge {{
    background-color: rgba(10, 132, 255, 26);
    border: 1px solid rgba(10, 132, 255, 80);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 600;
    color: #D8ECFF;
}}
QLabel#Credits {{
    font-size: 10.5px;
    color: #636366;
}}
QFrame#Card {{
    background-color: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 20);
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
    background-color: rgba(255, 255, 255, 16);
    color: #FFFFFF;
}}
QPushButton.NavBtn:checked {{
    background-color: #0A84FF;
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#MacPrimary {{
    background-color: #0A84FF;
    color: #FFFFFF;
    border: none;
    border-radius: 9px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton#MacPrimary:hover {{
    background-color: #2894FF;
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
    background-color: #3A3A3C;
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 9px;
    padding: 8px 14px;
    font-size: 12.5px;
}}
QPushButton#MacSecondary:hover {{
    background-color: #48484A;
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
    background-color: #1C1C1E;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 30);
    border-radius: 9px;
    padding: 7px 10px;
    font-size: 12.5px;
}}
QLineEdit:focus, QPlainTextEdit:focus {{
    border: 1.5px solid #0A84FF;
}}
QComboBox {{
    background-color: #3A3A3C;
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    min-width: 165px;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: #2C2C2E;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 30);
    selection-background-color: #0A84FF;
    outline: 0;
}}
QRadioButton {{
    color: #F5F5F7;
    font-size: 12.5px;
    spacing: 8px;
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

    cb = QComboBox()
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
    """Окно настроек AURA 5.6: базовые разделы + плавно появляющиеся темы для включённых модулей."""
    _upd_check_sig = pyqtSignal(bool, dict)
    _upd_apply_sig = pyqtSignal(bool, str, int)

    def __init__(self, overlay):
        super().__init__(None)
        self._ov = overlay
        self.setObjectName("SettingsRoot")
        self.setWindowTitle(f"AURA {APP_VERSION} — Настройки")
        self.setMinimumSize(800, 600)
        self.resize(840, 660)
        self.setStyleSheet(_SETTINGS_STYLE)

        self._res_timer = QTimer(self)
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
        self._update_resources_label()
        self._sync_dynamic_tabs(animated=False)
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
        btn = QPushButton(label)
        btn.setCheckable(True)
        btn.setProperty("class", "NavBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        sidebar.setFixedWidth(225)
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
        nav_container = QWidget()
        nav_lay = QVBoxLayout(nav_container)
        nav_lay.setContentsMargins(0, 4, 2, 4)
        nav_lay.setSpacing(3)

        base_pages = [
            ("Общие", self._build_general_page()),
            ("Модули", self._build_modules_page()),
            ("Голос (TTS / RVC)", self._build_voice_page()),
            ("Музыка и YouTube", self._build_media_page()),
            ("Память", self._build_memory_page()),
            ("Экран и Интерфейс", self._build_ui_page()),
        ]
        for idx, (label, widget) in enumerate(base_pages):
            self._add_nav_item(nav_lay, label, widget, checked=(idx == 0))

        self._mod_sec_lbl = QLabel("МОДУЛИ")
        self._mod_sec_lbl.setObjectName("SideSection")
        nav_lay.addWidget(self._mod_sec_lbl)

        dynamic_defs = [
            ("wedding", "Свадьба ♡", self._build_wedding_page()),
            ("google_search", "Поиск в Google", self._build_google_page()),
            ("telegram", "Telegram", self._build_telegram_page()),
            ("tg_voice", "Голосовые в ТГ", self._build_tg_voice_page()),
            ("tg_files", "Файлы в ТГ", self._build_tg_files_page()),
            ("second_brain", "Второй мозг", self._build_second_brain_page()),
            ("voice_mic", "Микрофон и Отклик", self._build_mic_page()),
            ("timers_notes", "Таймеры и Заметки", self._build_timers_notes_page()),
            ("idle_chat", "Бездействие", self._build_idle_page()),
            ("soundcloud", "SoundCloud", self._build_soundcloud_page()),
            ("global_hotkey", "Глобальный хоткей", self._build_hotkey_page()),
            ("eye_care", "Забота о глазах", self._build_eye_care_page()),
            ("auto_updater", "Автообновление", self._build_updater_page()),
        ]
        for tab_key, label, widget in dynamic_defs:
            btn, page_idx = self._add_nav_item(nav_lay, label, widget, checked=False)
            anim = QPropertyAnimation(btn, b"maximumHeight", self)
            anim.setDuration(210)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._dynamic_nav[tab_key] = (btn, page_idx, anim)

        self._nav_lay = nav_lay
        for spec in get_modules_by_category("custom"):
            if spec.settings_schema:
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
        btn = QPushButton(spec.title)
        btn.setCheckable(True)
        btn.setProperty("class", "NavBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self._sync_dynamic_tabs(animated=True)
        self._update_resources_label()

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
        d_lay.addWidget(factory_btn)

        return _wrap_page("Общие", [name_card, sec_card, res_card, pc_card, debug_card])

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

    def _apply_name(self) -> None:
        raw = self._name_edit.text().strip()
        if not raw:
            return
        new_name = set_assistant_name(raw)
        self._ov.input_box.setPlaceholderText(self._ov._get_input_placeholder())
        self._ov._vn_box.refresh_name()
        self._ov._sync_wake_word()
        self._ov._set_bot_text(f"Теперь меня зовут {new_name}!")

    # --- 2. Модули (с кнопкой + для добавления своих модулей) ---

    def _build_modules_page(self) -> QWidget:
        plus_btn = QPushButton("+ Подключить модуль (.py)")
        plus_btn.setObjectName("PlusBtn")
        plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_btn.clicked.connect(self._open_add_custom_module)

        base_card, b_lay = _make_card("Базовый движок (взаимоисключающий)")
        base_group = QButtonGroup(self)
        base_group.setExclusive(True)
        cur_base = get_base_module()
        for spec in get_modules_by_category("base"):
            rb = QRadioButton(spec.title)
            rb.setChecked(spec.id == cur_base)
            rb.toggled.connect(lambda checked, mid=spec.id: checked and self._ov._select_base_module(mid))
            base_group.addButton(rb)
            b_lay.addWidget(rb)
            desc = QLabel(f"    {spec.description}")
            desc.setObjectName("Hint")
            desc.setWordWrap(True)
            b_lay.addWidget(desc)

        all_extras = get_modules_by_category("extra")
        tg_specs = [m for m in all_extras if m.id in TELEGRAM_MODULE_IDS]
        other_extras = [m for m in all_extras if m.id not in TELEGRAM_MODULE_IDS]

        tg_card, tg_lay = _make_card("Telegram (отдельная тематика)")
        for idx, spec in enumerate(tg_specs):
            _add_toggle_row(
                tg_lay,
                spec.title,
                spec.description,
                is_module_enabled(spec.id),
                lambda checked, mid=spec.id: self._on_module_toggled(mid, checked),
            )
            if idx < len(tg_specs) - 1:
                _add_divider(tg_lay)

        extra_card, e_lay = _make_card("Дополнительные модули (автоматически подключаются в Инструкцию)")
        for idx, spec in enumerate(other_extras):
            _add_toggle_row(
                e_lay,
                spec.title,
                spec.description,
                is_module_enabled(spec.id),
                lambda checked, mid=spec.id: self._on_module_toggled(mid, checked),
            )
            if idx < len(other_extras) - 1:
                _add_divider(e_lay)

        # Карточка пользовательских модулей
        custom_card, c_lay = _make_card("Пользовательские модули (modules/custom)")
        self._custom_list_layout = QVBoxLayout()
        self._custom_list_layout.setSpacing(8)
        c_lay.addLayout(self._custom_list_layout)
        self._rebuild_custom_modules_list()

        paid_card, p_lay = _make_card("Расширенные модули")
        paid_list = get_modules_by_category("paid")
        for idx, spec in enumerate(paid_list):
            _add_toggle_row(p_lay, f"★ {spec.title}", spec.description, False, lambda _c: None, enabled=False)
            if idx < len(paid_list) - 1:
                _add_divider(p_lay)

        return _wrap_page("Модули", [base_card, tg_card, extra_card, custom_card, paid_card], header_extra=plus_btn)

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

        customs = get_modules_by_category("custom")
        if not customs:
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

    def _delete_custom_module(self, mod_id: str) -> None:
        ok, _msg = remove_custom_module(mod_id)
        if ok:
            self._rebuild_custom_modules_list()
            self._ov._refresh_module_ui()

    # --- 3. Голос (TTS / RVC) ---

    def _build_voice_page(self) -> QWidget:
        tts_card, t_lay = _make_card("Синтез речи (TTS / RVC)")
        _add_toggle_row(
            t_lay,
            "Включить озвучку",
            "Отключает или включает голос помощницы.",
            not self._ov._voice_muted,
            lambda checked: self._set_voice_enabled(checked),
        )
        _add_divider(t_lay)
        _add_combo_row(
            t_lay,
            "Пресет голоса",
            self._ov.worker.get_voice_presets(),
            self._ov._current_preset,
            self._ov._select_preset,
        )
        _add_divider(t_lay)
        _add_combo_row(
            t_lay,
            "Громкость голоса",
            [(v, f"{v}%") for v in (20, 40, 60, 80, 100)],
            self._ov._voice_volume,
            self._ov._select_voice_volume,
        )
        _add_divider(t_lay)
        _add_combo_row(
            t_lay,
            "Тон RVC (pitch)",
            [(p, f"{p:+d}") for p in (-4, -2, 0, 2, 4, 6, 8)],
            self._ov._rvc_pitch,
            self._ov._select_rvc_pitch,
        )
        _add_divider(t_lay)
        _add_toggle_row(
            t_lay,
            "Аудио-эффекты эмоций",
            "Лёгкая эквализация под настроение (радость, смущение, любовь).",
            self._ov._emotion_fx,
            self._ov._toggle_emotion_fx,
        )
        _add_divider(t_lay)
        rvc_btn = QPushButton("Открыть папку голосов (assets/rvc)")
        rvc_btn.setObjectName("MacSecondary")
        rvc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rvc_btn.clicked.connect(self._ov._open_rvc_dir)
        t_lay.addWidget(rvc_btn)

        return _wrap_page("Голос (TTS / RVC)", [tts_card])

    def _set_voice_enabled(self, enabled: bool) -> None:
        self._ov._voice_muted = not bool(enabled)
        self._ov.worker.set_muted(self._ov._voice_muted)

    # --- 4. Музыка и YouTube ---

    def _build_media_page(self) -> QWidget:
        card, lay = _make_card("Музыка, YouTube и SoundCloud")
        _add_combo_row(
            lay,
            "Общая громкость (музыка / YouTube / SoundCloud)",
            [(v, f"{v}%") for v in (10, 20, 30, 40, 60, 80, 100)],
            self._ov._music_volume,
            self._ov._select_music_volume,
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "YouTube плеер",
            [
                ("browser", "Браузер (сразу видео, рекомендуется для Windows)"),
                ("ffplay", "ffplay (мини-окно)"),
                ("mpv", "mpv (лёгкое окно)"),
            ],
            self._ov._yt_player,
            self._ov._select_yt_player,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "YouTube: только звук",
            "Воспроизводить только аудио без окна видео (для ffplay / mpv).",
            self._ov._yt_audio_only,
            self._ov._toggle_yt_audio_only,
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Размер мини-окна YouTube",
            [(s, s) for s in ("480x270", "640x360", "854x480", "1280x720")],
            self._ov._yt_window_size,
            self._ov._select_yt_window_size,
        )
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
        _add_toggle_row(
            m_lay,
            "Долгосрочная память (memory.json)",
            "Помощница запоминает факты, команды // и ссылки на твои страницы (например TikTok, GitHub) и открывает их по просьбе.",
            self._ov._memory_enabled,
            self._ov._toggle_memory_enabled,
        )
        _add_divider(m_lay)
        _add_combo_row(
            m_lay,
            "Повтор инструкций и памяти",
            [(n, f"Каждые {n} сообщ.") for n in (2, 3, 5, 7, 10)],
            self._ov._remind_every,
            self._ov._select_remind_every,
        )

        actions_card, a_lay = _make_card("Управление памятью и диалогом")
        buttons = [
            ("Новый чат DeepSeek (memory.json сохранится)", "MacPrimary", self._ov._on_reset_memory),
            ("Открыть memory.json", "MacSecondary", self._ov._open_memory_file),
            ("Открыть архив памяти (memory_old.json)", "MacSecondary", self._ov._open_old_memory_file),
            ("Восстановить последний архив памяти", "MacSecondary", self._ov._restore_old_memory),
            ("Очистить memory.json в архив", "MacDanger", self._ov._archive_memory_only),
        ]
        for title, obj_name, fn in buttons:
            btn = QPushButton(title)
            btn.setObjectName(obj_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(fn)
            a_lay.addWidget(btn)

        return _wrap_page("Память", [mem_card, actions_card])

    # --- 6. Экран и Интерфейс ---

    def _build_ui_page(self) -> QWidget:
        card, lay = _make_card("Оверлей, скриншоты и браузер")
        _add_combo_row(
            lay,
            "Стиль интерфейса",
            [
                ("vn_pixel", "Пиксельный розовый VN-чат (по умолчанию)"),
                ("classic", "Классический тёмный (macOS)"),
                ("sakura_glass", "Нежная сакура (пастельное стекло)"),
                ("cyber_mono", "Монохром / Терминал (чёрно-белый)"),
            ],
            self._ov._chat_style,
            self._ov._select_chat_style,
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
        _add_combo_row(
            lay,
            "Автоскрытие баббла реплик",
            [(0, "Не скрывать"), (10_000, "10 секунд"), (20_000, "20 секунд"), (40_000, "40 секунд"), (60_000, "60 секунд")],
            self._ov._bubble_autohide_ms,
            self._ov._select_bubble_autohide,
        )
        _add_divider(lay)
        _add_toggle_row(
            lay,
            "Режим наблюдения",
            "Периодически смотрит экран и коротко комментирует, чем ты занят.",
            self._ov._watch_mode,
            self._ov._toggle_watch_mode,
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Интервал наблюдения",
            [(m, f"{m} минут") for m in (2, 5, 10, 15, 30)],
            self._ov._watch_interval_min,
            self._ov._select_watch_interval,
        )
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
            "Подписывать сообщения в Telegram",
            "Добавлять верхнюю шапку, чтобы отличать её реплики от твоих.",
            self._ov._tg_prefix,
            self._ov._toggle_tg_prefix,
        )
        _add_divider(lay)
        _add_combo_row(
            lay,
            "Стиль подписи",
            [(s, s) for s in TG_PREFIX_STYLES],
            self._ov._tg_prefix_text if self._ov._tg_prefix_text in TG_PREFIX_STYLES else TG_PREFIX_STYLES[0],
            self._ov._select_tg_prefix_text,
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

        custom_pref = QPushButton("Задать свой текст подписи…")
        custom_pref.setObjectName("MacSecondary")
        custom_pref.setCursor(Qt.CursorShape.PointingHandCursor)
        custom_pref.clicked.connect(self._ov._edit_custom_tg_prefix)
        lay.addWidget(custom_pref)

        return _wrap_page("Telegram", [card])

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
        card, lay = _make_card("Микрофон и отклик по имени")
        _add_toggle_row(
            lay,
            f"Откликаться на имя («{get_assistant_name()}»)",
            "Фоновое прослушивание: при отклике загорается кнопка микрофона.",
            is_module_enabled("wake_word"),
            self._ov._toggle_wake_word,
        )
        _add_divider(lay)
        cur_pause = float(load_settings().get("stt_pause_sec", 1.8))
        _add_combo_row(
            lay,
            "Пауза до отправки речи",
            [(1.2, "1.2 сек (быстро)"), (1.8, "1.8 сек (стандарт)"), (2.5, "2.5 сек (длинные паузы)"), (3.5, "3.5 сек (очень долго)")],
            cur_pause if cur_pause in (1.2, 1.8, 2.5, 3.5) else 1.8,
            lambda val: update_settings(stt_pause_sec=float(val)),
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
            "Громкость SoundCloud (общая с музыкой)",
            [(v, f"{v}%") for v in (10, 20, 30, 40, 60, 80, 100)],
            self._ov._music_volume,
            self._ov._select_music_volume,
        )
        _add_divider(lay)
        hint = QLabel(
            "Изменение громкости применяется на лету к играющему треку SoundCloud (через mpv IPC / PulseAudio). "
            "Включается фразой вроде «включи на саундклауд ...»."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        return _wrap_page("SoundCloud", [card])

    def _build_hotkey_page(self) -> QWidget:
        card, lay = _make_card("Глобальный хоткей вызова / скрытия")
        desc = QLabel(
            "Быстро прячет оверлей и все его диалоговые окна во время игры или демонстрации экрана "
            "и возвращает их обратно одной комбинацией клавиш.\n"
            "На Linux для работы глобальных клавиш нужен пакет pynput (pip install pynput)."
        )
        desc.setObjectName("Hint")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        _add_divider(lay)

        cur_combo = get_hotkey_combo()
        presets = [
            ("alt+a", "Alt + A (по умолчанию)"),
            ("ctrl+alt+a", "Ctrl + Alt + A"),
            ("alt+q", "Alt + Q"),
            ("ctrl+shift+a", "Ctrl + Shift + A"),
            ("f9", "F9"),
        ]
        _add_combo_row(
            lay,
            "Быстрый выбор комбинации",
            presets,
            cur_combo if any(p[0] == cur_combo for p in presets) else "alt+a",
            self._apply_hotkey_combo,
        )
        _add_divider(lay)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._hotkey_edit = QLineEdit(cur_combo)
        self._hotkey_edit.setPlaceholderText("Например: alt+a или ctrl+alt+x")
        save_btn = QPushButton("Применить")
        save_btn.setObjectName("MacPrimary")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(lambda: self._apply_hotkey_combo(self._hotkey_edit.text()))
        row.addWidget(self._hotkey_edit, stretch=1)
        row.addWidget(save_btn)
        lay.addLayout(row)

        return _wrap_page("Глобальный хоткей", [card])

    def _apply_hotkey_combo(self, combo: str) -> None:
        clean = set_hotkey_combo(str(combo))
        if hasattr(self, "_hotkey_edit"):
            self._hotkey_edit.setText(clean)
        self._ov._reload_global_hotkey()
        self._ov._set_bot_text(f"Глобальный хоткей обновлён: {clean.upper()}")

    def _build_eye_care_page(self) -> QWidget:
        card, lay = _make_card("Таймер 20-20-20 и забота о глазах")
        desc = QLabel(
            "Мягкое локальное напоминание (без запросов к DeepSeek) со спрайтом sleepy.png или idea.png: "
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
