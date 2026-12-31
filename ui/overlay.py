import math
import os
from pathlib import Path
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

from PyQt6.QtCore import (
    Qt,
    QThread,
    pyqtSignal,
    QPoint,
    QPointF,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QEasingCurve,
    QTimer,
    QSize,
    QRect,
    QRectF,
)
from PyQt6.QtGui import (
    QPixmap,
    QImage,
    QAction,
    QActionGroup,
    QIcon,
    QPainter,
    QPen,
    QColor,
    QCursor,
    QPainterPath,
    QLinearGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QGridLayout,
    QVBoxLayout,
    QHBoxLayout,
    QMenu,
    QGraphicsOpacityEffect,
    QSizePolicy,
    QInputDialog,
    QScrollArea,
    QFrame,
)

import config
from config import (
    BUBBLE_AUTOHIDE_MS,
    CHAT_URL_FILE,
    DEFAULT_SPRITE_SCALE,
    DELAYED_SCREEN_SEC,
    LOG_FILE,
    SC_PLAYER,
    SLOTS_DIR,
    get_slot_file,
    HEADLESS,
    LONG_TEXT_SIDE,
    LONG_TEXT_THRESHOLD,
    GLOBAL_MEMORY_FILE,
    MEMORY_FILE,
    MEMORY_OLD_FILE,
    MEMORY_REMIND_EVERY,
    MUSIC_VOLUME,
    NOTES_FILE,
    NOTES_PING_MINUTES,
    SETTINGS_FILE,
    TIMERS_FILE,
    REACTIONS_DIR,
    RVC_DIR,
    RVC_PITCH_SHIFT,
    SECOND_BRAIN_EVERY,
    SPRITES_DIR,
    STREAM_MODE_INTERVAL_MIN,
    TG_CHAT_DEBOUNCE_MS,
    TG_CHAT_DEFAULT_MINUTES,
    TG_CHAT_HISTORY_LIMIT,
    TG_CHAT_MAX_REPLIES,
    TG_CHAT_POLL_MS,
    TG_PREFIX_STYLES,
    TG_PREFIX_TEXT,
    WAKE_WORD_ENABLED,
    WINDOW_WIDTH,
    YT_AUDIO_ONLY,
    YT_COOKIES_BROWSER,
    YT_PLAYER,
    YT_WINDOW_SIZE,
)
from datetime import datetime
from core.deepseek_client import DeepSeekClient
from core.mock_client import MockDeepSeekClient
from core.event_bus import event_bus
from core.quick_router import QuickCommandRouter
from core.reaction_sounds import ensure_reactions_dir, play_reaction_sound, split_speech_and_reactions
from core.tts_cache import TTSAudioCache
from core.memory import archive_and_reset_memory, ensure_global_memory_file, ensure_memory_file, restore_last_archive
from core.module_manager import (
    get_assistant_name,
    get_base_module,
    get_modules_by_category,
    is_module_enabled,
    set_assistant_name,
    set_base_module,
    set_module_enabled,
)
from core.settings import get_aura_tag, load_settings, set_aura_tag, update_settings
from modules.voxra_bridge import stop_voxra_background
from core.tts import VoiceEngine
from modules.api_llm import CustomVoiceApiEngine, load_custom_api_config
from modules.eye_care import EyeCareTracker
from modules.global_hotkey import GlobalHotkeyController
from modules.idle_chat import IdleChatTracker
from modules.letter_swap import apply_letter_swap
from modules.resource_monitor import ResourceMonitor
from modules.tg_voice import synthesize_voice_mp3
from modules.timers_notes import poll_due_timers
from modules.voice_input import VoiceInputController
from modules.wedding import accept_proposal, is_married
from ui.guide_window import GuideWindow
from ui.long_text_panel import LongTextPanel
from modules.tg_watcher import format_watcher_greeting, tg_watcher
from modules.window_watcher import window_watcher
from ui.settings_window import SettingsWindow
from ui.soundcloud_widget import SoundCloudWidget, ThemedOverlayButton
from ui.vn_chat_box import NameBadgeWidget, PixelDialogueBox, draw_themed_box_frame

IS_WINDOWS = sys.platform == "win32"
WATCH_MODE_DEFAULT = bool(getattr(config, "WATCH_MODE_ENABLED", False))
WATCH_INTERVAL_DEFAULT = int(getattr(config, "WATCH_INTERVAL_MIN", 5))

_FONT_STACK = "'Segoe UI', -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif"
_GOODBYE_PHRASES: tuple[tuple[str, str], ...] = (
    ("wink", "Пока-пока! Не скучай без меня, ладно? <3"),
    ("love", "Уже ухожу отдыхать, скоро увидимся! <3"),
    ("happy", "Пока! Если понадоблюсь — просто позови меня снова! <3"),
    ("shy", "До встречи! Буду ждать тебя на рабочем столе... <3"),
)
_BUBBLE_SLOT_HEIGHT = 176  # фиксированный слот под баббл -> окно не дёргается на Windows!

_MENU_STYLE = """
    QMenu {
        background-color: rgba(38, 38, 42, 242);
        color: #FFFFFF;
        border: 1px solid rgba(255, 255, 255, 35);
        border-radius: 10px;
        padding: 4px;
    }
    QMenu::item {
        padding: 6px 18px;
        border-radius: 6px;
    }
    QMenu::item:selected {
        background-color: rgba(255, 255, 255, 40);
    }
    QMenu::item:disabled {
        color: rgba(255, 255, 255, 110);
    }
    QMenu::separator {
        height: 1px;
        background: rgba(255, 255, 255, 25);
        margin: 4px 10px;
    }
"""


def _trim_bottom_alpha(pixmap: QPixmap) -> QPixmap:
    img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = img.width(), img.height()
    bottom = h - 1
    while bottom > 0:
        has_pixel = False
        for x in range(0, w, 2):
            if img.pixelColor(x, bottom).alpha() > 36:
                has_pixel = True
                break
        if has_pixel:
            break
        bottom -= 1
    if bottom < h - 1:
        return pixmap.copy(0, 0, w, bottom + 1)
    return pixmap


def _make_timer_icon(color: str = "#FFB3D4") -> QIcon:
    """Рисует аккуратную иконку таймера/часов для индикатора очереди сообщений."""
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    # Верхняя кнопка секундомера
    p.drawLine(9, 3, 15, 3)
    p.drawLine(12, 3, 12, 5)
    # Циферблат
    p.drawEllipse(QRectF(4.5, 5.5, 15.0, 15.0))
    # Стрелки
    p.drawLine(12, 13, 12, 9)
    p.drawLine(12, 13, 15, 15)
    p.end()
    return QIcon(pix)


def _make_eye_icon(color: str = "#E5E5EA") -> QIcon:
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    path = QPainterPath()
    path.moveTo(2.5, 12.0)
    path.quadTo(12.0, 4.2, 21.5, 12.0)
    path.quadTo(12.0, 19.8, 2.5, 12.0)
    p.drawPath(path)

    p.drawEllipse(QRectF(9.0, 9.0, 6.0, 6.0))
    p.end()
    return QIcon(pix)


def _make_camera_icon(color: str = "#FF8A8E") -> QIcon:
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor(color), 1.65)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    p.drawRoundedRect(QRectF(3.0, 7.2, 18.0, 12.2), 2.8, 2.8)
    top = QPainterPath()
    top.moveTo(7.8, 7.2)
    top.lineTo(9.4, 4.6)
    top.lineTo(14.6, 4.6)
    top.lineTo(16.2, 7.2)
    p.drawPath(top)
    p.drawEllipse(QRectF(8.6, 9.9, 6.8, 6.8))
    p.end()
    return QIcon(pix)


def _make_mic_icon(color: str = "#E5E5EA") -> QIcon:
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    p.drawRoundedRect(QRectF(9.0, 3.5, 6.0, 10.0), 3.0, 3.0)
    path = QPainterPath()
    path.moveTo(6.0, 11.5)
    path.quadTo(6.0, 17.0, 12.0, 17.0)
    path.quadTo(18.0, 17.0, 18.0, 11.5)
    p.drawPath(path)
    p.drawLine(12, 17, 12, 20)
    p.drawLine(9, 20, 15, 20)
    p.end()
    return QIcon(pix)


def _is_image_blank(pixmap: QPixmap) -> bool:
    if pixmap.isNull() or pixmap.width() < 10 or pixmap.height() < 10:
        return True
    img = pixmap.toImage()
    w, h = img.width(), img.height()
    for fx in (0.2, 0.5, 0.8):
        for fy in (0.2, 0.5, 0.8):
            c = img.pixelColor(int(w * fx), int(h * fy))
            if c.red() > 5 or c.green() > 5 or c.blue() > 5:
                return False
    return True


def _open_file_native(path: Path) -> None:
    if IS_WINDOWS:
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])



_RE_TTS_HEARTS = re.compile(r"(?:<\s*3+|[♡♥❤❤️💖💕💗💓💞💘💝]+)", flags=re.IGNORECASE)
_RE_TTS_SQUEAL = re.compile(r"(?:,\s*)?\bу+и{3,}\b[!.,?\s]*", flags=re.IGNORECASE)


def _clean_for_tts(text: str) -> str:
    """Убирает <3, сердечки и визг «уиииииииии» перед озвучкой, оставляя их в тексте баббла."""
    if not text:
        return ""
    out = _RE_TTS_HEARTS.sub("", text)
    out = _RE_TTS_SQUEAL.sub("", out)
    out = re.sub(r"\s+([.,!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()



class SakuraPetalsOverlay(QWidget):
    """Прозрачный некликабельный оверлей сакуры на всю виртуальную область всех мониторов.
    На Linux X11 использует X11BypassWindowManagerHint, чтобы WM (Mutter/GNOME) не перекидывал его на другой экран."""

    def __init__(self, anchor_overlay):
        super().__init__(None)
        self._anchor = anchor_overlay
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        if sys.platform.startswith("linux"):
            flags |= Qt.WindowType.X11BypassWindowManagerHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        saved = load_settings()
        self._petals: list[dict[str, float]] = []
        self._spawning = True
        self._virtual_geo: QRect | None = None
        self._max_petals = max(10, min(150, int(saved.get("sakura_petals_count", 40))))
        self._spread = max(10, min(100, int(saved.get("sakura_spread", 45))))
        self._wind_speed = max(0, min(100, int(saved.get("sakura_wind_speed", 35))))
        self._wind_phase = 0.0
        self._gust_strength = 0.4
        self._gust_target = 0.8

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._step)

    def set_max_petals(self, count: int) -> None:
        self._max_petals = max(10, min(150, int(count)))
        if len(self._petals) > self._max_petals:
            self._petals = self._petals[-self._max_petals:]

    def set_spread(self, spread: int) -> None:
        self._spread = max(10, min(100, int(spread)))

    def set_wind_speed(self, wind_speed: int) -> None:
        self._wind_speed = max(0, min(100, int(wind_speed)))

    def start(self) -> None:
        self._spawning = True
        self.sync_to_anchor(force=True)
        self.show()
        if not self._timer.isActive():
            self._timer.start()

    def stop_spawning(self) -> None:
        """Перестаёт создавать новые лепестки, давая уже летящим спокойно долететь."""
        self._spawning = False

    def stop(self) -> None:
        self._timer.stop()
        self._petals.clear()
        self._virtual_geo = None
        self.hide()

    @staticmethod
    def _compute_virtual_geometry() -> QRect:
        screens = QApplication.screens()
        if not screens:
            primary = QApplication.primaryScreen()
            return primary.geometry() if primary else QRect(0, 0, 1920, 1080)
        union = QRect(screens[0].geometry())
        for scr in screens[1:]:
            union = union.united(scr.geometry())
        return union

    def sync_to_anchor(self, force: bool = False) -> None:
        vgeo = self._compute_virtual_geometry()
        if not force and self._virtual_geo == vgeo:
            return
        self._virtual_geo = vgeo
        self.setGeometry(vgeo)

    def _spawn_petal(self) -> None:
        if not self._anchor or not hasattr(self._anchor, "_vn_box") or not self._anchor._vn_box:
            return
        if self._virtual_geo is None:
            self.sync_to_anchor(force=True)
        vn = self._anchor._vn_box
        g_bl = vn.mapToGlobal(QPoint(0, vn.height()))
        local_bl = self.mapFromGlobal(g_bl)
        local_x = float(local_bl.x())
        local_y = float(local_bl.y())
        vn_w = max(40.0, float(vn.width()))
        # Лепестки ВСЕГДА появляются строго из нижней границы бабла Ауры (не из пустоты!)
        spread_f = self._spread / 50.0  # 0.2 .. 2.0
        start_x = local_x + random.uniform(10.0, max(18.0, vn_w - 10.0))
        start_y = local_y - 2.0

        # Разлёт управляет только силой расхождения лепестков веером в стороны после вылета из бабла
        center_x = local_x + vn_w * 0.5
        outward = (start_x - center_x) / max(36.0, vn_w * 0.5)
        base_vx = outward * (1.65 * spread_f) + random.uniform(-1.25 * spread_f, 1.25 * spread_f)
        base_vy = random.uniform(0.50, 1.15)

        self._petals.append({
            "x": start_x,
            "y": start_y,
            "vx": base_vx,
            "vy": max(0.25, base_vy),
            "rot": random.uniform(0.0, 360.0),
            "vrot": random.uniform(-5.0, 5.0),
            "flip": random.uniform(0.0, math.tau),
            "vflip": random.uniform(0.07, 0.16),
            "size": random.uniform(6.0, 11.8),
            "life": 1.0,
            "decay": random.uniform(0.0016, 0.0034),
            "tint": random.uniform(0.0, 1.0),
        })
        if len(self._petals) > self._max_petals:
            self._petals = self._petals[-self._max_petals:]

    def _step(self) -> None:
        if not self.isVisible() or not self._anchor.isVisible():
            return
        wind_norm = self._wind_speed / 100.0  # 0.0 .. 1.0
        wind_k = self._wind_speed / 35.0      # 0.0 .. ~2.86
        spread_f = self._spread / 50.0

        self._wind_phase += 0.032 + 0.02 * wind_k
        # Чем сильнее ветер — тем реже меняется направление (с порогом; и при слабом ветре смена тоже редкая!)
        dir_change_prob = 0.0014 + 0.0031 * ((1.0 - wind_norm) ** 1.6)
        if random.random() < dir_change_prob:
            # Сильный ветер дует уверенно в выбранную сторону (лево или право), а не болтается около нуля
            sign = random.choice((-1.0, 1.0))
            self._gust_target = sign * random.uniform(0.95, 2.35) * wind_k
        self._gust_strength += (self._gust_target - self._gust_strength) * 0.022
        wind = self._gust_strength + (0.45 * wind_k) * math.sin(self._wind_phase * 1.4)

        spawn_prob = min(0.90, max(0.14, self._max_petals / 105.0))
        if self._spawning and len(self._petals) < self._max_petals and random.random() < spawn_prob:
            self._spawn_petal()

        w, h = float(self.width()), float(self.height())
        alive: list[dict[str, float]] = []
        for pt in self._petals:
            turb_x = (0.35 + 0.55 * spread_f) * math.sin(pt["flip"] * 1.3)
            turb_y = (0.16 + 0.28 * wind_k) * math.cos(pt["flip"] * 1.1)
            pt["x"] += pt["vx"] + wind + turb_x
            pt["y"] += pt["vy"] + turb_y
            pt["rot"] = (pt["rot"] + pt["vrot"] + wind * (1.2 + 0.6 * wind_k)) % 360.0
            pt["flip"] += pt["vflip"] * (1.0 + 0.25 * wind_k)
            pt["life"] -= pt["decay"]
            if pt["life"] > 0.02 and -40.0 <= pt["x"] <= w + 40.0 and -40.0 <= pt["y"] <= h + 40.0:
                alive.append(pt)
        self._petals = alive
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._petals:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)

        for pt in self._petals:
            alpha = int(max(0.0, min(1.0, pt["life"])) * 225)
            s = pt["size"]
            flip_scale = max(0.28, abs(math.cos(pt["flip"])))

            p.save()
            p.translate(pt["x"], pt["y"])
            p.rotate(pt["rot"])
            p.scale(1.0, flip_scale)

            petal = QPainterPath()
            petal.moveTo(0.0, -s * 0.65)
            petal.cubicTo(s * 0.75, -s * 0.55, s * 0.85, s * 0.35, s * 0.18, s * 0.78)
            petal.lineTo(0.0, s * 0.52)
            petal.lineTo(-s * 0.18, s * 0.78)
            petal.cubicTo(-s * 0.85, s * 0.35, -s * 0.75, -s * 0.55, 0.0, -s * 0.65)

            grad = QLinearGradient(0.0, -s * 0.65, 0.0, s * 0.78)
            if pt["tint"] > 0.5:
                grad.setColorAt(0.0, QColor(255, 232, 244, alpha))
                grad.setColorAt(1.0, QColor(255, 146, 198, alpha))
            else:
                grad.setColorAt(0.0, QColor(255, 214, 236, alpha))
                grad.setColorAt(1.0, QColor(255, 118, 178, alpha))
            p.setBrush(grad)
            p.drawPath(petal)
            p.restore()
        p.end()



_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


class _AttachmentBadge(QWidget):
    """Значок прикреплённого файла слева от бабла Ауры. При наведении курсора показывает крестик ✕ для удаления."""

    removed = pyqtSignal()

    def __init__(self, theme: str = "vn_pixel"):
        super().__init__(None)
        self._theme = theme
        self._hovered = False
        self._is_image = False
        self._filename = ""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(42, 42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_file(self, path: Path) -> None:
        self._filename = path.name
        self._is_image = path.suffix.lower() in _IMAGE_EXTS
        self._hovered = False
        self.setToolTip(f"Прикреплён файл: {path.name}\n(Наведи и нажми ✕ чтобы убрать)")
        self.update()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.removed.emit()
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._hovered:
            # Красный крестик для удаления файла
            pen = QPen(QColor("#FF5F56"), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(14, 14, 28, 28)
            p.drawLine(28, 14, 14, 28)
        else:
            # Аккуратная векторная иконка документа / изображения
            pen = QPen(QColor("#FFD8E8" if self._theme != "cyber_mono" else "#FFFFFF"), 1.8)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if self._is_image:
                p.drawRoundedRect(QRectF(11, 12, 20, 18), 2.5, 2.5)
                p.drawEllipse(QPointF(16, 17), 1.8, 1.8)
                p.drawLine(13, 27, 19, 21)
                p.drawLine(19, 21, 23, 25)
                p.drawLine(23, 25, 26, 22)
                p.drawLine(26, 22, 29, 27)
            else:
                doc = QPainterPath()
                doc.moveTo(13, 10)
                doc.lineTo(24, 10)
                doc.lineTo(29, 15)
                doc.lineTo(29, 32)
                doc.lineTo(13, 32)
                doc.closeSubpath()
                p.drawPath(doc)
                p.drawLine(24, 10, 24, 15)
                p.drawLine(24, 15, 29, 15)
                p.drawLine(16, 20, 26, 20)
                p.drawLine(16, 24, 26, 24)
                p.drawLine(16, 28, 22, 28)
        p.end()


class _ChatDockPanel(QWidget):
    """Отдельная плавающая панель чата (поле ввода + твой текст + SoundCloud).
    Позволяет задвигать Ауру вплотную в нижний угол экрана, а при нехватке места снизу
    аккуратно переезжает сзади неё наверх!"""

    def __init__(self, overlay):
        super().__init__(None)
        self._ov = overlay
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        self._ov.dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        self._ov.dropEvent(event)

    def enterEvent(self, event) -> None:
        self._ov._panel_hovered = True
        self._ov._show_chat_input()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._ov._panel_hovered = False
        if self._ov._autohide_chat_input:
            self._ov._chat_hide_timer.start(3200)
        super().leaveEvent(event)


class _PixelChatShell(QWidget):
    """Единая рамка панели ввода + SoundCloud: рисует ТОЧНО ТАКУЮ ЖЕ ступенчатую пиксельную рамку, как бабл Ауры!"""

    def __init__(self, parent=None, theme: str = "vn_pixel"):
        super().__init__(parent)
        self._theme = theme
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()




class ThemedContextMenu(QWidget):
    """Кастомное всплывающее меню по ПКМ в едином стиле активного скина (vn_pixel, neko_pixel, cyber_mono, classic)."""

    _PALETTES: dict[str, dict[str, str]] = {
        "vn_pixel": {
            "hdr": "#F9B5D0", "fg": "#FFF5FA", "hov_bg": "#FF5C9E", "hov_fg": "#FFFFFF",
            "act_bg": "rgba(255, 92, 158, 75)", "act_bord": "#FF8EC0", "div": "rgba(249, 181, 208, 75)",
            "danger": "#FF8A8E", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        },
        "neko_pixel": {
            "hdr": "#FFD8A8", "fg": "#FFF6EE", "hov_bg": "#FF759F", "hov_fg": "#FFFFFF",
            "act_bg": "rgba(255, 117, 159, 75)", "act_bord": "#FFD8A8", "div": "rgba(255, 183, 197, 80)",
            "danger": "#FF9AA2", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        },
        "cyber_mono": {
            "hdr": "#A1A1AA", "fg": "#F5F5F7", "hov_bg": "#F5F5F7", "hov_fg": "#0D0D0F",
            "act_bg": "rgba(255, 255, 255, 42)", "act_bord": "#FFFFFF", "div": "rgba(255, 255, 255, 65)",
            "danger": "#FF6961", "rad": "0px", "font": "'JetBrains Mono', 'Consolas', monospace",
        },
        "classic": {
            "hdr": "#FFB3D4", "fg": "#F5F5F7", "hov_bg": "#FF5C9E", "hov_fg": "#FFFFFF",
            "act_bg": "rgba(255, 92, 158, 65)", "act_bord": "#FF85B6", "div": "rgba(255, 255, 255, 35)",
            "danger": "#FF6961", "rad": "8px", "font": _FONT_STACK,
        },
    }

    def __init__(self, theme: str = "vn_pixel", parent=None):
        super().__init__(parent)
        self._theme = theme if theme in self._PALETTES else "vn_pixel"
        self._p = self._PALETTES[self._theme]
        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(225)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(12, 11, 12, 11)
        self._lay.setSpacing(3)

    def add_header(self, title: str) -> None:
        lbl = QLabel(title)
        lbl.setStyleSheet(
            f"background: transparent; color: {self._p['hdr']}; font-size: 10.5px; "
            f"font-weight: 700; font-family: {self._p['font']}; padding: 2px 6px;"
        )
        self._lay.addWidget(lbl)

    def add_separator(self) -> None:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {self._p['div']}; border: none; margin: 3px 4px;")
        self._lay.addWidget(line)

    def add_item(self, text: str, callback, active: bool = False, danger: bool = False) -> None:
        prefix = "● " if active else "  "
        btn = QPushButton(f"{prefix}{text}" if active else text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fg = self._p["danger"] if danger else self._p["fg"]
        bg = self._p["act_bg"] if active else "transparent"
        bord = f"1px solid {self._p['act_bord']}" if active else "1px solid transparent"
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {fg}; border: {bord}; "
            f"border-radius: {self._p['rad']}; padding: 6px 10px; text-align: left; "
            f"font-size: 12px; font-weight: {'700' if active else '600'}; font-family: {self._p['font']}; }}"
            f"QPushButton:hover {{ background-color: {self._p['hov_bg']}; color: {self._p['hov_fg']}; }}"
        )

        def _trigger() -> None:
            self.close()
            if callback:
                callback()

        btn.clicked.connect(_trigger)
        self._lay.addWidget(btn)

    def popup_at(self, global_pos: QPoint) -> None:
        self.adjustSize()
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = min(global_pos.x(), geo.right() - self.width() - 6)
        y = min(global_pos.y(), geo.bottom() - self.height() - 6)
        self.move(max(geo.left() + 6, x), max(geo.top() + 6, y))
        self.show()
        self.raise_()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_themed_box_frame(p, QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0), self._theme)
        p.end()


class BrainWorker(QThread):
    screen_capture_requested = pyqtSignal()
    reply_ready = pyqtSignal(str, str)
    status_changed = pyqtSignal(str)
    tg_chat_requested = pyqtSignal(str, int)
    tg_chat_stop_requested = pyqtSignal()
    shutdown_requested = pyqtSignal()
    restart_requested = pyqtSignal(str)
    tg_messages_polled = pyqtSignal(list)
    speaking_changed = pyqtSignal(bool)
    setting_changed = pyqtSignal(str, object)
    error_action_requested = pyqtSignal(str, str)
    queue_size_changed = pyqtSignal(int)
    status_lamp_changed = pyqtSignal(str)
    tg_unread_polled = pyqtSignal(list)
    ui_action_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._queue_lock = threading.Lock()
        self._user_tasks_queued = 0
        self._tts = VoiceEngine(on_speaking_changed=self.speaking_changed.emit)
        self._tts_cache = TTSAudioCache()
        self._voice_api = CustomVoiceApiEngine()
        ensure_reactions_dir()
        self._quick_router: QuickCommandRouter | None = None
        self._client: DeepSeekClient | None = None
        self._busy = True
        self._pending_show_browser: bool | None = None
        self._screen_event = threading.Event()
        self._screen_result: Path | None = None

    def is_busy(self) -> bool:
        return self._busy or not self._queue.empty()

    def _change_user_queue(self, delta: int) -> None:
        with self._queue_lock:
            self._user_tasks_queued = max(0, self._user_tasks_queued + delta)
            val = self._user_tasks_queued
        self.queue_size_changed.emit(val)

    def _request_screen_capture(self) -> Path | None:
        self._screen_result = None
        self._screen_event.clear()
        self.status_changed.emit("Смотрит экран...")
        self.screen_capture_requested.emit()
        if not self._screen_event.wait(timeout=10.0):
            print("[Screen] Таймаут ожидания скриншота из UI-потока.")
        return self._screen_result

    def provide_screen_capture(self, path: Path | None, geo: tuple[int, int, int, int] | None = None) -> None:
        if geo and self._client and hasattr(self._client, "set_screen_geometry"):
            self._client.set_screen_geometry(*geo)
        self._screen_result = path
        self._screen_event.set()

    def _on_interim_reply(self, emotion: str, text: str) -> None:
        if text and not (self._client and self._client._aborted):
            self.reply_ready.emit(emotion, text)
            self._speak(text, emotion)

    def _on_setting_changed(self, key: str, value: object) -> None:
        self.setting_changed.emit(key, value)

    def _speak_segments(self, cleaned: str, emotion: str = "neutral", cached: bool = False) -> None:
        if not cleaned or getattr(self._tts, "muted", False):
            return
        try:
            from modules.whisper_handsfree import is_external_call_or_mic_busy
            cur_win = window_watcher.get_active_window_title() if hasattr(window_watcher, "get_active_window_title") else ""
            quiet_call, _reason = is_external_call_or_mic_busy(cur_win)
            if quiet_call:
                return
        except Exception:
            pass

        raw_vmode = str(load_settings().get("voice_engine_mode") or load_custom_api_config().voice_mode or "local").strip().lower()
        segments = split_speech_and_reactions(cleaned)
        vol = int(getattr(self._tts, "volume", 100))

        # Режим VOXRA / Voice API (OpenAI TTS): всегда запускаем конвейер по предложениям с prefetch,
        # передачей emotion и мгновенным проигрыванием локальных звуков реакций (0 мс)
        if raw_vmode in ("api", "voxra") and self._voice_api.is_configured():
            threading.Thread(
                target=self._voice_api.speak_pipeline,
                kwargs={
                    "segments": segments,
                    "volume": vol,
                    "on_speaking": self.speaking_changed.emit,
                    "emotion": emotion,
                    "play_reaction_fn": play_reaction_sound,
                },
                daemon=True,
            ).start()
            return

        has_reactions = any(kind == "sound" for kind, _ in segments)
        if not has_reactions:
            if cached:
                self._tts_cache.speak_cached(
                    self._tts, cleaned, emotion=emotion, on_speaking=self.speaking_changed.emit
                )
            else:
                self._tts.speak(cleaned, emotion)
            return

        # Локальный синтез: последовательно проигрываем речь и реальные файлы реакций из assets/reactions/
        def _seq_worker() -> None:
            for seg_type, payload in segments:
                if self._client and self._client._aborted:
                    break
                if seg_type == "sound":
                    self.speaking_changed.emit(True)
                    try:
                        play_reaction_sound(payload, volume=vol)
                    finally:
                        self.speaking_changed.emit(False)
                else:
                    self._tts_cache.speak_cached(
                        self._tts,
                        payload,
                        emotion=emotion,
                        on_speaking=self.speaking_changed.emit,
                        wait=True,
                    )

        threading.Thread(target=_seq_worker, daemon=True).start()

    def _speak(self, text: str, emotion: str = "neutral") -> None:
        cleaned = _clean_for_tts(text)
        if cleaned:
            self._speak_segments(cleaned, emotion=emotion, cached=False)

    def speak_local(self, text: str, emotion: str = "neutral", cached: bool = True) -> None:
        cleaned = _clean_for_tts(text)
        if cleaned:
            self._speak_segments(cleaned, emotion=emotion, cached=cached)

    def analyze_tg_full_history(self, chat_name: str, limit: int, task: str) -> None:
        self._queue.put(("tg_full_history", (chat_name, int(limit), task)))

    def clear_tts_cache(self) -> int:
        return self._tts_cache.clear_cache()

    def switch_memory_slot(self, slot: int) -> None:
        self._queue.put(("switch_slot", int(slot)))

    def clear_current_slot(self) -> None:
        self._queue.put(("clear_slot", None))

    def set_sc_player(self, player: str) -> None:
        self._queue.put(("set_sc_player", str(player)))

    def run_sys_cmd(self, cmd: str) -> None:
        self._queue.put(("run_sys_cmd", str(cmd)))

    # --- Команды диалога и фоновых задач (строгая последовательная очередь) ---

    def ask(self, text: str) -> None:
        self._change_user_queue(+1)
        self._queue.put(("ask", text))

    def ask_with_screen(self, text: str, image_path: str) -> None:
        self._change_user_queue(+1)
        self._queue.put(("ask_screen", (text, image_path)))

    def watch_screen(self, image_path: str, stream_mode: bool = False) -> None:
        self._queue.put(("watch_screen", (image_path, stream_mode)))

    def ping_notes(self) -> None:
        self._queue.put(("ping_notes", None))

    def open_tg_chat(self, chat_name: str) -> None:
        self._queue.put(("open_tg_chat", chat_name))

    def poll_tg_chat(self) -> None:
        self._queue.put(("poll_tg_chat", None))

    def poll_tg_unread(self) -> None:
        self._queue.put(("poll_tg_unread", None))

    def stop_tg_chat(self) -> None:
        self._queue.put(("stop_tg_chat", None))

    def reply_tg_chat(self, chat_name: str, messages: list[str]) -> None:
        self._queue.put(("reply_tg_chat", (chat_name, messages)))

    def reset_memory(self) -> None:
        self._queue.put(("reset", None))

    def open_telegram(self) -> None:
        self._queue.put(("open_tg", None))

    def open_soundcloud_chromium(self) -> None:
        self._queue.put(("open_sc", None))

    # --- Настройки клиента ---

    def set_tg_enabled(self, enabled: bool) -> None:
        self._queue.put(("set_tg_enabled", enabled))

    def set_tg_auto(self, enabled: bool) -> None:
        self._queue.put(("set_tg_auto", enabled))

    def set_tg_prefix(self, enabled: bool) -> None:
        self._queue.put(("set_tg_prefix", enabled))

    def set_tg_prefix_text(self, text: str) -> None:
        self._queue.put(("set_tg_prefix_text", text))

    def set_tg_history_limit(self, limit: int) -> None:
        self._queue.put(("set_tg_history_limit", limit))

    def set_memory_enabled(self, enabled: bool) -> None:
        self._queue.put(("set_memory_enabled", enabled))

    def set_remind_every(self, every: int) -> None:
        self._queue.put(("set_remind_every", every))

    def set_yt_player(self, player: str) -> None:
        self._queue.put(("set_yt_player", player))

    def set_music_volume(self, volume: int) -> None:
        self._queue.put(("set_music_volume", volume))

    def set_yt_audio_only(self, audio_only: bool) -> None:
        self._queue.put(("set_yt_audio_only", audio_only))

    def set_yt_window_size(self, size: str) -> None:
        self._queue.put(("set_yt_window_size", size))

    def set_yt_cookies_browser(self, browser: str) -> None:
        self._queue.put(("set_yt_cookies_browser", browser))

    def set_show_browser(self, show: bool) -> None:
        self._pending_show_browser = show
        if self._client:
            self._client.cancel_current()
        self._queue.put(("set_show_browser", show))

    # --- Настройки голоса (мгновенно) ---

    def set_muted(self, muted: bool) -> None:
        self._tts.set_muted(muted)
        if muted:
            self._voice_api.stop()

    def set_voice_volume(self, volume: int) -> None:
        self._tts.set_volume(volume)

    def set_rvc_pitch(self, pitch: int) -> None:
        self._tts.set_rvc_pitch(pitch)

    def set_emotion_fx(self, enabled: bool) -> None:
        self._tts.set_emotion_fx(enabled)

    def set_voice_preset(self, preset_key: str) -> None:
        self._tts.set_preset(preset_key)
        self._speak("Приветик! Вот так звучит этот голос.")

    def get_voice_presets(self) -> list[tuple[str, str]]:
        return self._tts.get_presets()

    def stop_speaking(self) -> None:
        """Мгновенно перебивает текущую озвучку (TTS / VOXRA / реакции)."""
        try:
            self._tts.stop()
        except Exception:
            pass
        try:
            self._voice_api.stop()
        except Exception:
            pass

    def arm_rasskazhem_egg(self) -> None:
        if self._quick_router is not None:
            self._quick_router.arm_rasskazhem_egg()

    def cancel_current(self) -> None:
        if self._client:
            self._client.cancel_current()

    def stop(self) -> None:
        self._tts.stop()
        self._voice_api.stop()
        self._screen_event.set()
        if self._client:
            self._client.abort()
        self._queue.put(("stop", None))

    def _apply_pending_browser_toggle(self) -> None:
        if self._pending_show_browser is None or not self._client:
            return
        show = self._pending_show_browser
        self._pending_show_browser = None
        self.status_changed.emit("Переключаю браузер...")
        self._client.set_headless(not show)
        self.status_changed.emit("Браузер открыт." if show else "Браузер скрыт в фон.")

    def _check_chat_start_trigger(self) -> None:
        if not self._client:
            return
        if self._client.pending_chat_start:
            target, minutes = self._client.pending_chat_start
            self._client.pending_chat_start = None
            self.tg_chat_requested.emit(target, minutes or 0)
        if getattr(self._client, "pending_stop_tg", False):
            self._client.pending_stop_tg = False
            self.tg_chat_stop_requested.emit()
        if getattr(self._client, "pending_shutdown", False):
            self._client.pending_shutdown = False
            self.shutdown_requested.emit()
        if getattr(self._client, "pending_restart", None):
            note = str(self._client.pending_restart)
            self._client.pending_restart = None
            self.restart_requested.emit(note)
        if getattr(self._client, "pending_ui_action", None):
            act = str(self._client.pending_ui_action)
            self._client.pending_ui_action = None
            self.ui_action_requested.emit(act)

    def run(self) -> None:
        if os.environ.get('AURA_MOCK_MODE') == '1':
            self._client = MockDeepSeekClient(screen_capturer=self._request_screen_capture)
        else:
            self._client = DeepSeekClient(screen_capturer=self._request_screen_capture)
        self._quick_router = QuickCommandRouter(self._client._sys)
        self._client.set_interim_callback(self._on_interim_reply)
        self._client.set_setting_changed_callback(self._on_setting_changed)
        self._client.set_voice_synthesizer(lambda txt, emo: synthesize_voice_mp3(txt, emo, self._tts))
        self._client.set_status_lamp_callback(self.status_lamp_changed.emit)
        try:
            self._busy = True
            self.status_changed.emit("Подключаюсь...")
            emotion, greeting = self._client.start()
            if self._client._aborted:
                return
            if greeting:
                self.reply_ready.emit(emotion, greeting)
                if getattr(self._client, "last_error_kind", None) == "deepseek":
                    self.error_action_requested.emit("deepseek", greeting)
                else:
                    self._speak(greeting, emotion)
            self._busy = False

            while True:
                if self._pending_show_browser is not None:
                    self._busy = True
                    try:
                        self._apply_pending_browser_toggle()
                    except Exception as e:
                        self.reply_ready.emit("angry", f"Сбой браузера: {e}")
                    finally:
                        self._busy = False

                cmd, payload = self._queue.get()
                if cmd in ("ask", "ask_screen"):
                    self._change_user_queue(-1)
                if cmd == "stop" or self._client._aborted:
                    break

                self._busy = True
                self._client.clear_cancel()
                if cmd not in ('poll_tg_chat', 'poll_tg_unread'):
                    self.status_lamp_changed.emit('red')
                try:
                    if cmd == "set_show_browser":
                        self._apply_pending_browser_toggle()
                    elif cmd == "reset":
                        self.status_changed.emit("Открываю новый чат DeepSeek (память сохраняется)...")
                        emotion, reply = self._client.reset_memory(archive_facts=False)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "switch_slot" and isinstance(payload, int):
                        self.status_changed.emit(f"Переключаюсь на ячейку памяти #{payload}...")
                        emotion, reply = self._client.switch_memory_slot(payload)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "clear_slot":
                        self.status_changed.emit("Очищаю ячейку памяти и открываю новый чат...")
                        emotion, reply = self._client.reset_memory(archive_facts=True)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "set_sc_player" and isinstance(payload, str):
                        self._client.set_sc_player(payload)
                    elif cmd == "tg_full_history" and isinstance(payload, tuple):
                        chat_name, limit, task = payload
                        self.status_changed.emit(f"Читаю переписку «{chat_name}»...")
                        emotion, reply = self._client.analyze_tg_full_history(chat_name, limit=limit, user_task=task)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "run_sys_cmd" and isinstance(payload, str):
                        ok, msg = self._client._sys.execute(payload)
                        self.reply_ready.emit("wink" if ok else "sad", msg)
                    elif cmd == "ask" and isinstance(payload, str):
                        # 1. Локальный Zero-Latency роутер (сценарии, громкость, пауза, таймер, Google, закрытие окон, музыка)
                        qr = self._quick_router.route(payload) if self._quick_router else None
                        if qr and qr.handled:
                            if qr.ui_action:
                                self.ui_action_requested.emit(qr.ui_action)
                            self.reply_ready.emit(qr.emotion, qr.reply)
                            self.speak_local(qr.reply, qr.emotion, cached=qr.use_tts_cache)
                        else:
                            actual_prompt = qr.llm_prompt if (qr and qr.llm_prompt) else payload
                            self.status_changed.emit("Печатает...")
                            emotion, reply = self._client.send_message(actual_prompt)
                            if reply and not self._client._aborted:
                                self.reply_ready.emit(emotion, reply)
                                if getattr(self._client, "last_error_kind", None) == "deepseek":
                                    self.error_action_requested.emit("deepseek", reply)
                                else:
                                    self._speak(reply, emotion)
                                self._check_chat_start_trigger()
                    elif cmd == "ask_screen" and isinstance(payload, tuple):
                        text, img_path = payload
                        self.status_changed.emit("Смотрит экран...")
                        emotion, reply = self._client.send_message(text, image_path=img_path)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            if getattr(self._client, "last_error_kind", None) == "deepseek":
                                self.error_action_requested.emit("deepseek", reply)
                            else:
                                self._speak(reply, emotion)
                            self._check_chat_start_trigger()
                    elif cmd == "watch_screen" and isinstance(payload, tuple):
                        img_path, stream_mode = payload
                        emotion, reply = self._client.comment_screen(img_path, stream_mode=stream_mode)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "ping_notes":
                        emotion, reply = self._client.ping_notes()
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "open_tg_chat" and isinstance(payload, str):
                        ok, msg, history, last_is_in = self._client.open_tg_chat_mode(payload)
                        if not ok:
                            self.reply_ready.emit("sad", msg)
                        else:
                            self.status_changed.emit(msg)
                            if last_is_in and not self._client._aborted:
                                emotion, reply = self._client.reply_in_tg_chat(
                                    payload, history_override=history
                                )
                                if reply and not self._client._aborted:
                                    self.reply_ready.emit(emotion, reply)
                                self._check_chat_start_trigger()
                    elif cmd == "poll_tg_chat":
                        new_msgs = self._client.poll_tg_messages()
                        if new_msgs:
                            self.tg_messages_polled.emit(new_msgs)
                    elif cmd == "poll_tg_unread":
                        unread = self._client.poll_tg_unread()
                        if unread:
                            self.tg_unread_polled.emit(unread)
                    elif cmd == "stop_tg_chat":
                        self._client.stop_tg_chat_mode()
                    elif cmd == "reply_tg_chat" and isinstance(payload, tuple):
                        chat_name, msgs = payload
                        emotion, reply = self._client.reply_in_tg_chat(chat_name, msgs)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                        self._check_chat_start_trigger()
                    elif cmd == "open_tg":
                        self._client.open_telegram()
                        self.status_changed.emit("Открыла Telegram Web в браузере.")
                    elif cmd == "open_sc":
                        ok_sc, msg_sc = self._client.open_soundcloud()
                        self.status_changed.emit(msg_sc if ok_sc else f"SoundCloud: {msg_sc}")
                    elif cmd == "set_tg_enabled":
                        self._client.set_tg_enabled(bool(payload))
                    elif cmd == "set_tg_auto":
                        self._client.set_tg_auto(bool(payload))
                    elif cmd == "set_tg_prefix":
                        self._client.set_tg_prefix(bool(payload))
                    elif cmd == "set_tg_prefix_text":
                        self._client.set_tg_prefix_text(str(payload))
                    elif cmd == "set_tg_history_limit":
                        self._client.set_tg_history_limit(int(payload))
                    elif cmd == "set_memory_enabled":
                        self._client.set_memory_enabled(bool(payload))
                    elif cmd == "set_remind_every":
                        self._client.set_remind_every(int(payload))
                    elif cmd == "set_yt_player":
                        self._client.set_yt_player(str(payload))
                    elif cmd == "set_music_volume":
                        self._client.set_music_volume(int(payload))
                    elif cmd == "set_yt_audio_only":
                        self._client.set_yt_audio_only(bool(payload))
                    elif cmd == "set_yt_window_size":
                        self._client.set_yt_window_size(str(payload))
                    elif cmd == "set_yt_cookies_browser":
                        self._client.set_yt_cookies_browser(str(payload))
                except Exception as e:
                    traceback.print_exc()
                    if not self._client._aborted:
                        if cmd == "poll_tg_chat":
                            print(f"[TG Poll] Ошибка: {e}")
                        else:
                            err_msg = f"Сбой: {e}"
                            self.reply_ready.emit("angry", err_msg)
                            self.error_action_requested.emit("general", err_msg)
                finally:
                    self._busy = False
                    if cmd not in ('poll_tg_chat', 'poll_tg_unread'):
                        self.status_lamp_changed.emit('idle')
        except Exception as e:
            traceback.print_exc()
            if not (self._client and self._client._aborted):
                err_msg = f"Ошибка: {e}"
                self.reply_ready.emit("angry", err_msg)
                self.error_action_requested.emit("general", err_msg)
        finally:
            self._busy = False
            try:
                self._client.close()
            except Exception:
                pass


class WaifuOverlay(QWidget):
    # Сигналы из фонового потока распознавания речи в UI-поток
    _stt_result_sig = pyqtSignal(str)
    _stt_status_sig = pyqtSignal(str)
    _stt_error_sig = pyqtSignal(str)
    _stt_state_sig = pyqtSignal(bool)
    _wake_only_sig = pyqtSignal()
    _barge_in_sig = pyqtSignal()
    _hotkey_action_sig = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._drag_pos: QPoint | None = None
        self._single_instance_server = None
        self._screen_capture_depth = 0
        self._attached_file: Path | None = None
        self._sprites: dict[str, QPixmap] = {}
        self._scaled_sprites: dict[str, QPixmap] = {}
        self._is_speaking = False
        self._exiting = False
        self._waiting_farewell_finish = False
        self._farewell_slide_started = False
        self._lamp_override = 'idle'
        self._sc_widget: SoundCloudWidget | None = None
        self._game_windows: dict[str, QWidget] = {}
        self._queued_count = 0
        self._chat_history: list[tuple[str, str, str]] = []
        self._sakura_enabled = bool(load_settings().get('sakura_petals_enabled', False))
        self._sakura_overlay: SakuraPetalsOverlay | None = None
        self._jarvis_hud = None

        # Дополнительные контроллеры
        self._idle_tracker = IdleChatTracker()
        self._eye_care = EyeCareTracker()
        self._hotkey = GlobalHotkeyController(on_action=self._hotkey_action_sig.emit)
        self._hidden_by_hotkey = False
        self._was_long_panel_open = False
        self._resource_monitor = ResourceMonitor()
        self._voice_input = VoiceInputController()
        self._long_panel = LongTextPanel()
        self._guide_window: GuideWindow | None = None
        self._settings_window: SettingsWindow | None = None
        self._chat_style = str(load_settings().get('chat_style', 'vn_pixel') or 'vn_pixel')
        self._autohide_chat_input = bool(load_settings().get('autohide_chat_input', True))
        self._hovered = False
        self._panel_hovered = False
        self._chat_dock_side = 'bottom'
        self._sakura_count = int(load_settings().get('sakura_petals_count', 40))
        self._sakura_spread = int(load_settings().get('sakura_spread', 45))
        self._sakura_wind_speed = int(load_settings().get('sakura_wind_speed', 35))
        self._last_chat_panel_size: tuple[int, int] = (0, 0)
        self._vn_box: PixelDialogueBox | None = None
        self._input_placeholder = str(load_settings().get('input_placeholder', '') or '')

        # Состояние всех настроек (подгружается в _init_worker)
        self._voice_muted = False
        self._current_preset = "raw"
        self._voice_volume = 100
        self._rvc_pitch = RVC_PITCH_SHIFT
        self._emotion_fx = True
        self._wake_word_enabled = WAKE_WORD_ENABLED

        self._music_volume = MUSIC_VOLUME
        self._yt_player = YT_PLAYER
        self._sc_player = SC_PLAYER
        self._sprite_scale = float(load_settings().get('sprite_scale', DEFAULT_SPRITE_SCALE) or DEFAULT_SPRITE_SCALE)
        self._current_emotion = 'neutral'
        self._yt_audio_only = YT_AUDIO_ONLY
        self._yt_window_size = YT_WINDOW_SIZE
        self._yt_cookies_browser = YT_COOKIES_BROWSER

        self._tg_enabled = True
        self._tg_auto = False
        self._tg_prefix = False
        self._tg_prefix_text = TG_PREFIX_TEXT
        self._tg_history_limit = TG_CHAT_HISTORY_LIMIT
        self._chat_duration_min = TG_CHAT_DEFAULT_MINUTES
        self._chat_session_min = TG_CHAT_DEFAULT_MINUTES

        self._memory_enabled = True
        self._remind_every = MEMORY_REMIND_EVERY
        self._second_brain_every = SECOND_BRAIN_EVERY
        self._delayed_screen_sec = DELAYED_SCREEN_SEC
        self._long_text_side = LONG_TEXT_SIDE
        self._show_browser = False
        self._bubble_autohide_ms = BUBBLE_AUTOHIDE_MS
        self._watch_mode = WATCH_MODE_DEFAULT
        self._watch_interval_min = WATCH_INTERVAL_DEFAULT
        self._notes_ping_min = NOTES_PING_MINUTES

        # Режим общения в Telegram
        self._chat_mode_active = False
        self._chat_mode_target: str | None = None
        self._chat_replies_sent = 0
        self._pending_tg_msgs: list[str] = []

        # Отложенный скриншот («фотоаппарат»)
        self._delayed_left = 0
        self._delayed_prompt = ""
        self._delayed_timer = QTimer(self)
        self._delayed_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._delayed_timer.setInterval(1000)
        self._delayed_timer.timeout.connect(self._on_delayed_screen_tick)

        self._chat_poll_timer = QTimer(self)
        self._chat_poll_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._chat_poll_timer.setInterval(TG_CHAT_POLL_MS)
        self._chat_poll_timer.timeout.connect(self._on_chat_poll_tick)

        self._chat_debounce_timer = QTimer(self)
        self._chat_debounce_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._chat_debounce_timer.setSingleShot(True)
        self._chat_debounce_timer.setInterval(TG_CHAT_DEBOUNCE_MS)
        self._chat_debounce_timer.timeout.connect(self._on_chat_debounce_fire)

        self._chat_end_timer = QTimer(self)
        self._chat_end_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._chat_end_timer.setSingleShot(True)
        self._chat_end_timer.timeout.connect(self._on_chat_mode_expired)

        self._bubble_hide_timer = QTimer(self)
        self._bubble_hide_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._bubble_hide_timer.setSingleShot(True)
        self._bubble_hide_timer.setInterval(BUBBLE_AUTOHIDE_MS)
        self._bubble_hide_timer.timeout.connect(self._fade_out_bubble)

        self._chat_hide_timer = QTimer(self)
        self._chat_hide_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._chat_hide_timer.setSingleShot(True)
        self._chat_hide_timer.setInterval(4000)
        self._chat_hide_timer.timeout.connect(self._maybe_hide_chat_input)

        self._watch_timer = QTimer(self)
        self._watch_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._watch_timer.timeout.connect(self._on_watch_tick)

        self._stream_timer = QTimer(self)
        self._stream_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._stream_timer.setInterval(STREAM_MODE_INTERVAL_MIN * 60 * 1000)
        self._stream_timer.timeout.connect(self._on_stream_tick)

        self._local_timers_poll = QTimer(self)
        self._local_timers_poll.setTimerType(Qt.TimerType.CoarseTimer)
        self._local_timers_poll.setInterval(1500)
        self._local_timers_poll.timeout.connect(self._on_local_timers_tick)

        self._idle_timer = QTimer(self)
        self._idle_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._idle_timer.setInterval(30_000)
        self._idle_timer.timeout.connect(self._on_idle_tick)

        self._notes_ping_timer = QTimer(self)
        self._notes_ping_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._notes_ping_timer.timeout.connect(self._on_notes_ping_tick)

        self._eye_care_timer = QTimer(self)
        self._eye_care_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._eye_care_timer.setInterval(2000)
        self._eye_care_timer.timeout.connect(self._on_eye_care_tick)

        self._tg_watcher_timer = QTimer(self)
        self._tg_watcher_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._tg_watcher_timer.setInterval(9000)
        self._tg_watcher_timer.timeout.connect(self._on_tg_watcher_tick)

        self._clip_sense_timer = QTimer(self)
        self._clip_sense_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._clip_sense_timer.setInterval(2500)
        self._clip_sense_timer.timeout.connect(self._on_clipboard_sense_tick)

        self._jarvis_bg_timer = QTimer(self)
        self._jarvis_bg_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._jarvis_bg_timer.setInterval(20_000)
        self._jarvis_bg_timer.timeout.connect(self._on_jarvis_bg_tick)

        self._timeline_timer = QTimer(self)
        self._timeline_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timeline_timer.setInterval(60_000)
        self._timeline_timer.timeout.connect(self._on_timeline_tick)

        self._stt_result_sig.connect(self._on_stt_result)
        self._stt_status_sig.connect(self._set_bot_text)
        self._stt_error_sig.connect(self._set_bot_text)
        self._stt_state_sig.connect(self._set_mic_active)
        self._wake_only_sig.connect(self._on_wake_only)
        self._barge_in_sig.connect(self._on_barge_in)
        self._hotkey_action_sig.connect(self._on_global_hotkey_action)

        self._load_sprites()
        self._init_ui()
        self._restore_position()
        self._init_worker()

    def _load_sprites(self) -> None:
        for png in SPRITES_DIR.glob("*.png"):
            pix = QPixmap(str(png))
            if png.stem != "heart":
                pix = _trim_bottom_alpha(pix)
            self._sprites[png.stem] = pix
        self._rebuild_scaled_sprites()

    def _rebuild_scaled_sprites(self) -> None:
        scale = max(0.7, min(1.6, float(self._sprite_scale)))
        tw = int(round(285 * scale))
        th = int(round(300 * scale))
        self._scaled_sprites.clear()
        for stem, pix in self._sprites.items():
            if stem == "heart":
                continue
            sc_pix = pix.scaled(
                tw,
                th,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if stem == "sleepy":
                # Опускаем эмоцию sleepy ниже и чуть правее (пропорционально масштабу),
                # чтобы она залезала на окно ответа справа, не закрывая плашку «Аура» слева
                drop = int(round(28 * scale))
                shift_x = int(round(32 * scale))
                canvas = QPixmap(sc_pix.width() + shift_x, sc_pix.height())
                canvas.fill(Qt.GlobalColor.transparent)
                p = QPainter(canvas)
                p.drawPixmap(shift_x, drop, sc_pix)
                p.end()
                sc_pix = canvas
            self._scaled_sprites[stem] = sc_pix
        if hasattr(self, "sprite_label"):
            self.sprite_label.setFixedHeight(th)
            new_w = max(250, int(round(WINDOW_WIDTH * scale)))
            self.setFixedWidth(new_w)
            if hasattr(self, "_vn_box") and self._vn_box is not None:
                self._vn_box.set_ui_scale(scale)
            if hasattr(self, "_name_badge") and self._name_badge is not None:
                self._name_badge.set_ui_scale(scale)
            btn_h = max(26, int(round(36 * scale)))
            btn_w = max(26, int(round(34 * scale)))
            ico_s = max(13, int(round(17 * scale)))
            if hasattr(self, "input_box"):
                self.input_box.setFixedHeight(btn_h)
                for b in (self.mic_btn, self.eye_btn, self.red_eye_btn):
                    b.setFixedSize(btn_w, btn_h)
                    b.setIconSize(QSize(ico_s, ico_s))
                self.queue_badge.setFixedHeight(btn_h)
            if hasattr(self, "_sc_widget") and self._sc_widget is not None:
                self._sc_widget.set_ui_scale(scale)
            if hasattr(self, "_chat_container"):
                self._chat_container.setFixedWidth(new_w - 20)
                self._sync_chat_viewport_height()
            self.set_emotion(self._current_emotion)
            self._apply_input_and_bubble_theme()
            self.adjustSize()
            self._reposition_name_badge()
            if self._sakura_overlay and self._sakura_overlay.isVisible():
                self._sakura_overlay.sync_to_anchor()
            if self._jarvis_hud and self._jarvis_hud.isVisible():
                self._jarvis_hud.set_ui_scale(scale)

    def _init_ui(self) -> None:
        self.setWindowTitle(f"AURA {config.APP_VERSION}")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setFixedWidth(WINDOW_WIDTH)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0)

        # Скрытый буфер текста для совместимости
        self.bot_bubble = QLabel("Загружаюсь...")
        self.bot_bubble.hide()

        # 1 + 2. Простой QVBoxLayout (spacing=0): спрайт намертво приклеен к верхней рамке бабла
        # и НИКОГДА не подпрыгивает при смене текста или выходе!
        self.sprite_label = QLabel(self)
        self.sprite_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        self.sprite_label.setFixedHeight(int(round(300 * max(0.7, min(1.6, self._sprite_scale)))))
        self.sprite_label.setContentsMargins(0, 0, 0, 0)
        self.sprite_label.setStyleSheet("background: transparent; margin: 0px; padding: 0px;")
        self.set_emotion("neutral")

        self._vn_box = PixelDialogueBox(self, theme=self._chat_style)
        self._vn_box.typing_finished.connect(self._on_dialogue_typing_finished)
        self._vn_box.set_text("Загружаюсь...", animate=False)

        layout.addWidget(self.sprite_label)
        layout.addWidget(self._vn_box)
        self.sprite_label.lower()
        self._vn_box.raise_()

        # Отдельный независимый элемент: плашка имени Ауры + лампочка состояния
        self._name_badge = NameBadgeWidget(self, theme=self._chat_style)
        self._name_badge.raise_()

        if not IS_WINDOWS:
            self._bubble_opacity = QGraphicsOpacityEffect(self._vn_box)
            self._bubble_opacity.setOpacity(1.0)
            self._vn_box.setGraphicsEffect(self._bubble_opacity)
            self._bubble_fade = QPropertyAnimation(self._bubble_opacity, b"opacity", self)
        else:
            self._bubble_opacity = None
            self._bubble_fade = None

        # 3. ПЛАВАЮЩАЯ ПАНЕЛЬ ЧАТА (снизу под баблом, а у нижнего края экрана — аккуратно сзади неё наверх!)
        self._chat_slide_offset = 28
        self._chat_panel = _ChatDockPanel(self)
        self._chat_viewport = self._chat_panel
        self._chat_container = _PixelChatShell(self._chat_panel, theme=self._chat_style)
        chat_lay = QVBoxLayout(self._chat_container)
        chat_lay.setContentsMargins(11, 10, 11, 10)
        chat_lay.setSpacing(6)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(5)

        self.queue_badge = ThemedOverlayButton('', self, theme=self._chat_style, icon_kind='timer')
        self.queue_badge.setFixedHeight(36)
        self.queue_badge.setMinimumWidth(34)
        self.queue_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.queue_badge.setToolTip("Запрос в очереди — выполнится сразу после текущего ответа")
        self.queue_badge.hide()
        input_row.addWidget(self.queue_badge)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText(self._get_input_placeholder())
        self.input_box.returnPressed.connect(self._on_send)
        input_row.addWidget(self.input_box, stretch=1)

        self.mic_btn = ThemedOverlayButton('', self, theme=self._chat_style, icon_kind='mic')
        self.mic_btn.setFixedSize(34, 36)
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.setToolTip("Голосовой ввод (нажми и говори)")
        self.mic_btn.clicked.connect(self._on_mic_clicked)
        input_row.addWidget(self.mic_btn)

        self.eye_btn = ThemedOverlayButton('', self, theme=self._chat_style, icon_kind='eye')
        self.eye_btn.setFixedSize(34, 36)
        self.eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_btn.setToolTip("Показать текущий экран сразу")
        self.eye_btn.clicked.connect(self._on_send_screen)
        input_row.addWidget(self.eye_btn)

        self.red_eye_btn = ThemedOverlayButton('', self, theme=self._chat_style, icon_kind='camera')
        self.red_eye_btn.setFixedSize(34, 36)
        self.red_eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.red_eye_btn.setToolTip(f"Скриншот с задержкой ({self._delayed_screen_sec} сек)")
        self.red_eye_btn.clicked.connect(self._on_delayed_screen)
        input_row.addWidget(self.red_eye_btn)

        chat_lay.addLayout(input_row)

        self.user_bubble = QLabel("")
        self.user_bubble.setWordWrap(True)
        self.user_bubble.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.user_bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.user_bubble.setMaximumHeight(64)
        self.user_bubble.hide()
        chat_lay.addWidget(self.user_bubble)

        # Встроенная мини-панель SoundCloud прямо под вводом (появляется и скрывается вместе с чатом!)
        self._sc_widget = SoundCloudWidget(self, parent=self._chat_container)
        self._sc_widget.hide()
        chat_lay.addWidget(self._sc_widget)

        self._chat_container.setFixedSize(WINDOW_WIDTH - 20, 112)
        self._chat_panel.setFixedSize(WINDOW_WIDTH - 20, 112)
        self._chat_container.move(0, 0)

        self._chat_anim_group = QParallelAnimationGroup(self)
        self._chat_pos_anim = QPropertyAnimation(self._chat_panel, b"pos", self)
        self._chat_pos_anim.setDuration(260)
        self._chat_pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._chat_anim_group.addAnimation(self._chat_pos_anim)

        self._chat_op_anim = QPropertyAnimation(self._chat_panel, b"windowOpacity", self)
        self._chat_op_anim.setDuration(220)
        self._chat_op_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._chat_anim_group.addAnimation(self._chat_op_anim)

        self._chat_dock_anim = QPropertyAnimation(self._chat_panel, b"pos", self)
        self._chat_dock_anim.setDuration(290)
        self._chat_dock_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._chat_opacity = None

        if self._autohide_chat_input:
            self._chat_panel.setWindowOpacity(0.0)
            self._chat_panel.hide()
        else:
            self._chat_panel.setWindowOpacity(1.0)
            self._chat_panel.show()

        # 5. ПЛАВАЮЩАЯ КНОПКА ПРОДЛЕНИЯ РЕЖИМА ОБЩЕНИЯ — СЛЕВА от окна ответа Ауры (стилизуется под все скины!)
        self.continue_bar = QWidget(None)
        self.continue_bar.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.continue_bar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        cbar_layout = QHBoxLayout(self.continue_bar)
        cbar_layout.setContentsMargins(0, 0, 0, 0)
        cbar_layout.setSpacing(4)

        self.continue_btn = QPushButton("Продолжить?")
        self.continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.continue_btn.clicked.connect(self._on_continue_chat)
        cbar_layout.addWidget(self.continue_btn)

        self.dismiss_continue_btn = QPushButton("✕")
        self.dismiss_continue_btn.setFixedSize(30, 30)
        self.dismiss_continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_continue_btn.clicked.connect(self._hide_continue_bar)
        cbar_layout.addWidget(self.dismiss_continue_btn)

        self.continue_bar.hide()
        if hasattr(self, '_attach_badge') and self._attach_badge:
            self._attach_badge.hide()

        self._attach_badge = _AttachmentBadge(theme=self._chat_style)
        self._attach_badge.removed.connect(self._clear_attached_file)
        self._attach_badge.hide()

        # 6. ПАНЕЛЬ БЫСТРЫХ ДЕЙСТВИЙ ПРИ ОШИБКАХ (Открыть Chromium / Перезапустить)
        self.error_bar = QWidget()
        ebar_layout = QHBoxLayout(self.error_bar)
        ebar_layout.setContentsMargins(0, 4, 0, 0)
        ebar_layout.setSpacing(6)

        err_btn_primary = f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5498, stop:1 #FF85B8);
                color: #FFFFFF;
                border: 1.5px solid rgba(255, 224, 240, 190);
                border-radius: 12px;
                padding: 6px 10px;
                font-size: 11.5px;
                font-weight: 700;
                font-family: {_FONT_STACK};
            }}
            QPushButton:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF69A6, stop:1 #FFA0C8);
            }}
        """
        err_btn_secondary = f"""
            QPushButton {{
                background-color: rgba(46, 28, 42, 232);
                color: #FFD6EA;
                border: 1px solid rgba(255, 142, 192, 130);
                border-radius: 12px;
                padding: 6px 10px;
                font-size: 11.5px;
                font-family: {_FONT_STACK};
            }}
            QPushButton:hover {{
                background-color: rgba(68, 36, 58, 245);
                color: #FFFFFF;
            }}
        """

        self.err_browser_btn = QPushButton("Открыть Chromium")
        self.err_browser_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.err_browser_btn.setStyleSheet(err_btn_primary)
        self.err_browser_btn.clicked.connect(self._on_err_open_chromium)
        ebar_layout.addWidget(self.err_browser_btn, stretch=1)

        self.err_restart_btn = QPushButton("Перезапустить")
        self.err_restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.err_restart_btn.setStyleSheet(err_btn_secondary)
        self.err_restart_btn.clicked.connect(self._restart_app)
        ebar_layout.addWidget(self.err_restart_btn, stretch=1)

        self.err_dismiss_btn = QPushButton("✕")
        self.err_dismiss_btn.setFixedSize(28, 28)
        self.err_dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.err_dismiss_btn.setStyleSheet(err_btn_secondary)
        self.err_dismiss_btn.clicked.connect(self._hide_error_bar)
        ebar_layout.addWidget(self.err_dismiss_btn)

        self.error_bar.hide()
        layout.addWidget(self.error_bar)

        # Сердечко поверх спрайта
        self.heart_label = QLabel(self)
        if "heart" in self._sprites:
            self.heart_label.setPixmap(
                self._sprites["heart"].scaled(
                    60, 60, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        else:
            self.heart_label.setText("❤️")
            self.heart_label.setStyleSheet("font-size: 38px; background: transparent;")
        self.heart_label.resize(60, 60)
        self.heart_label.raise_()
        self.heart_label.hide()

        self._heart_opacity = QGraphicsOpacityEffect(self.heart_label)
        self.heart_label.setGraphicsEffect(self._heart_opacity)

        self._refresh_module_ui()
        self._apply_input_and_bubble_theme()
        self.adjustSize()

    # --- Очередь запросов (индикатор таймера слева от поля ввода) ---

    def _on_queue_size_changed(self, count: int) -> None:
        self._queued_count = max(0, int(count))
        if self._queued_count > 0:
            self.queue_badge.setText(f"{self._queued_count}" if self._queued_count > 1 else "")
            self.queue_badge.setFixedWidth(44 if self._queued_count > 1 else 34)
            self.queue_badge.setToolTip(f"В очереди сообщений: {self._queued_count}")
            self.queue_badge.show()
        else:
            self.queue_badge.hide()

    # --- Позиция окна и загрузка настроек ---

    def _center_on_primary_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            w = max(self.width(), self.sizeHint().width(), WINDOW_WIDTH)
            h = max(self.height(), self.sizeHint().height(), 420)
            cx = geo.x() + (geo.width() - w) // 2
            cy = geo.y() + (geo.height() - h) // 2
            self.move(cx, cy)

    def _restore_position(self) -> None:
        self._needs_first_center = False
        settings = load_settings()
        x = settings.get("window_x")
        y = settings.get("window_y")
        if isinstance(x, int) and isinstance(y, int):
            pt = QPoint(x, y)
            if any(s.availableGeometry().contains(pt) for s in QApplication.screens()):
                self.move(pt)
                return
        # Первый запуск: открываем строго по центру экрана (повторно уточним после adjustSize в showEvent)
        self._needs_first_center = True
        self._center_on_primary_screen()

    def _save_position(self) -> None:
        update_settings(window_x=int(self.x()), window_y=int(self.y()))

    def _refresh_module_ui(self) -> None:
        self.mic_btn.setVisible(is_module_enabled("voice_input") or is_module_enabled("wake_word"))
        show_scr_btns = bool(load_settings().get("show_screen_buttons", True))
        self.eye_btn.setVisible(show_scr_btns)
        self.red_eye_btn.setVisible(show_scr_btns)
        self.input_box.setPlaceholderText(self._get_input_placeholder())
        self.red_eye_btn.setToolTip(f"Скриншот с задержкой ({self._delayed_screen_sec} сек)")

        if is_module_enabled("stream_mode"):
            if not self._stream_timer.isActive():
                self._stream_timer.start()
        else:
            self._stream_timer.stop()

        if is_module_enabled("timers_notes"):
            if not self._local_timers_poll.isActive():
                self._local_timers_poll.start()
            if not self._notes_ping_timer.isActive():
                self._notes_ping_timer.start(max(5, self._notes_ping_min) * 60 * 1000)
        else:
            self._local_timers_poll.stop()
            self._notes_ping_timer.stop()

        if is_module_enabled("idle_chat"):
            if not self._idle_timer.isActive():
                self._idle_timer.start()
        else:
            self._idle_timer.stop()

        if is_module_enabled("eye_care"):
            if not self._eye_care_timer.isActive():
                self._eye_care_timer.start()
        else:
            self._eye_care_timer.stop()

        if is_module_enabled('telegram') and is_module_enabled('tg_watcher'):
            if not self._tg_watcher_timer.isActive():
                self._tg_watcher_timer.start()
        else:
            self._tg_watcher_timer.stop()

        if is_module_enabled('soundcloud') and bool(load_settings().get('sc_show_gui', True)):
            self._show_sc_gui()
        elif self._sc_widget and self._sc_widget.isVisible():
            self._sc_widget.hide()

        if is_module_enabled("clipboard_sense"):
            if not self._clip_sense_timer.isActive():
                try:
                    from modules.clipboard_sense import clipboard_sense
                    cb = QApplication.clipboard()
                    if cb:
                        clipboard_sense.seed_initial(cb.text() or "")
                except Exception:
                    pass
                self._clip_sense_timer.start()
        else:
            self._clip_sense_timer.stop()

        if any(is_module_enabled(m) for m in ("anomaly_monitor", "dev_copilot", "proactive_brain", "comm_hub")):
            if not self._jarvis_bg_timer.isActive():
                self._jarvis_bg_timer.start()
        else:
            self._jarvis_bg_timer.stop()

        if is_module_enabled("proactive_brain"):
            if not self._timeline_timer.isActive():
                self._timeline_timer.start()
        else:
            self._timeline_timer.stop()

        self._sync_jarvis_hud()
        self._sync_tg_remote_bot()

        self._reload_global_hotkey()
        self._sync_wake_word()

        if self._guide_window is not None:
            self._guide_window.refresh_modules(animated=True)

    def _reload_global_hotkey(self) -> None:
        if is_module_enabled("global_hotkey"):
            self._hotkey.start()
        else:
            self._hotkey.stop()

    def _on_global_hotkey_action(self, action: str) -> None:
        if self._exiting:
            return
        if action == "toggle_overlay":
            if not self._hidden_by_hotkey and self.isVisible():
                self._hidden_by_hotkey = True
                self._was_long_panel_open = self._long_panel.isVisible()
                self._long_panel.hide()
                self._chat_panel.hide()
                if self._sakura_overlay:
                    self._sakura_overlay.hide()
                self.hide()
                print("[Hotkey] Оверлей скрыт.")
            else:
                self._hidden_by_hotkey = False
                self.show()
                self.raise_()
                if self._was_long_panel_open:
                    self._long_panel.show()
                if not self._autohide_chat_input:
                    self._show_chat_input()
                if self._sakura_enabled and self._sakura_overlay:
                    self._sakura_overlay.start()
                print("[Hotkey] Оверлей показан.")
        elif action == "focus_chat":
            if self._hidden_by_hotkey or not self.isVisible():
                self._hidden_by_hotkey = False
                self.show()
            self.raise_()
            self.activateWindow()
            self._show_chat_input()
            QTimer.singleShot(60, self.input_box.setFocus)
        elif action == "mic":
            if self._hidden_by_hotkey or not self.isVisible():
                self._hidden_by_hotkey = False
                self.show()
            self._show_chat_input()
            self._on_mic_clicked()
        elif action == "screen":
            self._on_send_screen()
        elif action == "delayed_screen":
            self._on_delayed_screen()

    def _on_eye_care_tick(self) -> None:
        if self._exiting or self._is_speaking or self._chat_mode_active or self._hidden_by_hotkey:
            return
        event = self._eye_care.poll(is_busy=self.worker.is_busy())
        if event:
            emo, phrase = event
            self.set_emotion(emo)
            self._set_bot_text(phrase)
            self.worker.speak_local(phrase, emo)

    def _reset_eye_care_timer(self) -> None:
        self._eye_care.reset()
        self._set_bot_text("Таймер 20-20-20 сброшен — отсчитываю заново!")

    def _sync_wake_word(self) -> None:
        if is_module_enabled("wake_word"):
            self._voice_input.start_wake_word(
                on_command=self._stt_result_sig.emit,
                on_wake_only=self._wake_only_sig.emit,
                on_error=self._stt_error_sig.emit,
                on_barge_in=self._barge_in_sig.emit,
            )
        else:
            self._voice_input.stop_wake_word()

    def _init_worker(self) -> None:
        self.worker = BrainWorker()
        self._current_preset = self.worker._tts.preset
        self._voice_muted = self.worker._tts.muted
        self._voice_volume = self.worker._tts.volume
        self._rvc_pitch = self.worker._tts.rvc_pitch
        self._emotion_fx = self.worker._tts.emotion_fx_enabled

        settings = load_settings()
        is_first_run = (not CHAT_URL_FILE.exists() and "show_browser" not in settings) or (not bool(settings.get("browser_first_login_done", False)))

        self._wake_word_enabled = bool(settings.get("wake_word_enabled", WAKE_WORD_ENABLED))
        saved_yt = str(settings.get("yt_player", YT_PLAYER)).strip().lower()
        self._yt_player = saved_yt if saved_yt in ("browser", "ffplay", "mpv") else YT_PLAYER
        saved_sc = str(settings.get("sc_player", SC_PLAYER)).strip().lower()
        self._sc_player = saved_sc if saved_sc in ("auto", "mpv", "ffplay", "chromium", "browser") else SC_PLAYER
        self._music_volume = int(settings.get("music_volume", MUSIC_VOLUME))
        self._yt_audio_only = bool(settings.get("yt_audio_only", YT_AUDIO_ONLY))
        self._yt_window_size = str(settings.get("yt_window_size", YT_WINDOW_SIZE))
        default_cookies = "" if IS_WINDOWS else YT_COOKIES_BROWSER
        self._yt_cookies_browser = str(settings.get("yt_cookies_browser", default_cookies) or "")

        self._tg_enabled = bool(settings.get("tg_enabled", True))
        self._tg_auto = bool(settings.get("tg_auto", False))
        self._tg_prefix = bool(settings.get("tg_prefix", False))
        self._tg_prefix_text = get_aura_tag()
        self._tg_history_limit = int(settings.get("tg_history_limit", TG_CHAT_HISTORY_LIMIT))
        self._chat_duration_min = int(settings.get("chat_duration_min", TG_CHAT_DEFAULT_MINUTES))
        self._chat_session_min = self._chat_duration_min

        self._memory_enabled = bool(settings.get("memory_enabled", True))
        self._remind_every = max(2, min(10, int(settings.get("remind_every", MEMORY_REMIND_EVERY))))
        self._second_brain_every = int(settings.get("second_brain_every", SECOND_BRAIN_EVERY))
        self._delayed_screen_sec = max(1, min(10, int(settings.get("delayed_screen_sec", DELAYED_SCREEN_SEC))))
        self._long_text_side = str(settings.get("long_text_side", LONG_TEXT_SIDE) or LONG_TEXT_SIDE)
        self._notes_ping_min = max(5, int(settings.get("notes_ping_minutes", NOTES_PING_MINUTES)))
        self._show_browser = True if is_first_run else bool(settings.get("show_browser", not HEADLESS))
        self._bubble_autohide_ms = int(settings.get("bubble_autohide_ms", BUBBLE_AUTOHIDE_MS))
        if self._bubble_autohide_ms > 0:
            self._bubble_hide_timer.setInterval(self._bubble_autohide_ms)

        self._watch_mode = bool(settings.get("watch_mode", WATCH_MODE_DEFAULT))
        self._watch_interval_min = int(settings.get("watch_interval_min", WATCH_INTERVAL_DEFAULT))
        if self._watch_mode:
            self._watch_timer.start(max(1, self._watch_interval_min) * 60 * 1000)

        self.worker.screen_capture_requested.connect(self._on_auto_screen_capture)
        self.worker.status_changed.connect(self._set_bot_text)
        self.worker.reply_ready.connect(self._on_reply)
        self.worker.tg_chat_requested.connect(self._start_tg_chat_mode)
        self.worker.tg_chat_stop_requested.connect(lambda: self._stop_tg_chat_mode(show_prompt=False))
        self.worker.shutdown_requested.connect(self._on_delayed_quit)
        self.worker.restart_requested.connect(lambda _note: QTimer.singleShot(900, self._restart_app))
        self.worker.tg_messages_polled.connect(self._on_tg_messages_received)
        self.worker.speaking_changed.connect(self._on_speaking_changed)
        self.worker.setting_changed.connect(self._on_agent_setting_changed)
        self.worker.error_action_requested.connect(self._show_error_bar)
        self.worker.queue_size_changed.connect(self._on_queue_size_changed)
        self.worker.status_lamp_changed.connect(self._on_worker_lamp_changed)
        self.worker.tg_unread_polled.connect(self._on_tg_unread_polled)
        self.worker.ui_action_requested.connect(self._on_ui_action_requested)

        self._refresh_module_ui()
        self.worker.start()

    # --- Синхронизация настроек, изменённых моделью через [SET_OPT] ---

    def _on_agent_setting_changed(self, key: str, value: object) -> None:
        event_bus.on_setting_changed.emit(key, value)
        if key == "assistant_name":
            self.input_box.setPlaceholderText(self._get_input_placeholder())
            self._vn_box.refresh_name()
            if hasattr(self, '_name_badge') and self._name_badge:
                self._name_badge.refresh_name()
            self._sync_wake_word()
        elif key in ("aura_tag", "tg_prefix_text"):
            self._tg_prefix_text = str(value)
            if hasattr(self, '_name_badge') and self._name_badge:
                self._name_badge.refresh_name()
            self._reposition_name_badge()
        elif key == "sc_player":
            self._sc_player = str(value)
        elif key == "voice_volume":
            self._voice_volume = int(value)
            self.worker.set_voice_volume(self._voice_volume)
        elif key == "muted":
            self._voice_muted = bool(value)
            self.worker.set_muted(self._voice_muted)
        elif key == "rvc_pitch":
            self._rvc_pitch = int(value)
            self.worker.set_rvc_pitch(self._rvc_pitch)
        elif key == "emotion_fx":
            self._emotion_fx = bool(value)
            self.worker.set_emotion_fx(self._emotion_fx)
        elif key == "wake_word_enabled":
            self._wake_word_enabled = bool(value)
            set_module_enabled("wake_word", self._wake_word_enabled)
            self._sync_wake_word()
        elif key == "music_volume":
            self._music_volume = int(value)
            event_bus.on_music_volume_changed.emit(self._music_volume)
        elif key == "yt_player":
            self._yt_player = str(value)
        elif key == "yt_audio_only":
            self._yt_audio_only = bool(value)
        elif key == "yt_window_size":
            self._yt_window_size = str(value)
        elif key == "yt_cookies_browser":
            self._yt_cookies_browser = str(value)
        elif key == "tg_enabled":
            self._tg_enabled = bool(value)
        elif key == "tg_auto":
            self._tg_auto = bool(value)
        elif key == "tg_prefix":
            self._tg_prefix = bool(value)
        elif key == "tg_prefix_text":
            self._tg_prefix_text = str(value)
        elif key == "tg_history_limit":
            self._tg_history_limit = int(value)
        elif key == "chat_duration_min":
            self._chat_duration_min = int(value)
        elif key == "memory_enabled":
            self._memory_enabled = bool(value)
        elif key == "remind_every":
            self._remind_every = int(value)
        elif key == "second_brain_every":
            self._second_brain_every = int(value)
        elif key == "delayed_screen_sec":
            self._delayed_screen_sec = int(value)
            self.red_eye_btn.setToolTip(f"Скриншот с задержкой ({self._delayed_screen_sec} сек)")
        elif key == "watch_mode":
            self._watch_mode = bool(value)
            if self._watch_mode:
                self._watch_timer.start(max(1, self._watch_interval_min) * 60 * 1000)
            else:
                self._watch_timer.stop()
        elif key == "watch_interval_min":
            self._watch_interval_min = max(1, int(value))
            if self._watch_mode:
                self._watch_timer.start(self._watch_interval_min * 60 * 1000)
        elif key == "notes_ping_minutes":
            self._notes_ping_min = max(5, int(value))
            if is_module_enabled("timers_notes"):
                self._notes_ping_timer.start(self._notes_ping_min * 60 * 1000)
        elif key == "long_text_side":
            self._long_text_side = str(value)
            self._long_panel.set_side(self._long_text_side)
        elif key == "bubble_autohide_ms":
            self._select_bubble_autohide(int(value))
        elif key == "show_browser":
            self._toggle_show_browser(bool(value))
        elif key.startswith("module_"):
            self._refresh_module_ui()

    # --- Окно ответа под спрайтом, плавное появление букв и автоскрытие ---

    def _schedule_bubble_hide(self) -> None:
        # Окно ответа персонажа больше не скрывается автоматически
        self._bubble_hide_timer.stop()

    def _on_dialogue_typing_finished(self) -> None:
        if self._waiting_farewell_finish and not self._farewell_slide_started:
            self._farewell_slide_started = True
            QTimer.singleShot(350, self._start_exit_slide)
            QTimer.singleShot(1100, self._finalize_quit)

    def _on_worker_lamp_changed(self, state: str) -> None:
        self._lamp_override = state
        self._update_status_lamp()

    def _reposition_name_badge(self) -> None:
        if not hasattr(self, "_name_badge") or not self._name_badge or not self._vn_box:
            return
        bx = self._vn_box.x() + 14
        by = max(2, self._vn_box.y() - int(round(self._name_badge.height() * 0.56)))
        self._name_badge.move(bx, by)
        self._name_badge.raise_()
        if hasattr(self, "heart_label"):
            self.heart_label.raise_()

    def _update_status_lamp(self) -> None:
        """Приоритет лампочки: красный (занята) > жёлтый (next) > розовый (режим общения) > зелёный (ждёт)."""
        state = (
            "red" if self._lamp_override == "red"
            else "yellow" if self._lamp_override == "yellow"
            else "tg_chat" if self._chat_mode_active
            else "idle"
        )
        if self._vn_box:
            self._vn_box.set_lamp_state(state)
        if hasattr(self, "_name_badge") and self._name_badge:
            self._name_badge.set_lamp_state(state)

    def _style_continue_bar(self) -> None:
        st = self._chat_style
        styles = {
            "vn_pixel": (
                "QPushButton { background-color: rgba(34,24,38,242); color: #FFF5FA; border: 2px solid #F9B5D0; border-radius: 0px; padding: 6px 10px; font-size: 11.5px; font-weight: 700; font-family: 'JetBrains Mono', monospace; } QPushButton:hover { background-color: rgba(62,36,70,248); }",
                "QPushButton { background-color: rgba(34,24,38,242); color: #F9B5D0; border: 2px solid #F9B5D0; border-radius: 0px; font-size: 12px; font-weight: 700; } QPushButton:hover { background-color: #FF6FA8; color: #FFFFFF; }",
            ),
            "neko_pixel": (
                "QPushButton { background-color: rgba(40,28,34,244); color: #FFF6EE; border: 2px solid #FFB7C5; border-radius: 0px; padding: 6px 10px; font-size: 11.5px; font-weight: 700; font-family: 'JetBrains Mono', monospace; } QPushButton:hover { background-color: rgba(64,40,50,248); }",
                "QPushButton { background-color: rgba(40,28,34,244); color: #FFD8A8; border: 2px solid #FFB7C5; border-radius: 0px; font-size: 12px; font-weight: 700; } QPushButton:hover { background-color: #FF85A1; color: #FFFFFF; }",
            ),
            "cyber_mono": (
                "QPushButton { background-color: rgba(13,13,15,248); color: #FFFFFF; border: 2px solid #F5F5F7; border-radius: 0px; padding: 6px 10px; font-size: 11.5px; font-weight: 700; font-family: 'JetBrains Mono', monospace; } QPushButton:hover { background-color: rgba(42,42,48,250); }",
                "QPushButton { background-color: rgba(13,13,15,248); color: #FFFFFF; border: 2px solid #F5F5F7; border-radius: 0px; font-size: 12px; font-weight: 700; } QPushButton:hover { background-color: #FFFFFF; color: #0D0D0F; }",
            ),
            "sakura_glass": (
                f"QPushButton {{ background-color: rgba(48,24,40,228); color: #FFF0F7; border: 1.5px solid rgba(255,174,212,150); border-radius: 13px; padding: 6px 11px; font-size: 11.5px; font-weight: 600; font-family: {_FONT_STACK}; }} QPushButton:hover {{ background-color: #FF6FA8; color: #FFFFFF; }}",
                "QPushButton { background-color: rgba(48,24,40,228); color: #FFD1E6; border: 1.5px solid rgba(255,174,212,140); border-radius: 13px; font-size: 12px; } QPushButton:hover { background-color: #FF6FA8; color: #FFFFFF; }",
            ),
            "classic": (
                f"QPushButton {{ background-color: rgba(36,36,40,238); color: #FFFFFF; border: 1px solid rgba(255,255,255,55); border-radius: 12px; padding: 6px 11px; font-size: 11.5px; font-family: {_FONT_STACK}; }} QPushButton:hover {{ background-color: rgba(58,58,64,245); }}",
                "QPushButton { background-color: rgba(36,36,40,238); color: #AEAEB2; border: 1px solid rgba(255,255,255,45); border-radius: 12px; font-size: 12px; } QPushButton:hover { color: #FFFFFF; }",
            ),
        }
        b_css, x_css = styles.get(st, styles["vn_pixel"])
        self.continue_btn.setStyleSheet(b_css)
        self.dismiss_continue_btn.setStyleSheet(x_css)

    def _reposition_continue_bar(self) -> None:
        if not self._vn_box or not self.continue_bar.isVisible():
            return
        self.continue_bar.adjustSize()
        vn_top_left = self._vn_box.mapToGlobal(QPoint(0, 0))
        bx = max(8, vn_top_left.x() - self.continue_bar.width() - 8)
        by = vn_top_left.y() + max(0, (self._vn_box.height() - self.continue_bar.height()) // 2)
        self.continue_bar.move(bx, by)

    def _on_tg_watcher_tick(self) -> None:
        if (
            self._exiting
            or self._chat_mode_active
            or self.worker.is_busy()
            or not (is_module_enabled("telegram") and is_module_enabled("tg_watcher"))
        ):
            return
        self.worker.poll_tg_unread()

    def _on_tg_unread_polled(self, unread_list: list) -> None:
        if self._exiting or self._chat_mode_active:
            return
        event = tg_watcher.process_unread_snapshot(unread_list)
        if event:
            chat_title, cnt = event
            self._idle_tracker.touch()
            if bool(load_settings().get("tg_watcher_auto_reply", False)):
                self.set_emotion("wink")
                self._set_bot_text(f"Пришло сообщение от «{chat_title}» — сразу читаю и отвечаю!")
                self.worker.ask(
                    f"[СИСТЕМА: Включён автоответ в Telegram без спроса! Прочитай чат «{chat_title}» через "
                    f"[TG_READ: {chat_title} | 8], коротко и естественно ответь собеседнику через "
                    f"[TG_SEND: {chat_title} | ответ] и коротко отчитайся хозяину.]"
                )
                return
            phrase = format_watcher_greeting(chat_title, cnt)
            self.set_emotion("surprised")
            self._set_bot_text(phrase)
            self.worker.speak_local(phrase, "surprised", cached=False)

    def _compute_chat_panel_target(self) -> tuple[QPoint, str]:
        """Возвращает (целевая_позиция_панели, 'bottom'|'top'). Если Аура у нижнего края — панель едет наверх!"""
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1920, 1080).toRect()
        pw = self._chat_panel.width()
        ph = self._chat_panel.height()
        px = self.x() + max(0, (self.width() - pw) // 2)
        px = max(geo.left() + 4, min(geo.right() - pw - 4, px))

        space_below = geo.bottom() - self.frameGeometry().bottom()
        if space_below >= ph + 6:
            return QPoint(px, self.frameGeometry().bottom() + 2), "bottom"
        hud_offset = (self._jarvis_hud.height() + 4) if (self._jarvis_hud and self._jarvis_hud.isVisible()) else 0
        py_top = max(geo.top() + 4, self.frameGeometry().top() - hud_offset - ph - 4)
        return QPoint(px, py_top), "top"

    def _reposition_chat_panel(self) -> None:
        if not hasattr(self, "_chat_panel") or not self._chat_panel.isVisible():
            return
        if self._chat_anim_group.state() == QParallelAnimationGroup.State.Running:
            return
        target_pos, side = self._compute_chat_panel_target()
        if side != self._chat_dock_side:
            # Плавный переезд панели ввода сзади Ауры (снизу вверх или сверху вниз) без телепортации!
            self._chat_dock_side = side
            self.raise_()
            self._chat_dock_anim.stop()
            self._chat_dock_anim.setStartValue(self._chat_panel.pos())
            self._chat_dock_anim.setEndValue(target_pos)
            self._chat_dock_anim.start()
        elif self._chat_dock_anim.state() == QPropertyAnimation.State.Running:
            self._chat_dock_anim.setEndValue(target_pos)
        else:
            self._chat_panel.move(target_pos)

    def _sync_chat_viewport_height(self) -> None:
        if not hasattr(self, "_chat_panel") or not hasattr(self, "_chat_container"):
            return
        scale = max(0.75, min(1.5, float(self._sprite_scale)))
        w = max(220, self.width() - 20)
        btn_h = max(26, int(round(36 * scale)))
        h = btn_h + 20  # верхний + нижний отступ _PixelChatShell (10+10)
        if hasattr(self, "user_bubble") and not self.user_bubble.isHidden():
            ub_h = max(int(round(26 * scale)), min(int(round(64 * scale)), self.user_bubble.sizeHint().height()))
            h += ub_h + 6
        if self._sc_widget and not self._sc_widget.isHidden():
            h += self._sc_widget.height() + 6
        if self._last_chat_panel_size != (w, h):
            self._last_chat_panel_size = (w, h)
            self._chat_panel.setFixedSize(w, h)
            self._chat_container.setFixedSize(w, h)
            if self._chat_container.layout():
                self._chat_container.layout().activate()
        self._reposition_chat_panel()

    def _select_sakura_count(self, count: int) -> None:
        self._sakura_count = max(10, min(150, int(count)))
        update_settings(sakura_petals_count=self._sakura_count)
        if self._sakura_overlay is not None:
            self._sakura_overlay.set_max_petals(self._sakura_count)

    def _select_sakura_spread(self, spread: int) -> None:
        self._sakura_spread = max(10, min(100, int(spread)))
        update_settings(sakura_spread=self._sakura_spread)
        if self._sakura_overlay is not None:
            self._sakura_overlay.set_spread(self._sakura_spread)

    def _select_sakura_wind_speed(self, wind_speed: int) -> None:
        self._sakura_wind_speed = max(0, min(100, int(wind_speed)))
        update_settings(sakura_wind_speed=self._sakura_wind_speed)
        if self._sakura_overlay is not None:
            self._sakura_overlay.set_wind_speed(self._sakura_wind_speed)

    def _toggle_sakura_petals(self, checked: bool) -> None:
        self._sakura_enabled = bool(checked)
        update_settings(sakura_petals_enabled=self._sakura_enabled)
        if self._sakura_enabled:
            if self._sakura_overlay is None:
                self._sakura_overlay = SakuraPetalsOverlay(self)
            self._sakura_overlay.start()
        elif self._sakura_overlay is not None:
            self._sakura_overlay.stop()

    def _open_global_memory_file(self) -> None:
        ensure_global_memory_file()
        _open_file_native(GLOBAL_MEMORY_FILE)

    def _toggle_sc_gui(self, checked: bool) -> None:
        update_settings(sc_show_gui=bool(checked))
        if checked:
            self._show_sc_gui()
        elif self._sc_widget:
            self._sc_widget.hide()
            self._sync_chat_viewport_height()

    def _show_sc_gui(self) -> None:
        if self._sc_widget is None:
            return
        self._sc_widget.apply_theme(self._chat_style)
        self._sc_widget.show()
        self._sync_chat_viewport_height()
        self._show_chat_input()

    def _open_file_paths_json(self) -> None:
        fp = get_slot_file("file_paths.json")
        if not fp.exists():
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text("[]", encoding="utf-8")
        _open_file_native(fp)

    def _launch_game_module(self, mod_id: str) -> None:
        if mod_id == "game_pingpong":
            from modules.game_pingpong import PingPongOverlayWindow
            win = self._game_windows.get(mod_id)
            if win is None:
                win = PingPongOverlayWindow(None, on_finish=lambda w_msg: self._set_bot_text(w_msg))
                self._game_windows[mod_id] = win
            win.show()
            win.raise_()
            win.activateWindow()
        elif mod_id == "game_blackjack":
            from modules.game_blackjack import BlackjackWindow
            win = self._game_windows.get(mod_id)
            if win is None:
                win = BlackjackWindow(None, on_reaction=lambda emo, msg: (self.set_emotion(emo), self._set_bot_text(msg)))
                self._game_windows[mod_id] = win
            win.show()
            win.raise_()
            win.activateWindow()

    def _on_auto_screen_capture(self) -> None:
        img_path, geo = self._capture_current_screen(hide_self=True)
        self.worker.provide_screen_capture(img_path, geo=geo)

    def _on_speaking_changed(self, speaking: bool) -> None:
        self._is_speaking = speaking
        if self._vn_box:
            self._vn_box.set_audio_activity("voice" if speaking else "")
        if speaking:
            self._fade_in_bubble()

    def _fade_in_bubble(self) -> None:
        if not self._vn_box:
            return
        if not self._vn_box.isVisible():
            self._vn_box.show()
        if self._bubble_opacity:
            self._bubble_opacity.setOpacity(1.0)
        self.adjustSize()

    def _fade_out_bubble(self) -> None:
        # Отключено: окно ответа всегда остаётся видимым под персонажем
        pass

    # --- Плавное автоскрытие поля ввода чата (под окном ответа) ---

    def _sync_chat_slider_width(self) -> None:
        self._sync_chat_viewport_height()

    def _show_chat_input(self) -> None:
        self._chat_hide_timer.stop()
        self._sync_chat_viewport_height()
        target_pos, side = self._compute_chat_panel_target()
        self._chat_dock_side = side

        if (
            self._chat_panel.isVisible()
            and self._chat_anim_group.state() == QParallelAnimationGroup.State.Stopped
            and self._chat_panel.windowOpacity() >= 0.98
        ):
            self._chat_panel.move(target_pos)
            return

        self._chat_anim_group.stop()
        try:
            self._chat_anim_group.finished.disconnect()
        except Exception:
            pass

        dy = -self._chat_slide_offset if side == "bottom" else self._chat_slide_offset
        if not self._chat_panel.isVisible():
            start_pos = QPoint(target_pos.x(), target_pos.y() + dy)
            self._chat_panel.move(start_pos)
            self._chat_panel.setWindowOpacity(0.0)
            self._chat_panel.show()
            # Держим Ауру поверх панели во время выезда, чтобы панель аккуратно выезжала из-за неё!
            self.raise_()
            start_op = 0.0
        else:
            start_pos = self._chat_panel.pos()
            start_op = self._chat_panel.windowOpacity()

        self._chat_pos_anim.setDuration(260)
        self._chat_pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._chat_pos_anim.setStartValue(start_pos)
        self._chat_pos_anim.setEndValue(target_pos)

        self._chat_op_anim.setDuration(220)
        self._chat_op_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._chat_op_anim.setStartValue(start_op)
        self._chat_op_anim.setEndValue(1.0)

        self._chat_anim_group.finished.connect(self._finish_show_chat_input)
        self._chat_anim_group.start()

    def _finish_show_chat_input(self) -> None:
        target_pos, side = self._compute_chat_panel_target()
        self._chat_dock_side = side
        self._chat_panel.move(target_pos)
        self._chat_panel.setWindowOpacity(1.0)

    def _maybe_hide_chat_input(self) -> None:
        if not self._autohide_chat_input:
            return
        # Если открыт выпадающий список (например, выбор плейлиста в SoundCloud) или меню — НЕ прячем!
        if QApplication.activePopupWidget() is not None:
            self._chat_hide_timer.start(1500)
            return
        cur_pos = QCursor.pos()
        cursor_inside = self.frameGeometry().contains(cur_pos) or (
            self._chat_panel.isVisible() and self._chat_panel.frameGeometry().contains(cur_pos)
        )
        if (
            self._hovered
            or self._panel_hovered
            or cursor_inside
            or self.input_box.hasFocus()
            or bool(self.input_box.text().strip())
            or self._queued_count > 0
            or self._voice_input.is_listening()
        ):
            return
        if not self._chat_panel.isVisible():
            return

        self._chat_anim_group.stop()
        try:
            self._chat_anim_group.finished.disconnect()
        except Exception:
            pass

        cur_p = self._chat_panel.pos()
        dy = -self._chat_slide_offset if self._chat_dock_side == "bottom" else self._chat_slide_offset
        end_pos = QPoint(cur_p.x(), cur_p.y() + dy)
        self.raise_()

        self._chat_pos_anim.setDuration(240)
        self._chat_pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._chat_pos_anim.setStartValue(cur_p)
        self._chat_pos_anim.setEndValue(end_pos)

        self._chat_op_anim.setDuration(200)
        self._chat_op_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._chat_op_anim.setStartValue(self._chat_panel.windowOpacity())
        self._chat_op_anim.setEndValue(0.0)

        self._chat_anim_group.finished.connect(self._finish_hide_chat_input)
        self._chat_anim_group.start()

    def _finish_hide_chat_input(self) -> None:
        if self._chat_panel.windowOpacity() <= 0.05:
            self._chat_panel.hide()

    def _toggle_screen_buttons(self, checked: bool) -> None:
        show = bool(checked)
        update_settings(show_screen_buttons=show)
        self.eye_btn.setVisible(show)
        self.red_eye_btn.setVisible(show)

    def _toggle_autohide_chat_input(self, checked: bool) -> None:
        self._autohide_chat_input = bool(checked)
        update_settings(autohide_chat_input=self._autohide_chat_input)
        if not self._autohide_chat_input:
            self._show_chat_input()
        else:
            self._chat_hide_timer.start(1500)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._show_chat_input()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if self._autohide_chat_input:
            self._chat_hide_timer.start(3500)
        super().leaveEvent(event)

    def _get_input_placeholder(self) -> str:
        custom = self._input_placeholder.strip()
        return custom if custom else f"Написать {get_assistant_name()}..."

    def _set_input_placeholder(self, text: str) -> None:
        self._input_placeholder = text.strip()
        update_settings(input_placeholder=self._input_placeholder)
        self.input_box.setPlaceholderText(self._get_input_placeholder())

    def _apply_input_and_bubble_theme(self) -> None:
        style = self._chat_style if self._chat_style in ("vn_pixel", "neko_pixel", "cyber_mono", "classic") else "vn_pixel"
        self._chat_style = style
        scale = max(0.75, min(1.5, float(self._sprite_scale)))
        fs_in = max(9.0, round(12.0 * scale, 1))
        fs_ub = max(8.5, round(11.0 * scale, 1))

        if self._vn_box:
            self._vn_box.set_theme(style)
        if hasattr(self, "_name_badge") and self._name_badge:
            self._name_badge.set_theme(style)

        pal_map = {
            "vn_pixel": {
                "shell_bg": "rgba(34, 24, 38, 242)", "bord": "#F9B5D0", "rad": "0px", "bw": "2px",
                "in_bg": "rgba(24, 16, 28, 242)", "in_fg": "#FFF5FA", "in_foc": "#FFD8E8",
                "ub_bg": "rgba(46, 30, 52, 235)", "ub_fg": "#FFE4F0",
                "btn_bg": "#3A1F3E", "btn_hov": "#FF5C9E", "btn_fg": "#F9B5D0",
                "ico": "#F9B5D0", "cam": "#FF8EC0", "font": "'JetBrains Mono', 'Consolas', monospace",
            },
            "neko_pixel": {
                "shell_bg": "rgba(40, 28, 34, 244)", "bord": "#FFB7C5", "rad": "0px", "bw": "2px",
                "in_bg": "rgba(28, 19, 24, 244)", "in_fg": "#FFF6EE", "in_foc": "#FFD8A8",
                "ub_bg": "rgba(52, 34, 42, 235)", "ub_fg": "#FFEAD6",
                "btn_bg": "#402631", "btn_hov": "#FF759F", "btn_fg": "#FFD8A8",
                "ico": "#FFB7C5", "cam": "#FFD8A8", "font": "'JetBrains Mono', 'Consolas', monospace",
            },
            "cyber_mono": {
                "shell_bg": "rgba(13, 13, 15, 248)", "bord": "#F5F5F7", "rad": "0px", "bw": "2px",
                "in_bg": "rgba(8, 8, 10, 248)", "in_fg": "#F5F5F7", "in_foc": "#FFFFFF",
                "ub_bg": "rgba(22, 22, 26, 242)", "ub_fg": "#E5E5EA",
                "btn_bg": "#141418", "btn_hov": "#3A3A44", "btn_fg": "#FFFFFF",
                "ico": "#FFFFFF", "cam": "#FFFFFF", "font": "'JetBrains Mono', 'Consolas', monospace",
            },
            "classic": {
                "shell_bg": "rgba(28, 28, 32, 238)", "bord": "#5A5A62", "rad": "12px", "bw": "1.5px",
                "in_bg": "rgba(20, 20, 24, 238)", "in_fg": "#FFFFFF", "in_foc": "#FF85B6",
                "ub_bg": "rgba(44, 44, 50, 220)", "ub_fg": "#F5F5F7",
                "btn_bg": "#3A2236", "btn_hov": "#FF5C9E", "btn_fg": "#FFE4F0",
                "ico": "#FFE4F0", "cam": "#FF8EC0", "font": _FONT_STACK,
            },
        }
        p = pal_map[style]

        self._chat_container.set_theme(style)
        self.input_box.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {p['in_bg']};
                color: {p['in_fg']};
                border: {p['bw']} solid {p['bord']};
                border-radius: {p['rad']};
                padding: 0px 8px;
                font-size: {fs_in}px;
                font-family: {p['font']};
            }}
            QLineEdit:focus {{
                border: {p['bw']} solid {p['in_foc']};
            }}
            """
        )
        self.user_bubble.setStyleSheet(
            f"""
            QLabel {{
                background-color: {p['ub_bg']};
                color: {p['ub_fg']};
                border: 1px solid {p['bord']};
                border-radius: {p['rad']};
                padding: 3px 8px;
                font-size: {fs_ub}px;
                font-family: {p['font']};
            }}
            """
        )
        btn_css = f"""
            QPushButton {{
                background-color: {p['btn_bg']};
                border: {p['bw']} solid {p['bord']};
                border-radius: {p['rad']};
                color: {p['btn_fg']};
                font-size: {fs_ub}px;
                font-weight: 700;
                font-family: {p['font']};
                padding: 0px;
            }}
            QPushButton:hover {{
                background-color: {p['btn_hov']};
                color: #FFFFFF;
                border: {p['bw']} solid #FFFFFF;
            }}
        """
        for b in (self.queue_badge, self.mic_btn, self.eye_btn, self.red_eye_btn):
            if isinstance(b, ThemedOverlayButton):
                b.set_theme(style, scale)
            else:
                b.setStyleSheet(btn_css)
        if hasattr(self, "_attach_badge") and self._attach_badge:
            self._attach_badge.set_theme(style)
        # Кастомные значки рисуются напрямую в ThemedOverlayButton под каждый скин

        # Панель ошибок тоже в едином пиксельном стиле выбранного скина
        for eb in (self.err_browser_btn, self.err_restart_btn, self.err_dismiss_btn):
            eb.setStyleSheet(btn_css.replace("padding: 0px;", "padding: 5px 10px;"))

    def _apply_chat_style(self) -> None:
        self._apply_input_and_bubble_theme()
        if self._vn_box:
            self._vn_box.refresh_name()
        if hasattr(self, '_name_badge') and self._name_badge:
            self._name_badge.refresh_name()
            if self._current_emotion == "sleepy":
                self.sprite_label.raise_()
            else:
                self.sprite_label.lower()
                self._vn_box.raise_()
            self.heart_label.raise_()
        self._style_continue_bar()
        if self._sc_widget is not None:
            self._sc_widget.apply_theme(self._chat_style)
        if self._long_panel is not None:
            self._long_panel.set_theme(self._chat_style)
        if self._jarvis_hud is not None:
            self._jarvis_hud.set_theme(self._chat_style)
        self.adjustSize()
        self._reposition_name_badge()

    def _select_chat_style(self, style: str) -> None:
        valid = ("vn_pixel", "neko_pixel", "cyber_mono", "classic")
        clean = style if style in valid else "vn_pixel"
        self._chat_style = clean
        update_settings(chat_style=clean)
        self._apply_chat_style()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_name_badge()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._rebuild_scaled_sprites()
        self._apply_chat_style()
        if getattr(self, "_needs_first_center", False):
            self._needs_first_center = False
            self._center_on_primary_screen()
        if not self._autohide_chat_input:
            QTimer.singleShot(90, self._show_chat_input)
        if self._sakura_enabled:
            QTimer.singleShot(120, lambda: self._toggle_sakura_petals(True))
        QTimer.singleShot(350, self._sync_jarvis_hud)
        QTimer.singleShot(4500, self._maybe_show_morning_briefing)

    def _show_error_bar(self, kind: str, _msg: str = "") -> None:
        self.err_browser_btn.show()
        self.err_restart_btn.setVisible(kind != "deepseek")
        self.error_bar.show()

    def _hide_error_bar(self) -> None:
        self.error_bar.hide()

    def _on_err_open_chromium(self) -> None:
        self._hide_error_bar()
        self._toggle_show_browser(True)

    def _restart_app(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        self._save_position()
        self._voice_input.stop_wake_word()
        self._hotkey.stop()
        self._eye_care_timer.stop()
        self._watch_timer.stop()
        self._stream_timer.stop()
        self._local_timers_poll.stop()
        self._idle_timer.stop()
        self._notes_ping_timer.stop()
        self._delayed_timer.stop()
        self._stop_tg_chat_mode(show_prompt=False)
        self._long_panel.hide()
        self._chat_panel.hide()
        self._vn_box.hide()
        if self._guide_window:
            self._guide_window.hide()
        if self._settings_window:
            self._settings_window.hide()
        self.hide()
        self.worker.stop()
        self.worker.wait(2000)

        main_py = Path(config.BASE_DIR) / "main.py"
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
        else:
            kwargs["start_new_session"] = True
        try:
            from modules.dev_copilot import stop_all_tunnels
            from modules.whisper_handsfree import handsfree_call
            from modules.tg_remote_bot import tg_remote_bot
            stop_all_tunnels()
            handsfree_call.stop()
            tg_remote_bot.stop()
        except Exception:
            pass
        if self._jarvis_hud:
            self._jarvis_hud.stop()
        stop_voxra_background()
        if getattr(self, "_single_instance_server", None):
            try:
                self._single_instance_server.close()
            except Exception:
                pass
        subprocess.Popen([sys.executable, str(main_py), "--restart-wait"], cwd=str(config.BASE_DIR), **kwargs)
        QApplication.quit()
        os._exit(0)

    def _factory_reset(self) -> None:
        """Полный сброс настроек и данных (кроме сессий DeepSeek/Telegram в Chromium) + перезапуск в приветствие."""
        if self._exiting:
            return
        self._exiting = True
        self._voice_input.stop_wake_word()
        self._hotkey.stop()
        self._eye_care_timer.stop()
        self._watch_timer.stop()
        self._stream_timer.stop()
        self._local_timers_poll.stop()
        self._idle_timer.stop()
        self._notes_ping_timer.stop()
        self._delayed_timer.stop()
        self._stop_tg_chat_mode(show_prompt=False)
        self._long_panel.hide()
        self._chat_panel.hide()
        self._vn_box.hide()
        if self._guide_window:
            self._guide_window.hide()
        if self._settings_window:
            self._settings_window.hide()
        self.hide()
        self.worker.stop()
        self.worker.wait(2000)

        if SLOTS_DIR.exists():
            try:
                shutil.rmtree(SLOTS_DIR, ignore_errors=True)
            except Exception as e:
                print(f"[FactoryReset] Не удалось очистить slots: {e}")

        for target_file in (
            SETTINGS_FILE,
            MEMORY_FILE,
            MEMORY_OLD_FILE,
            NOTES_FILE,
            TIMERS_FILE,
            CHAT_URL_FILE,
        ):
            try:
                Path(target_file).unlink(missing_ok=True)
            except Exception as e:
                print(f"[FactoryReset] Не удалось удалить {target_file}: {e}")

        main_py = Path(config.BASE_DIR) / "main.py"
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
        else:
            kwargs["start_new_session"] = True
        try:
            from modules.dev_copilot import stop_all_tunnels
            from modules.whisper_handsfree import handsfree_call
            from modules.tg_remote_bot import tg_remote_bot
            stop_all_tunnels()
            handsfree_call.stop()
            tg_remote_bot.stop()
        except Exception:
            pass
        if self._jarvis_hud:
            self._jarvis_hud.stop()
        stop_voxra_background()
        if getattr(self, "_single_instance_server", None):
            try:
                self._single_instance_server.close()
            except Exception:
                pass
        subprocess.Popen([sys.executable, str(main_py), "--restart-wait"], cwd=str(config.BASE_DIR), **kwargs)
        QApplication.quit()
        os._exit(0)

    def _archive_memory_only(self) -> None:
        archived, _ = archive_and_reset_memory()
        if archived > 0:
            self._set_bot_text(f"Сохранила {archived} записей в memory_old.json и очистила memory.json.")
        else:
            self._set_bot_text("memory.json уже содержит только базовый шаблон.")

    def _set_bot_text(self, text: str, animate: bool = True) -> None:
        self.bot_bubble.setText(text)
        if self._vn_box:
            self._fade_in_bubble()
            self._vn_box.set_text(text, animate=animate)
            self.adjustSize()
            self._reposition_name_badge()
            if not animate and not self._is_speaking:
                self._schedule_bubble_hide()

    # --- Фоновые тики: локальные таймеры, бездействие, заметки, наблюдение, стрим ---

    def _on_local_timers_tick(self) -> None:
        if self._exiting or not is_module_enabled("timers_notes"):
            return
        due = poll_due_timers()
        for emo, phrase in due:
            self._idle_tracker.touch()
            self.set_emotion(emo)
            self._set_bot_text(phrase)
            self.worker.speak_local(phrase, emo)

    def _on_idle_tick(self) -> None:
        if self._exiting or self._is_speaking or self._chat_mode_active or window_watcher.is_user_busy_in_quiet_app():
            return
        nudge = self._idle_tracker.check_idle(is_busy=self.worker.is_busy())
        if nudge:
            if (
                is_module_enabled("soundcloud")
                and not bool(load_settings().get("easter_egg_rasskazhem_done", False))
                and random.random() < 0.35
            ):
                update_settings(easter_egg_rasskazhem_done=True)
                self.worker.arm_rasskazhem_egg()
                emo = "wink"
                phrase = "Слушай, а давай включим в ск песню «Расскажем»? Очень хочется послушать её с тобой ♡"
                self.set_emotion(emo)
                self._set_bot_text(phrase)
                self.worker.speak_local(phrase, emo, cached=False)
                return
            emo, phrase = nudge
            if emo in ("neutral", "sad") and "sleepy" in self._scaled_sprites:
                emo = "sleepy"
            self.set_emotion(emo)
            self._set_bot_text(phrase)
            self.worker.speak_local(phrase, emo)

    def _on_notes_ping_tick(self) -> None:
        if (
            self._exiting
            or self._is_speaking
            or self._chat_mode_active
            or self.worker.is_busy()
            or not is_module_enabled("timers_notes")
        ):
            return
        self.worker.ping_notes()

    def _on_watch_tick(self) -> None:
        if (
            not self._watch_mode
            or is_module_enabled("stream_mode")
            or self._exiting
            or self._is_speaking
            or self._drag_pos is not None
            or self.worker.is_busy()
        ):
            return
        img_path, _ = self._capture_current_screen(hide_self=False)
        if img_path:
            self.worker.watch_screen(str(img_path), stream_mode=False)

    def _on_stream_tick(self) -> None:
        if (
            not is_module_enabled("stream_mode")
            or self._exiting
            or self._is_speaking
            or self._drag_pos is not None
            or self.worker.is_busy()
        ):
            return
        img_path, _ = self._capture_current_screen(hide_self=False)
        if img_path:
            self.worker.watch_screen(str(img_path), stream_mode=True)

    # --- Голосовой ввод (микрофон + wake-word) ---

    def _set_mic_active(self, active: bool) -> None:
        if self._vn_box:
            self._vn_box.set_audio_activity('mic' if active else '')
        if isinstance(self.mic_btn, ThemedOverlayButton):
            self.mic_btn.set_alert(active)
        if not active:
            self._apply_input_and_bubble_theme()


    def bring_to_front_from_second_instance(self) -> None:
        """Поднимает оверлей при попытке запустить второй экземпляр AURA."""
        if self._exiting:
            return
        self._hidden_by_hotkey = False
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self._fade_in_bubble()
        if hasattr(self, "_name_badge") and self._name_badge:
            self._name_badge.show()
            self._reposition_name_badge()
        self._show_chat_input()
        self.set_emotion("wink")
        self._set_bot_text("Я уже тут, на рабочем столе! ♡")

    def _sync_jarvis_hud(self) -> None:
        if self._exiting or self._hidden_by_hotkey:
            if self._jarvis_hud:
                self._jarvis_hud.stop()
            return
        if is_module_enabled("jarvis_hud"):
            if self._jarvis_hud is None:
                from modules.jarvis_hud import JarvisHudWidget
                self._jarvis_hud = JarvisHudWidget(self, theme=self._chat_style)
            self._jarvis_hud.set_theme(self._chat_style)
            self._jarvis_hud.set_ui_scale(self._sprite_scale)
            self._jarvis_hud.start()
        elif self._jarvis_hud is not None:
            self._jarvis_hud.stop()

    def _sync_tg_remote_bot(self) -> None:
        try:
            from modules.tg_remote_bot import tg_remote_bot
            if is_module_enabled("tg_remote_bot"):
                tg_remote_bot.configure_callbacks(
                    capture_screen_cb=lambda: self.worker._request_screen_capture(),
                    ask_aura_cb=self.worker.ask,
                    sys_cmd_cb=self.worker.run_sys_cmd,
                )
                tg_remote_bot.start()
            else:
                tg_remote_bot.stop()
        except Exception as e:
            print(f"[TGRemoteBot] Ошибка синхронизации: {e}")

    def _maybe_show_morning_briefing(self) -> None:
        if self._exiting or self._hidden_by_hotkey:
            return
        # Ждём, пока пройдёт стартовое приветствие (не перебиваем его и не даём ему стереть брифинг!)
        if self.worker.is_busy() or self._is_speaking or not self._chat_history:
            QTimer.singleShot(2500, self._maybe_show_morning_briefing)
            return
        if getattr(self, "_morning_briefing_loading", False):
            return
        self._morning_briefing_loading = True

        def _bg() -> None:
            try:
                from modules.proactive_brain import check_auto_morning_briefing, format_briefing_for_speech
                res = check_auto_morning_briefing()
                if res:
                    emo, report = res
                    spoken = format_briefing_for_speech(report)
                    QTimer.singleShot(0, lambda e=emo, r=report, sp=spoken: self._present_morning_briefing(e, r, sp))
            except Exception as exc:
                print(f"[Briefing] Ошибка авто-брифинга: {exc}")
            finally:
                self._morning_briefing_loading = False

        threading.Thread(target=_bg, daemon=True).start()

    def _present_morning_briefing(self, emo: str, report: str, spoken: str) -> None:
        if self._exiting or self._hidden_by_hotkey:
            return
        if self.worker.is_busy() or self._is_speaking:
            QTimer.singleShot(2000, lambda: self._present_morning_briefing(emo, report, spoken))
            return
        self._on_reply("explain" if len(report) > 180 else emo, report)
        if spoken:
            self.worker.speak_local(spoken, emo, cached=False)

    def _on_clipboard_sense_tick(self) -> None:
        if self._exiting or self._is_speaking or self._chat_mode_active or self._hidden_by_hotkey:
            return
        try:
            from modules.clipboard_sense import clipboard_sense
            cb = QApplication.clipboard()
            if not cb:
                return
            offer = clipboard_sense.process_clipboard(cb.text() or "")
            if offer:
                emo, phrase = offer
                self.set_emotion(emo)
                self._set_bot_text(phrase)
                self.worker.speak_local(phrase, emo, cached=False)
        except Exception:
            pass

    def _on_jarvis_bg_tick(self) -> None:
        if self._exiting or self._chat_mode_active:
            return
        # 1. Монитор аномалий CPU / RAM / Батарея
        try:
            from modules.anomaly_monitor import anomaly_monitor
            alert = anomaly_monitor.poll()
            if alert:
                emo, phrase = alert
                self.set_emotion(emo)
                self._set_bot_text(phrase)
                self.worker.speak_local(phrase, emo, cached=False)
                return
        except Exception:
            pass
        # 2. Watch-режим на логи
        try:
            from modules.dev_copilot import log_watcher
            err_snip = log_watcher.poll()
            if err_snip and not self.worker.is_busy():
                self.worker.ask(
                    f"[СИСТЕМА — Watch-режим поймал новую ошибку в логе! Кратко объясни причину и предложи фикс]:\n{err_snip}"
                )
                return
        except Exception:
            pass
        # 3. Cron-привычки и расписание
        try:
            from modules.proactive_brain import poll_due_cron_jobs
            for emo, phrase in poll_due_cron_jobs():
                self.set_emotion(emo)
                self._set_bot_text(phrase)
                self.worker.speak_local(phrase, emo, cached=False)
        except Exception:
            pass
        # 4. Напоминания календаря (за 10 мин до события)
        try:
            from modules.comm_hub import poll_calendar_reminders
            for emo, phrase in poll_calendar_reminders():
                self.set_emotion(emo)
                self._set_bot_text(phrase)
                self.worker.speak_local(phrase, emo, cached=False)
        except Exception:
            pass

    def _on_timeline_tick(self) -> None:
        if self._exiting:
            return
        try:
            from modules.proactive_brain import activity_timeline
            title = window_watcher.get_active_window_title() if hasattr(window_watcher, "get_active_window_title") else ""
            if title:
                activity_timeline.record_sample(title, duration_sec=60)
        except Exception:
            pass

    def _run_region_capture(self, mode: str) -> None:
        try:
            from modules.screen_ocr_tools import capture_screen_region_interactive, ocr_image_fast, quick_translate_text
            img_path = capture_screen_region_interactive()
            if not img_path:
                self._set_bot_text("Выделение области отменено.")
                return
            if mode == "ask":
                self.worker.ask_with_screen("Посмотри выделенный фрагмент экрана и объясни/помоги с ним.", str(img_path))
                return
            ok_o, txt_o = ocr_image_fast(img_path)
            if not ok_o:
                self.set_emotion("sad")
                self._set_bot_text(txt_o)
                return
            if mode == "ocr":
                cb = QApplication.clipboard()
                if cb:
                    cb.setText(txt_o)
                self.set_emotion("happy")
                self._on_reply("explain" if len(txt_o) > 200 else "happy", f"Скопировала распознанный текст в буфер обмена:\n{txt_o}")
            elif mode == "translate":
                ok_t, tr_txt = quick_translate_text(txt_o)
                self.set_emotion("idea" if ok_t else "sad")
                self._on_reply("explain" if len(tr_txt) > 200 else "idea", tr_txt)
        except Exception as e:
            self._set_bot_text(f"Ошибка захвата области: {e}")

    def _on_ui_action_requested(self, action: str) -> None:
        if self._exiting:
            return
        if action == "open_settings":
            self.open_settings_window()
        elif action == "open_guide":
            self.open_guide_window()
        elif action.startswith("start_game:"):
            mod_id = action.split(":", 1)[1].strip()
            self._launch_game_module(mod_id)
        elif action.startswith("copy_text:"):
            txt_c = action.split(":", 1)[1]
            cb = QApplication.clipboard()
            if cb and txt_c:
                cb.setText(txt_c)
        elif action == "review_clipboard":
            from modules.dev_copilot import build_code_review_prompt
            cb = QApplication.clipboard()
            ok_r, pr_r = build_code_review_prompt(cb.text() if cb else "")
            if ok_r:
                self.worker.ask(pr_r)
            else:
                self._set_bot_text(pr_r)
        elif action == "translate_clipboard":
            from modules.screen_ocr_tools import quick_translate_text
            cb = QApplication.clipboard()
            ok_t, tr_t = quick_translate_text(cb.text() if cb else "")
            self._on_reply("explain" if len(tr_t) > 200 else ("idea" if ok_t else "sad"), tr_t)
        elif action.startswith("region_capture:"):
            mode_rc = action.split(":", 1)[1].strip() or "ask"
            QTimer.singleShot(120, lambda m=mode_rc: self._run_region_capture(m))
        elif action == "handsfree:start":
            from modules.whisper_handsfree import handsfree_call
            ok_hf, msg_hf = handsfree_call.start(
                on_utterance=self._stt_result_sig.emit,
                on_barge_in=self._barge_in_sig.emit,
                on_state=self._stt_state_sig.emit,
                on_status=self._stt_status_sig.emit,
            )
            self._set_bot_text(msg_hf)
        elif action == "handsfree:stop":
            from modules.whisper_handsfree import handsfree_call
            _ok_hf, msg_hf = handsfree_call.stop()
            self._set_bot_text(msg_hf)
        elif action == "hud:show":
            set_module_enabled("jarvis_hud", True)
            self._sync_jarvis_hud()
        elif action == "hud:hide":
            set_module_enabled("jarvis_hud", False)
            self._sync_jarvis_hud()

    def _open_soundcloud_chromium(self) -> None:
        if not self._show_browser:
            self._toggle_show_browser(True)
        self.worker.open_soundcloud_chromium()

    def _select_aura_tag(self, raw_tag: str) -> None:
        clean = set_aura_tag(raw_tag)
        self._tg_prefix_text = clean
        self.worker.set_tg_prefix_text(clean)
        if hasattr(self, "_name_badge") and self._name_badge:
            self._name_badge.refresh_name()
        self._reposition_name_badge()

    def _on_barge_in(self) -> None:
        """Перебивание голосом: как только услышала своё имя — мгновенно замолкает."""
        self.worker.stop_speaking()

    def _reposition_attach_badge(self) -> None:
        if not hasattr(self, "_attach_badge") or not self._attach_badge.isVisible() or not self._vn_box:
            return
        vn_tl = self._vn_box.mapToGlobal(QPoint(0, 0))
        bx = max(8, vn_tl.x() - self._attach_badge.width() - 8)
        by = vn_tl.y() + max(0, (self._vn_box.height() - self._attach_badge.height()) // 2)
        self._attach_badge.move(bx, by)
        self._attach_badge.raise_()

    def _set_attached_file(self, path: Path) -> None:
        if not path.is_file():
            return
        self._attached_file = path.resolve()
        self._attach_badge.set_file(self._attached_file)
        self._attach_badge.show()
        self._reposition_attach_badge()
        self._show_chat_input()
        self._set_bot_text(f"Прикрепила «{self._attached_file.name}»! Напиши, что с ним сделать ♡", animate=False)

    def _clear_attached_file(self) -> None:
        self._attached_file = None
        if hasattr(self, "_attach_badge") and self._attach_badge:
            self._attach_badge.hide()

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md and md.hasUrls():
            for u in md.urls():
                if u.isLocalFile() and Path(u.toLocalFile()).is_file():
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:
        md = event.mimeData()
        if md and md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    p = Path(u.toLocalFile())
                    if p.is_file():
                        self._set_attached_file(p)
                        event.acceptProposedAction()
                        return
        event.ignore()

    def _on_mic_clicked(self) -> None:
        self._idle_tracker.touch()
        self.worker.stop_speaking()
        if self._voice_input.is_listening():
            self._voice_input.stop_listening(commit=True)
            return
        self._voice_input.listen_once(
            on_result=self._stt_result_sig.emit,
            on_status=self._stt_status_sig.emit,
            on_error=self._stt_error_sig.emit,
            on_state=self._stt_state_sig.emit,
        )

    def _on_stt_result(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        self._idle_tracker.touch()
        self._dispatch_user_message(clean, prefix_icon="🎙 ")

    def _on_wake_only(self) -> None:
        self._idle_tracker.touch()
        self.worker.stop_speaking()
        self.mic_btn.show()
        self._set_mic_active(True)
        self.set_emotion("happy")
        self._set_bot_text("Да, я слушаю!")
        self.worker.speak_local("Да, я слушаю!", "happy")
        QTimer.singleShot(650, self._on_mic_clicked)

    # --- Фотоаппарат (скриншот с задержкой) ---

    def _on_delayed_screen(self) -> None:
        if self._delayed_timer.isActive():
            self._delayed_timer.stop()
            self.red_eye_btn.setText("")
            self.red_eye_btn.set_icon_kind("camera")
            self._apply_input_and_bubble_theme()
            self._set_bot_text("Отменила отложенный скриншот.")
            return

        self._idle_tracker.touch()
        self._delayed_prompt = self.input_box.text().strip()
        self.input_box.clear()
        self._delayed_left = max(1, self._delayed_screen_sec)
        self.red_eye_btn.set_icon_kind("")
        self.red_eye_btn.setText(str(self._delayed_left))
        self._set_bot_text(f"Сделаю скриншот через {self._delayed_left} сек...")
        self._delayed_timer.start()

    def _on_delayed_screen_tick(self) -> None:
        self._delayed_left -= 1
        if self._delayed_left > 0:
            self.red_eye_btn.setText(str(self._delayed_left))
            return

        self._delayed_timer.stop()
        self.red_eye_btn.setText("")
        self._apply_input_and_bubble_theme()
        self._do_send_screen(self._delayed_prompt)
        self._delayed_prompt = ""

    # --- Режим общения в Telegram ---

    def _on_chat_poll_tick(self) -> None:
        if not self._chat_mode_active or self._exiting:
            return
        if not self.worker.is_busy():
            self.worker.poll_tg_chat()

    def _on_tg_messages_received(self, new_msgs: list[str]) -> None:
        if not self._chat_mode_active:
            return
        self._pending_tg_msgs.extend(new_msgs)
        self._chat_debounce_timer.start()

    def _on_chat_debounce_fire(self) -> None:
        if not self._chat_mode_active or not self._pending_tg_msgs or not self._chat_mode_target:
            return
        if self._chat_replies_sent >= TG_CHAT_MAX_REPLIES:
            self._stop_tg_chat_mode(show_prompt=True)
            self._set_bot_text("Лимит ответов в чате достигнут — продолжим?")
            return

        batch = list(self._pending_tg_msgs)
        self._pending_tg_msgs.clear()
        self._chat_replies_sent += 1
        self.worker.reply_tg_chat(self._chat_mode_target, batch)

    def _start_tg_chat_mode(self, chat_name: str, minutes: int = 0) -> None:
        if not (self._tg_enabled and is_module_enabled("telegram")):
            self._set_bot_text("Включи модуль Telegram в настройках, чтобы я могла общаться в чате.")
            return

        duration = max(2, min(30, minutes)) if minutes > 0 else self._chat_duration_min
        self._hide_continue_bar()

        # Если режим общения уже активен в этом же чате — просто продлеваем таймер без переоткрытия!
        if self._chat_mode_active and self._chat_mode_target and self._chat_mode_target.lower() == chat_name.lower():
            self._chat_session_min = duration
            self._chat_replies_sent = 0
            self._chat_end_timer.start(duration * 60 * 1000)
            print(f"[TG Chat] Таймер общения в «{self._chat_mode_target}» продлён на {duration} мин.")
            return
        self._chat_mode_target = chat_name
        self._chat_session_min = duration
        self._chat_mode_active = True
        self._chat_replies_sent = 0
        self._pending_tg_msgs.clear()

        self.worker.open_tg_chat(chat_name)
        self._chat_poll_timer.start()
        self._chat_end_timer.start(duration * 60 * 1000)
        print(f"[TG Chat] Режим общения запущен: «{chat_name}» на {duration} мин.")
        self._update_status_lamp()

    def _stop_tg_chat_mode(self, show_prompt: bool = False) -> None:
        self._chat_mode_active = False
        self._chat_poll_timer.stop()
        self._chat_debounce_timer.stop()
        self._chat_end_timer.stop()
        self._pending_tg_msgs.clear()
        self.worker.stop_tg_chat()

        self._update_status_lamp()
        if show_prompt and self._chat_mode_target:
            self.continue_btn.setText(
                f"Продолжить «{self._chat_mode_target}» (+{self._chat_session_min}м)?"
            )
            self._style_continue_bar()
            self.continue_bar.show()
            self._reposition_continue_bar()

    def _on_chat_mode_expired(self) -> None:
        self._stop_tg_chat_mode(show_prompt=True)
        self._set_bot_text(
            f"Прошло {self._chat_session_min} мин. Продолжить общение в «{self._chat_mode_target}»?"
        )

    def _on_continue_chat(self) -> None:
        if self._chat_mode_target:
            self._start_tg_chat_mode(self._chat_mode_target, self._chat_session_min)

    def _hide_continue_bar(self) -> None:
        self.continue_bar.hide()
        if hasattr(self, '_attach_badge') and self._attach_badge:
            self._attach_badge.hide()
        self.adjustSize()

    # --- Захват экрана ---

    def _capture_current_screen(
        self, hide_self: bool = True
    ) -> tuple[Path | None, tuple[int, int, int, int] | None]:
        out_path = Path(tempfile.gettempdir()) / "tyan_screen.jpg"
        raw_png = Path(tempfile.gettempdir()) / "tyan_screen_full.png"

        screen = (
            QApplication.screenAt(self.frameGeometry().center())
            or self.screen()
            or QApplication.primaryScreen()
        )
        if not screen:
            return None, None

        geo = screen.geometry()
        geo_tuple = (geo.x(), geo.y(), geo.width(), geo.height())

        is_linux = sys.platform.startswith("linux")
        is_wayland = is_linux and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

        was_chat_vis = False
        was_long_vis = False
        was_attach_vis = False
        if hide_self:
            self._screen_capture_depth += 1
            was_chat_vis = hasattr(self, "_chat_panel") and self._chat_panel.isVisible()
            was_long_vis = hasattr(self, "_long_panel") and self._long_panel.isVisible()
            was_attach_vis = hasattr(self, "_attach_badge") and self._attach_badge.isVisible()
            # Делаем окна прозрачными вместо hide(), чтобы WM (X11/Wayland/Win) не терял окно после серии скринов!
            if was_chat_vis:
                self._chat_anim_group.stop()
                self._chat_panel.setWindowOpacity(0.0)
            if was_long_vis:
                self._long_panel.setWindowOpacity(0.0)
            if was_attach_vis:
                self._attach_badge.setWindowOpacity(0.0)
            if self._sakura_overlay and self._sakura_overlay.isVisible():
                self._sakura_overlay.setWindowOpacity(0.0)
            self.setWindowOpacity(0.0)
            QApplication.processEvents()
            time.sleep(0.10)

        try:
            pix = QPixmap()
            if not is_wayland:
                pix = screen.grabWindow(0)

            if is_linux and _is_image_blank(pix):
                if raw_png.exists():
                    raw_png.unlink()

                if shutil.which("gnome-screenshot"):
                    subprocess.run(["gnome-screenshot", "-f", str(raw_png)], check=False)
                elif shutil.which("spectacle"):
                    subprocess.run(["spectacle", "-b", "-n", "-o", str(raw_png)], check=False)
                elif shutil.which("grim"):
                    subprocess.run(["grim", str(raw_png)], check=False)

                if raw_png.exists():
                    full_pix = QPixmap(str(raw_png))
                    if not full_pix.isNull():
                        screens = QApplication.screens()
                        if len(screens) <= 1:
                            pix = full_pix
                        else:
                            min_x = min(s.geometry().x() for s in screens)
                            min_y = min(s.geometry().y() for s in screens)
                            dpr = screen.devicePixelRatio()
                            x = int((geo.x() - min_x) * dpr)
                            y = int((geo.y() - min_y) * dpr)
                            w = int(geo.width() * dpr)
                            h = int(geo.height() * dpr)
                            pix = full_pix.copy(x, y, w, h)

            if not _is_image_blank(pix):
                pix.save(str(out_path), "JPG", 85)
                return out_path, geo_tuple
        finally:
            if hide_self:
                self._screen_capture_depth = max(0, self._screen_capture_depth - 1)
                if self._screen_capture_depth == 0 and not self._exiting and not self._hidden_by_hotkey:
                    self.setWindowOpacity(1.0)
                    if not self.isVisible():
                        self.show()
                    self.raise_()
                    if self._vn_box:
                        self._vn_box.show()
                    if hasattr(self, "_name_badge") and self._name_badge:
                        self._name_badge.show()
                        self._reposition_name_badge()
                    if was_long_vis:
                        self._long_panel.setWindowOpacity(1.0)
                        self._long_panel.show()
                    if was_attach_vis:
                        self._attach_badge.setWindowOpacity(1.0)
                        self._attach_badge.show()
                        self._reposition_attach_badge()
                    if self._sakura_overlay and self._sakura_enabled:
                        self._sakura_overlay.setWindowOpacity(1.0)
                    if was_chat_vis or not self._autohide_chat_input:
                        self._chat_panel.setWindowOpacity(1.0)
                        self._chat_panel.show()
                        self._reposition_chat_panel()
                    QApplication.processEvents()

        return None, geo_tuple

    # --- Спрайты и обработчики UI ---

    def set_emotion(self, emotion: str) -> None:
        self._current_emotion = emotion
        scaled = (
            self._scaled_sprites.get(emotion)
            or self._scaled_sprites.get("neutral")
            or self._scaled_sprites.get("happy")
        )
        if scaled:
            self.sprite_label.setPixmap(scaled)
        if hasattr(self, "_vn_box") and self._vn_box is not None:
            if emotion == "sleepy":
                self.sprite_label.raise_()
            else:
                self.sprite_label.lower()
                self._vn_box.raise_()
            if hasattr(self, "heart_label"):
                self.heart_label.raise_()

    def _on_menu_heart(self) -> None:
        self.set_emotion("love")
        self._set_bot_text("<3")
        self.show_heart()
        self.worker.speak_local("Хи-хи!", "love", cached=True)

    def _on_propose_marriage(self) -> None:
        if is_married():
            return
        reply = accept_proposal()
        self._idle_tracker.touch()
        self.set_emotion("love")
        self._set_bot_text(reply)
        self.show_heart()
        QTimer.singleShot(450, self.show_heart)
        self.worker.speak_local(reply, "love")

    def show_heart(self) -> None:
        start_x = self.width() // 2 + 45
        start_y = self.sprite_label.y() + 60
        self.heart_label.move(start_x, start_y)
        self._heart_opacity.setOpacity(1.0)
        self.heart_label.show()

        self._pos_anim = QPropertyAnimation(self.heart_label, b"pos")
        self._pos_anim.setDuration(1100)
        self._pos_anim.setStartValue(QPoint(start_x, start_y))
        self._pos_anim.setEndValue(QPoint(start_x + 15, start_y - 90))
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_anim = QPropertyAnimation(self._heart_opacity, b"opacity")
        self._fade_anim.setDuration(1100)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)

        self._pos_anim.start()
        self._fade_anim.start()
        QTimer.singleShot(1150, self.heart_label.hide)

    def _dispatch_user_message(self, text: str, prefix_icon: str = "") -> None:
        attached = self._attached_file
        if attached is not None:
            self._clear_attached_file()
        shown_txt = f"{prefix_icon}{text}" if prefix_icon else text
        if attached is not None:
            shown_txt = f"📎 {attached.name}: {shown_txt}"
        if self.worker.is_busy():
            self.user_bubble.setText(f"⏱ В очереди: {shown_txt}")
        else:
            self.user_bubble.setText(shown_txt)
        self._show_chat_input()
        self.user_bubble.show()
        self._sync_chat_viewport_height()
        self._fade_in_bubble()
        self._record_history("Ты", shown_txt)
        event_bus.on_user_message.emit(text)

        if attached is not None and attached.is_file():
            if attached.suffix.lower() in _IMAGE_EXTS:
                self.worker.ask_with_screen(text or "Посмотри это изображение и прокомментируй.", str(attached))
                return
            try:
                from modules.doc_reader import read_document_for_llm
                ok_doc, doc_body = read_document_for_llm(attached, max_chars=14000)
                if ok_doc:
                    enriched = f"[Прикреплённый файл «{attached.name}» ({attached})]:\n{doc_body}\n\n{text}"
                else:
                    enriched = f"[Прикреплённый файл «{attached.name}» ({attached}), заметка: {doc_body}]\n{text}"
            except Exception as e:
                enriched = f"[Пользователь прикрепил файл «{attached.name}» ({attached}), прочитать не удалось: {e}]\n{text}"
            self.worker.ask(enriched)
            return

        self.worker.ask(text)

    def _on_send(self) -> None:
        text = self.input_box.text().strip()
        if not text and self._attached_file is None:
            return
        if not text and self._attached_file is not None:
            text = "Посмотри прикреплённый файл."
        self._idle_tracker.touch()
        self.input_box.clear()
        self._dispatch_user_message(text)

    def _do_send_screen(self, user_text: str) -> None:
        img_path, _ = self._capture_current_screen(hide_self=True)
        if not img_path:
            self._set_bot_text("Не получилось сделать скриншот экрана...")
            return

        prompt = user_text or "Посмотри, что у меня сейчас на экране, и прокомментируй."
        bubble_text = f"👁 {user_text}" if user_text else "👁 [Показал экран]"

        self.user_bubble.setText(bubble_text)
        self._show_chat_input()
        self.user_bubble.show()
        self._sync_chat_viewport_height()
        self._fade_in_bubble()
        self.worker.ask_with_screen(prompt, str(img_path))

    def _on_send_screen(self) -> None:
        self._idle_tracker.touch()
        user_text = self.input_box.text().strip()
        self.input_box.clear()
        self._do_send_screen(user_text)

    def _on_reply(self, emotion: str, text: str) -> None:
        self._idle_tracker.touch()
        display_text = apply_letter_swap(text)
        self._record_history(emotion, display_text)
        event_bus.on_reply.emit(emotion, display_text)
        if emotion not in ("angry", "sad"):
            self._hide_error_bar()
        is_long = (emotion == "explain") or (len(display_text) >= LONG_TEXT_THRESHOLD)

        if is_long:
            display_emo = "explain" if "explain" in self._scaled_sprites else emotion
            self.set_emotion(display_emo)
            self._long_panel.show_text(display_text, self)
            preview = display_text.splitlines()[0][:95].strip()
            if len(display_text) > len(preview):
                preview += "… (подробно в окне)"
            self._set_bot_text(preview)
        else:
            self.set_emotion(emotion)
            self._set_bot_text(display_text)

        if emotion == "love":
            self.show_heart()
        try:
            from modules.tg_remote_bot import tg_remote_bot
            tg_remote_bot.forward_aura_reply_if_waiting(display_text)
        except Exception:
            pass

    # --- Обработчики настроек меню ---

    def _toggle_voice(self) -> None:
        self._voice_muted = not self._voice_muted
        self.worker.set_muted(self._voice_muted)

    def _select_preset(self, preset_key: str) -> None:
        self._current_preset = preset_key
        self.worker.set_voice_preset(preset_key)

    def _select_voice_volume(self, vol: int) -> None:
        self._voice_volume = vol
        self.worker.set_voice_volume(vol)

    def _select_rvc_pitch(self, pitch: int) -> None:
        self._rvc_pitch = pitch
        self.worker.set_rvc_pitch(pitch)

    def _toggle_emotion_fx(self, checked: bool) -> None:
        self._emotion_fx = checked
        self.worker.set_emotion_fx(checked)

    def _toggle_wake_word(self, checked: bool) -> None:
        self._wake_word_enabled = bool(checked)
        update_settings(wake_word_enabled=self._wake_word_enabled)
        set_module_enabled("wake_word", self._wake_word_enabled)
        self._sync_wake_word()

    def _open_rvc_dir(self) -> None:
        RVC_DIR.mkdir(parents=True, exist_ok=True)
        _open_file_native(RVC_DIR)

    def _open_reactions_dir(self) -> None:
        ensure_reactions_dir()
        _open_file_native(REACTIONS_DIR)

    def _run_tg_full_history(self, chat_name: str, limit: int, task: str) -> None:
        self._set_bot_text(f"Выгружаю переписку «{chat_name}»…")
        self.worker.analyze_tg_full_history(chat_name, limit, task)

    def _record_history(self, role_or_emo: str, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        ts = datetime.now().strftime("%H:%M")
        self._chat_history.append((ts, role_or_emo, clean))
        if len(self._chat_history) > 15:
            self._chat_history = self._chat_history[-15:]

    def get_chat_history(self) -> list[tuple[str, str, str]]:
        return list(self._chat_history)

    def _select_music_volume(self, vol: int) -> None:
        self._music_volume = max(0, min(100, int(vol)))
        self.worker.set_music_volume(self._music_volume)
        event_bus.on_music_volume_changed.emit(self._music_volume)

    def _select_yt_player(self, player: str) -> None:
        self._yt_player = player
        self.worker.set_yt_player(player)

    def _toggle_yt_audio_only(self, checked: bool) -> None:
        self._yt_audio_only = checked
        self.worker.set_yt_audio_only(checked)

    def _select_yt_window_size(self, size: str) -> None:
        self._yt_window_size = size
        self.worker.set_yt_window_size(size)

    def _select_yt_cookies_browser(self, browser: str) -> None:
        self._yt_cookies_browser = browser
        self.worker.set_yt_cookies_browser(browser)

    def _toggle_tg_enabled(self, checked: bool) -> None:
        self._tg_enabled = checked
        self.worker.set_tg_enabled(checked)
        if not checked and self._chat_mode_active:
            self._stop_tg_chat_mode(show_prompt=False)

    def _toggle_tg_auto(self, checked: bool) -> None:
        self._tg_auto = checked
        self.worker.set_tg_auto(checked)

    def _toggle_tg_prefix(self, checked: bool) -> None:
        self._tg_prefix = checked
        self.worker.set_tg_prefix(checked)

    def _select_tg_prefix_text(self, text: str) -> None:
        self._tg_prefix_text = text
        self.worker.set_tg_prefix_text(text)

    def _edit_custom_tg_prefix(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Подпись в Telegram",
            "Введи шапку для сообщений в Telegram:",
            text=self._tg_prefix_text,
        )
        if ok and text.strip():
            self._select_tg_prefix_text(text.strip())

    def _edit_assistant_name(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Имя помощницы",
            "Как мне тебя называть? Введи новое имя:",
            text=get_assistant_name(),
        )
        if ok and text.strip():
            new_name = set_assistant_name(text.strip())
            self.input_box.setPlaceholderText(f"Написать {new_name}...")
            self._sync_wake_word()
            self._set_bot_text(f"Теперь меня зовут {new_name}!")

    def _set_chat_duration(self, minutes: int) -> None:
        self._chat_duration_min = minutes
        update_settings(chat_duration_min=minutes)

    def _set_tg_history_limit(self, limit: int) -> None:
        self._tg_history_limit = limit
        self.worker.set_tg_history_limit(limit)

    def _toggle_memory_enabled(self, checked: bool) -> None:
        self._memory_enabled = checked
        self.worker.set_memory_enabled(checked)

    def _select_remind_every(self, every: int) -> None:
        self._remind_every = max(2, min(10, int(every)))
        self.worker.set_remind_every(self._remind_every)

    def _select_second_brain_every(self, every: int) -> None:
        self._second_brain_every = int(every)
        update_settings(second_brain_every=self._second_brain_every)

    def _select_delayed_screen_sec(self, sec: int) -> None:
        self._delayed_screen_sec = max(1, min(10, int(sec)))
        update_settings(delayed_screen_sec=self._delayed_screen_sec)
        self.red_eye_btn.setToolTip(f"Скриншот с задержкой ({self._delayed_screen_sec} сек)")

    def _select_long_text_side(self, side: str) -> None:
        self._long_text_side = side
        self._long_panel.set_side(side)

    def _select_sprite_scale(self, scale: float) -> None:
        self._sprite_scale = max(0.75, min(1.5, float(scale)))
        update_settings(sprite_scale=self._sprite_scale)
        self._rebuild_scaled_sprites()

    def _select_sc_player(self, player: str) -> None:
        self._sc_player = str(player)
        self.worker.set_sc_player(self._sc_player)

    def _run_quick_sys_cmd(self, cmd: str) -> None:
        self.worker.run_sys_cmd(cmd)

    def _open_log_file(self) -> None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not LOG_FILE.exists():
            LOG_FILE.write_text("", encoding="utf-8")
        _open_file_native(LOG_FILE)

    def _test_laugh_phrase(self, phrase: str) -> None:
        # TODO(5.8): убрать временный тест смеха после выбора лучшего варианта
        self.set_emotion("happy")
        self._set_bot_text(phrase)
        self.worker.speak_local(phrase, "happy", cached=True)

    def _clear_tts_cache(self) -> None:
        cnt = self.worker.clear_tts_cache()
        self._set_bot_text(f"Кэш голоса очищен (удалено файлов: {cnt}).")

    def _switch_memory_slot(self, slot: int) -> None:
        self._stop_tg_chat_mode(show_prompt=False)
        self._long_panel.hide()
        self.worker.switch_memory_slot(int(slot))

    def _clear_current_slot_memory(self) -> None:
        self._stop_tg_chat_mode(show_prompt=False)
        self._long_panel.hide()
        self.worker.clear_current_slot()

    def _open_memory_file(self) -> None:
        ensure_memory_file()
        _open_file_native(get_slot_file("memory.json"))

    def _open_old_memory_file(self) -> None:
        if MEMORY_OLD_FILE.exists():
            _open_file_native(MEMORY_OLD_FILE)
        else:
            self._set_bot_text("Архив памяти memory_old.json пока пуст.")

    def _restore_old_memory(self) -> None:
        count = restore_last_archive()
        if count > 0:
            self._set_bot_text(f"Восстановила {count} записей из архива памяти!")
        else:
            self._set_bot_text("В memory_old.json пока нет сохранённых архивов.")

    def _open_notes_file(self) -> None:
        nf = get_slot_file('notes.json')
        if not nf.exists():
            nf.parent.mkdir(parents=True, exist_ok=True)
            nf.write_text('[]', encoding='utf-8')
        _open_file_native(nf)

    def _toggle_watch_mode(self, checked: bool) -> None:
        self._watch_mode = bool(checked)
        update_settings(watch_mode=self._watch_mode)
        if self._watch_mode:
            self._watch_timer.start(max(1, self._watch_interval_min) * 60 * 1000)
            self._set_bot_text(f"Режим наблюдения включён (каждые {self._watch_interval_min} мин).")
        else:
            self._watch_timer.stop()
            self._set_bot_text("Режим наблюдения выключен.")

    def _select_watch_interval(self, minutes: int) -> None:
        self._watch_interval_min = max(1, int(minutes))
        update_settings(watch_interval_min=self._watch_interval_min)
        if self._watch_mode:
            self._watch_timer.start(self._watch_interval_min * 60 * 1000)

    def _select_bubble_autohide(self, ms: int) -> None:
        self._bubble_autohide_ms = ms
        update_settings(bubble_autohide_ms=ms)
        if ms <= 0:
            self._bubble_hide_timer.stop()
            self._fade_in_bubble()
        else:
            self._bubble_hide_timer.setInterval(ms)
            self._bubble_hide_timer.start()

    def _toggle_show_browser(self, checked: bool) -> None:
        self._show_browser = checked
        self.worker.set_show_browser(checked)

    def _select_base_module(self, mod_id: str) -> None:
        set_base_module(mod_id)
        labels = {
            "deepseek_web": "DeepSeek Web (Chromium)",
            "local_llm": "Локальная LLM (Ollama / LM Studio)",
            "api_llm": "LLM по API (OpenAI-совместимый)",
        }
        self._set_bot_text(f"Ядро ИИ переключено: {labels.get(mod_id, mod_id)}!")

    def _toggle_extra_module(self, mod_id: str, checked: bool) -> None:
        set_module_enabled(mod_id, checked)
        self._refresh_module_ui()

    def open_settings_window(self) -> None:
        if self._settings_window is not None:
            self._settings_window.close()
        self._settings_window = SettingsWindow(self)
        self._settings_window.show()
        self._settings_window.raise_()
        self._settings_window.activateWindow()

    def open_guide_window(self) -> None:
        if self._guide_window is None:
            self._guide_window = GuideWindow()
        self._guide_window.refresh_modules(animated=True)
        self._guide_window.show()
        self._guide_window.raise_()
        self._guide_window.activateWindow()

    def _open_setup_wizard(self) -> None:
        from ui.setup_wizard import SetupWizard

        dlg = SetupWizard(None, is_reconfigure=True)
        if dlg.exec():
            self._refresh_module_ui()
            self._set_bot_text("Настройки ПК и имени обновлены!")

    def _on_reset_memory(self) -> None:
        self._stop_tg_chat_mode(show_prompt=False)
        self._hide_continue_bar()
        self._long_panel.hide()
        self._chat_panel.hide()
        self._vn_box.hide()
        if self._guide_window:
            self._guide_window.hide()
        if self._settings_window:
            self._settings_window.hide()
        self.user_bubble.clear()
        self.user_bubble.hide()
        self.set_emotion("neutral")
        self.worker.reset_memory()

    def _on_delayed_quit(self) -> None:
        QTimer.singleShot(1400, self._on_quit)

    def _animate_widget_slide_down(self, w: QWidget, duration: int = 750, offset_y: int = 85) -> None:
        if not w or not w.isVisible():
            return
        pos_anim = QPropertyAnimation(w, b"pos", self)
        pos_anim.setDuration(duration)
        pos_anim.setStartValue(w.pos())
        pos_anim.setEndValue(QPoint(w.x(), w.y() + offset_y))
        pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)

        op_anim = QPropertyAnimation(w, b"windowOpacity", self)
        op_anim.setDuration(duration)
        op_anim.setStartValue(w.windowOpacity())
        op_anim.setEndValue(0.0)
        op_anim.setEasingCurve(QEasingCurve.Type.InQuad)

        self._exit_anims.extend([pos_anim, op_anim])
        pos_anim.start()
        op_anim.start()

    def _on_quit(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        print("[Exit] 1/4 Завершение работы AURA: остановка таймеров и модулей...")

        # Жёсткий фоновый страховщик (daemon=True): процесс гарантированно закроется через 3.5 сек
        safety = threading.Timer(8.0, lambda: (print("[Exit] Принудительное завершение по таймауту."), os._exit(0)))
        safety.daemon = True
        safety.start()

        try:
            self._save_position()
            self._hotkey.stop()
            self._voice_input.stop_wake_word()
            self._eye_care_timer.stop()
            self._watch_timer.stop()
            self._stream_timer.stop()
            self._local_timers_poll.stop()
            self._idle_timer.stop()
            self._notes_ping_timer.stop()
            self._delayed_timer.stop()
            self._bubble_hide_timer.stop()
            self._stop_tg_chat_mode(show_prompt=False)
            # Сразу отменяем текущий запрос в DeepSeek, чтобы он не держал выход
            self.worker.cancel_current()
            print("[Exit] 1/4 Таймеры и модули остановлены — OK")
        except Exception as e:
            print(f"[Exit] 1/4 Ошибка при остановке таймеров: {e}")

        for win in (self._guide_window, self._settings_window):
            if win:
                try:
                    win.hide()
                except Exception:
                    pass

        # Прощальная фраза в её стиле + плавное опускание всех окон
        emo, bye_text = random.choice(_GOODBYE_PHRASES)
        try:
            if not self._hidden_by_hotkey:
                self.set_emotion(emo)
                self._set_bot_text(bye_text)
                if emo == "love":
                    self.show_heart()
            self.worker.speak_local(bye_text, emo, cached=True)
            print(f"[Exit] 2/4 Прощание [{emo.upper()}]: {bye_text} — OK")
        except Exception as e:
            print(f"[Exit] 2/4 Ошибка прощания: {e}")

        self._exit_anims: list[QPropertyAnimation] = []
        self._waiting_farewell_finish = True
        self._farewell_slide_started = False
        self.continue_bar.hide()
        if hasattr(self, '_attach_badge') and self._attach_badge:
            self._attach_badge.hide()
        # Панель ввода + SoundCloud быстро и плавно растворяется сразу (не тянется вниз за Аурой!)
        if hasattr(self, "_chat_panel") and self._chat_panel.isVisible():
            self._chat_anim_group.stop()
            self._chat_dock_anim.stop()
            fade_chat = QPropertyAnimation(self._chat_panel, b"windowOpacity", self)
            fade_chat.setDuration(180)
            fade_chat.setStartValue(self._chat_panel.windowOpacity())
            fade_chat.setEndValue(0.0)
            fade_chat.setEasingCurve(QEasingCurve.Type.OutQuad)
            fade_chat.finished.connect(self._chat_panel.hide)
            self._exit_anims.append(fade_chat)
            fade_chat.start()
        if self._sakura_overlay:
            self._sakura_overlay.stop_spawning()
        for gw in self._game_windows.values():
            try:
                gw.hide()
            except Exception:
                pass
        # Ждём полного допечатывания прощальной фразы (_on_dialogue_typing_finished);
        # если окно скрыто или уже допечатано — сработает страховочный таймер
        if self._hidden_by_hotkey or not (self._vn_box and self._vn_box.is_typing()):
            self._farewell_slide_started = True
            QTimer.singleShot(750, self._start_exit_slide)
            QTimer.singleShot(1500, self._finalize_quit)
        else:
            QTimer.singleShot(5200, lambda: (not self._farewell_slide_started) and self._on_dialogue_typing_finished())

    def _start_exit_slide(self) -> None:
        try:
            self._animate_widget_slide_down(self, duration=700, offset_y=85)
            self._animate_widget_slide_down(self._long_panel, duration=650, offset_y=85)
        except Exception as e:
            print(f"[Exit] Ошибка анимации ухода: {e}")

    def _kill_leftover_children(self) -> None:
        """Завершает все оставшиеся дочерние процессы (Patchright/Node, Chromium, mpv, ffplay), чтобы терминал не зависал."""
        try:
            import psutil
            me = psutil.Process(os.getpid())
            children = me.children(recursive=True)
            if not children:
                return
            for ch in children:
                try:
                    ch.terminate()
                except Exception:
                    pass
            _gone, alive = psutil.wait_procs(children, timeout=0.35)
            for ch in alive:
                try:
                    ch.kill()
                except Exception:
                    pass
        except Exception:
            pass

    def _finalize_quit(self) -> None:
        print("[Exit] 3/4 Закрываю окна, браузер и озвучку...")
        for w in (self._long_panel, self._chat_panel, self._vn_box, self):
            try:
                w.hide()
            except Exception:
                pass
        try:
            self.worker.stop()
            finished = self.worker.wait(1400)
            print(f"[Exit] 3/4 Воркер остановлен ({'OK' if finished else 'таймаут, завершаю принудительно'}).")
        except Exception as e:
            print(f"[Exit] 3/4 Ошибка остановки воркера: {e}")
        try:
            from modules.dev_copilot import stop_all_tunnels
            from modules.whisper_handsfree import handsfree_call
            from modules.tg_remote_bot import tg_remote_bot
            stop_all_tunnels()
            handsfree_call.stop()
            tg_remote_bot.stop()
        except Exception:
            pass
        if self._jarvis_hud:
            self._jarvis_hud.stop()
        stop_voxra_background()
        if getattr(self, '_single_instance_server', None):
            try:
                self._single_instance_server.close()
            except Exception:
                pass
        self._kill_leftover_children()
        print("[Exit] 4/4 Завершено — OK", flush=True)
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)

    def _sync_attached_windows(self) -> None:
        self._reposition_chat_panel()
        if self._long_panel.isVisible():
            self._long_panel.follow_anchor(self)
        if self.continue_bar.isVisible():
            self._reposition_continue_bar()
        if hasattr(self, '_attach_badge') and self._attach_badge.isVisible():
            self._reposition_attach_badge()
        if self._sakura_overlay and self._sakura_overlay.isVisible():
            self._sakura_overlay.sync_to_anchor()
        if self._jarvis_hud and self._jarvis_hud.isVisible():
            self._jarvis_hud.follow_anchor()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if hasattr(self, "_chat_panel"):
            self._sync_attached_windows()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._show_chat_input()
            if QApplication.platformName().lower().startswith("wayland"):
                wh = self.windowHandle()
                if wh is not None and wh.startSystemMove():
                    event.accept()
                    return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            self._sync_attached_windows()
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_pos is not None:
            self._drag_pos = None
            self._save_position()
            if self._sakura_overlay and self._sakura_overlay.isVisible():
                self._sakura_overlay.sync_to_anchor()

    # --- Контекстное меню ---

    def _add_radio_submenu(self, parent: QMenu, title: str, options: list[tuple[object, str]], current, callback) -> QMenu:
        sub = QMenu(title, parent)
        sub.setStyleSheet(_MENU_STYLE)
        group = QActionGroup(self)
        group.setExclusive(True)
        for val, label in options:
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(val == current)
            act.triggered.connect(lambda checked, v=val: callback(v))
            group.addAction(act)
            sub.addAction(act)
        parent.addMenu(sub)
        return sub

    def _switch_api_model_slot_from_menu(self, slot_num: int) -> None:
        from modules.api_llm import set_active_api_model_slot
        chosen = set_active_api_model_slot(slot_num)
        if chosen:
            self.set_emotion("wink")
            self._set_bot_text(f"Переключилась на модель: {chosen}")

    def contextMenuEvent(self, event) -> None:
        from modules.api_llm import get_api_model_slots
        cfg_api = load_custom_api_config()
        show_api_models = (get_base_module() == "api_llm") and bool(cfg_api.llm_rmb_switcher)
        api_slots = get_api_model_slots() if show_api_models else []
        active_model_name = (cfg_api.llm_model or "").strip()

        use_custom_gui = bool(load_settings().get("custom_context_menu", True))
        if use_custom_gui:
            cm = ThemedContextMenu(theme=self._chat_style, parent=None)
            self._active_ctx_menu = cm
            cm.add_header(f"✦ {get_assistant_name()}")
            cm.add_item("Показать сердечко ♡", self._on_menu_heart)

            if is_module_enabled("wedding") and not is_married():
                cm.add_item("Сделать предложение 💍", self._on_propose_marriage)

            if self._chat_mode_active:
                cm.add_item(
                    f"Остановить общение («{self._chat_mode_target}»)",
                    lambda: self._stop_tg_chat_mode(show_prompt=False),
                )

            if api_slots:
                cm.add_separator()
                cm.add_header("Модель ИИ (API)")
                for s_num, m_name in api_slots:
                    is_act = (s_num == cfg_api.llm_active_slot) or (m_name == active_model_name)
                    cm.add_item(
                        m_name,
                        lambda sn=s_num: self._switch_api_model_slot_from_menu(sn),
                        active=is_act,
                    )

            cm.add_separator()
            cm.add_item("Настройки…", self.open_settings_window)
            cm.add_item("Инструкция", self.open_guide_window)
            cm.add_separator()
            cm.add_item("Выход", self._on_quit, danger=True)
            cm.popup_at(event.globalPos())
            return

        menu = QMenu(self)
        menu.setStyleSheet(_MENU_STYLE)

        heart_action = QAction("Показать сердечко", self)
        heart_action.triggered.connect(self._on_menu_heart)
        menu.addAction(heart_action)

        if is_module_enabled("wedding") and not is_married():
            propose_action = QAction("Сделать предложение 💍", self)
            propose_action.triggered.connect(self._on_propose_marriage)
            menu.addAction(propose_action)

        if self._chat_mode_active:
            stop_chat_action = QAction(f"Остановить общение («{self._chat_mode_target}»)", self)
            stop_chat_action.triggered.connect(lambda: self._stop_tg_chat_mode(show_prompt=False))
            menu.addAction(stop_chat_action)

        if api_slots:
            menu.addSeparator()
            m_sub = QMenu("Модель ИИ", menu)
            m_sub.setStyleSheet(_MENU_STYLE)
            m_grp = QActionGroup(self)
            m_grp.setExclusive(True)
            for s_num, m_name in api_slots:
                act = QAction(m_name, self)
                act.setCheckable(True)
                act.setChecked((s_num == cfg_api.llm_active_slot) or (m_name == active_model_name))
                act.triggered.connect(lambda _c, sn=s_num: self._switch_api_model_slot_from_menu(sn))
                m_grp.addAction(act)
                m_sub.addAction(act)
            menu.addMenu(m_sub)

        menu.addSeparator()

        settings_act = QAction("Настройки…", self)
        settings_act.triggered.connect(self.open_settings_window)
        menu.addAction(settings_act)

        guide_act = QAction("Инструкция", self)
        guide_act.triggered.connect(self.open_guide_window)
        menu.addAction(guide_act)

        menu.addSeparator()

        quit_act = QAction("Выход", self)
        quit_act.triggered.connect(self._on_quit)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    def closeEvent(self, event) -> None:
        event.accept()
        self._on_quit()
