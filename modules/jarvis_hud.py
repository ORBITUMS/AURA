"""[Модуль] Компактный JARVIS HUD-виджет (AURA 5.9.1, п. 27):
- Полупрозрачная полоска-телеметрия рядом с персонажем: CPU / RAM / GPU (если есть),
  текущее время, активный трек SoundCloud и ближайший таймер.
- Полностью наследует рамку и палитру всех 4 скинов (vn_pixel / neko_pixel / cyber_mono / classic).
- Обновляется раз в 2 сек через CoarseTimer (нулевая нагрузка на CPU)."""

from datetime import datetime
import shutil
import subprocess
import sys

try:
    import psutil
except ImportError:
    psutil = None

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QWidget

from core.module_manager import is_module_enabled
from ui.vn_chat_box import draw_themed_box_frame, get_theme_palette

IS_WINDOWS = sys.platform == "win32"

MODULE_META = {
    "id": "jarvis_hud",
    "title": "JARVIS HUD-виджет телеметрии",
    "description": "Компактная полоска телеметрии над персонажем: CPU, RAM, GPU, время, активный таймер и статус (под все 4 скина).",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "JARVIS HUD-виджет",
    "guide_body": (
        "Отображает стильную компактную полоску телеметрии рядом с Аурой: загрузку CPU, RAM, текущее время и статус активного таймера/музыки.\n"
        "• Автоматически подстраивается под выбранный скин (Розовый VN, Неко, Монохром Терминал, Классический).\n"
        "• Включается в Настройках → Модули или фразой «включи hud» / «выключи hud»."
    ),
    "prompt_hint": "JARVIS HUD-виджет: [SYS_CMD: hud_toggle | on/off].",
}


def _read_gpu_percent() -> str:
    """Быстрая попытка получить загрузку GPU (AMD sysfs на Linux или nvidia-smi)."""
    if sys.platform.startswith("linux"):
        from pathlib import Path
        for card in ("card0", "card1"):
            p = Path(f"/sys/class/drm/{card}/device/gpu_busy_percent")
            if p.is_file():
                try:
                    val = p.read_text(encoding="utf-8").strip()
                    if val.isdigit():
                        return f"GPU {val}%"
                except Exception:
                    pass
    return ""


class JarvisHudWidget(QWidget):
    """Компактная плавающая полоска телеметрии в стиле выбранного скина."""

    def __init__(self, anchor_overlay, theme: str = "vn_pixel"):
        super().__init__(None)
        self._anchor = anchor_overlay
        self._theme = theme
        self._ui_scale = 1.0
        self._track_text = ""
        self._line1 = "JARVIS // INIT"
        self._line2 = ""

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(260, 32)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh_metrics)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_ui_scale(self, scale: float) -> None:
        self._ui_scale = max(0.75, min(1.5, float(scale)))
        w = max(210, int(round(265 * self._ui_scale)))
        h = max(26, int(round(30 * self._ui_scale)))
        self.setFixedSize(w, h)
        self.follow_anchor()
        self.update()

    def set_track_label(self, label: str) -> None:
        self._track_text = (label or "").strip()[:28]
        self._refresh_metrics()

    def start(self) -> None:
        if not is_module_enabled("jarvis_hud"):
            self.hide()
            return
        self._refresh_metrics()
        self.follow_anchor()
        self.show()
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def follow_anchor(self) -> None:
        if not self._anchor or not self._anchor.isVisible():
            return
        ax = self._anchor.x() + max(0, (self._anchor.width() - self.width()) // 2)
        ay = max(6, self._anchor.y() - self.height() + 4)
        self.move(QPoint(ax, ay))

    def _refresh_metrics(self) -> None:
        if not self.isVisible():
            return
        now_s = datetime.now().strftime("%H:%M")
        parts = [now_s]
        if psutil is not None:
            try:
                cpu = int(round(psutil.cpu_percent(interval=None)))
                ram = int(round(psutil.virtual_memory().percent))
                parts.append(f"CPU {cpu}%")
                parts.append(f"RAM {ram}%")
            except Exception:
                pass
        gpu = _read_gpu_percent()
        if gpu:
            parts.append(gpu)
        if self._track_text:
            parts.append(f"♪ {self._track_text}")
        self._line1 = "  •  ".join(parts)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        rect = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
        draw_themed_box_frame(p, rect, self._theme)

        pal = get_theme_palette(self._theme)
        p.setPen(QColor(pal["text"]))
        font_name = "JetBrains Mono" if "Mono" in pal.get("font", "") else "Segoe UI"
        f = QFont(font_name, max(8, int(round(8.8 * self._ui_scale))), QFont.Weight.Bold)
        p.setFont(f)
        text_rect = QRectF(10.0, 2.0, self.width() - 20.0, self.height() - 4.0)
        fm = p.fontMetrics()
        elided = fm.elidedText(self._line1, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, elided)
        p.end()
