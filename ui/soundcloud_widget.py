"""Встроенная секция SoundCloud внутри единой панели чата AURA:
полностью наследует пиксельный стиль выбранного скина (vn_pixel / neko_pixel / cyber_mono / classic),
использует кастомный PinkComboBox и синхронизированный PinkParticleSlider."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.event_bus import event_bus
from core.settings import load_settings, update_settings
from ui.setup_wizard import PinkComboBox, PinkParticleSlider

_SANS = "'Segoe UI', -apple-system, 'SF Pro Text', sans-serif"
_MONO = "'JetBrains Mono', 'Consolas', monospace"

_SC_PALETTES: dict[str, dict[str, str]] = {
    "vn_pixel": {
        "div": "rgba(249, 181, 208, 130)",
        "btn_bg": "#3A1F3E",
        "btn_hov": "#FF5C9E",
        "btn_fg": "#FFD8E8",
        "btn_bord": "#F9B5D0",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO,
    },
    "neko_pixel": {
        "div": "rgba(255, 183, 197, 135)",
        "btn_bg": "#402631",
        "btn_hov": "#FF759F",
        "btn_fg": "#FFE5B4",
        "btn_bord": "#FFB7C5",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO,
    },
    "cyber_mono": {
        "div": "rgba(245, 245, 247, 140)",
        "btn_bg": "#141418",
        "btn_hov": "#3A3A44",
        "btn_fg": "#FFFFFF",
        "btn_bord": "#F5F5F7",
        "rad": "0px",
        "bw": "2px",
        "font": _MONO,
    },
    "classic": {
        "div": "rgba(255, 255, 255, 38)",
        "btn_bg": "#3A2236",
        "btn_hov": "#FF5C9E",
        "btn_fg": "#FFE4F0",
        "btn_bord": "#FF85B6",
        "rad": "8px",
        "bw": "1.5px",
        "font": _SANS,
    },
}


class SoundCloudWidget(QWidget):
    """Секция SoundCloud — единое целое с полем ввода чата (без отдельной внешней рамки)."""

    def __init__(self, overlay, parent=None):
        super().__init__(parent)
        self._ov = overlay
        self._ui_scale = 1.0
        self._theme = "vn_pixel"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._build_ui()
        self.apply_theme(self._ov._chat_style)
        event_bus.on_music_volume_changed.connect(self._on_external_volume)

    def _build_ui(self) -> None:
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 2, 0, 0)
        self._lay.setSpacing(5)

        self._div = QFrame()
        self._div.setFixedHeight(1)
        self._lay.addWidget(self._div)

        pl_row = QHBoxLayout()
        pl_row.setSpacing(4)
        self._pl_combo = PinkComboBox(self, pixel_theme=self._theme)
        self._pl_combo.setFixedHeight(28)
        self._reload_playlists()
        pl_row.addWidget(self._pl_combo, stretch=1)

        self._play_pl = QPushButton("▶")
        self._play_pl.setFixedSize(28, 28)
        self._play_pl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_pl.setToolTip("Включить выбранный плейлист")
        self._play_pl.clicked.connect(self._play_selected_playlist)
        pl_row.addWidget(self._play_pl)

        self._add_pl = QPushButton("+")
        self._add_pl.setFixedSize(28, 28)
        self._add_pl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_pl.setToolTip("Добавить свой плейлист, жанр или ссылку SoundCloud")
        self._add_pl.clicked.connect(self._add_playlist)
        pl_row.addWidget(self._add_pl)
        self._lay.addLayout(pl_row)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(4)
        self._ctrl_btns: list[QPushButton] = []
        for icon_txt, cmd in (("⏮", "music_prev"), ("⏯", "music_pause"), ("⏭", "music_next"), ("⏹", "music_stop")):
            b = QPushButton(icon_txt)
            b.setFixedSize(28, 28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, cn=cmd: self._ov._run_quick_sys_cmd(cn))
            self._ctrl_btns.append(b)
            ctrl.addWidget(b)

        self._vol_slider = PinkParticleSlider(value=int(self._ov._music_volume), parent=self)
        self._vol_slider.valueChanged.connect(self._on_slider_live)
        self._vol_slider.sliderReleased.connect(self._on_slider_released)
        ctrl.addWidget(self._vol_slider, stretch=1)
        self._lay.addLayout(ctrl)

        self.setFixedHeight(72)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.75, min(1.5, float(scale)))
        self._ui_scale = s
        bh = max(22, int(round(28 * s)))
        bw = max(22, int(round(28 * s)))
        self._pl_combo.setFixedHeight(bh)
        self._play_pl.setFixedSize(bw, bh)
        self._add_pl.setFixedSize(bw, bh)
        for b in self._ctrl_btns:
            b.setFixedSize(bw, bh)
        self._vol_slider.setFixedHeight(max(18, int(round(24 * s))))
        self.setFixedHeight(int(round(bh * 2 + 16)))
        self.apply_theme(self._theme)

    def _on_slider_live(self, val: int) -> None:
        event_bus.on_music_volume_changed.emit(int(val))

    def _on_slider_released(self, val: int) -> None:
        self._ov._select_music_volume(int(val))

    def _on_external_volume(self, val: int) -> None:
        self._vol_slider.setValue(int(val))

    def _reload_playlists(self) -> None:
        self._pl_combo.clear()
        saved = load_settings().get("sc_playlists")
        items = saved if isinstance(saved, list) and saved else [
            "phonk", "lofi hip hop", "ambient electronic", "synthwave", "anime ost"
        ]
        for it in items:
            self._pl_combo.addItem(str(it))

    def _add_playlist(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "SoundCloud плейлист / аккаунт",
            "Введи название плейлиста, жанр или ссылку/ник аккаунта SoundCloud:",
        )
        clean = text.strip()
        if ok and clean:
            saved = list(load_settings().get("sc_playlists") or ["phonk", "lofi hip hop", "ambient electronic"])
            if clean not in saved:
                saved.append(clean)
                update_settings(sc_playlists=saved)
                self._reload_playlists()
                self._pl_combo.setCurrentText(clean)

    def _play_selected_playlist(self) -> None:
        q = self._pl_combo.currentText().strip()
        if q:
            self._ov._run_quick_sys_cmd(f"sc_play | {q} | 15")

    def apply_theme(self, style: str) -> None:
        self._theme = style if style in _SC_PALETTES else "vn_pixel"
        pal = _SC_PALETTES[self._theme]
        fs = max(9.0, round(11.5 * self._ui_scale, 1))
        self._div.setStyleSheet(f"background-color: {pal['div']}; border: none;")
        self._pl_combo.apply_style(pixel_theme=self._theme, scale=self._ui_scale)
        btn_css = f"""
            QPushButton {{
                background-color: {pal['btn_bg']};
                color: {pal['btn_fg']};
                border: {pal['bw']} solid {pal['btn_bord']};
                border-radius: {pal['rad']};
                font-size: {fs}px;
                font-weight: 700;
                font-family: {pal['font']};
                padding: 0px;
            }}
            QPushButton:hover {{
                background-color: {pal['btn_hov']};
                color: #FFFFFF;
                border: {pal['bw']} solid #FFFFFF;
            }}
        """
        self._play_pl.setStyleSheet(btn_css)
        self._add_pl.setStyleSheet(btn_css)
        for b in self._ctrl_btns:
            b.setStyleSheet(btn_css)
