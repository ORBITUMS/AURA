"""[Расширенный модуль] Полноэкранный Пинг-Понг 90-х с Аурой прямо поверх рабочего стола и других приложений."""

import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from core.module_manager import get_assistant_name
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "game_pingpong",
    "title": "Пинг-Понг с Аурой (на весь экран)",
    "description": "Полноэкранный Пинг-Понг прямо поверх рабочего стола: края монитора — границы поля, опциональный блюр фона.",
    "category": "paid",
    "default_enabled": False,
    "is_stub": False,
    "guide_title": "Пинг-Понг с Аурой",
    "guide_body": (
        "Запускается прозрачно на весь экран прямо поверх рабочего стола и открытых окон — границами поля служат края монитора! "
        "Управляй левой ракеткой мышкой или клавишами W/S (↑/↓). Нажми Esc для выхода. "
        "В Настройки → Модули можно включить размытие фона во время игры."
    ),
}


def is_pingpong_blur_enabled() -> bool:
    return bool(load_settings().get("pingpong_blur_bg", False))


def set_pingpong_blur_enabled(enabled: bool) -> None:
    update_settings(pingpong_blur_bg=bool(enabled))


def _is_pixmap_blank(pix: QPixmap) -> bool:
    if pix.isNull() or pix.width() < 20 or pix.height() < 20:
        return True
    img = pix.toImage()
    w, h = img.width(), img.height()
    for fx in (0.2, 0.5, 0.8):
        for fy in (0.2, 0.5, 0.8):
            c = img.pixelColor(int(w * fx), int(h * fy))
            if c.red() > 8 or c.green() > 8 or c.blue() > 8:
                return False
    return True


def _capture_blurred_desktop(screen) -> QPixmap | None:
    """Аккуратно захватывает и размывает рабочий стол (с защитой от чёрного экрана на Linux/Wayland)."""
    if screen is None:
        return None
    raw = QPixmap()
    try:
        raw = screen.grabWindow(0)
    except Exception:
        pass

    if sys.platform.startswith("linux") and _is_pixmap_blank(raw):
        tmp_png = Path(tempfile.gettempdir()) / "aura_pp_bg.png"
        tmp_png.unlink(missing_ok=True)
        for cmd in (
            ("gnome-screenshot", "-f", str(tmp_png)),
            ("spectacle", "-b", "-n", "-o", str(tmp_png)),
            ("grim", str(tmp_png)),
        ):
            if shutil.which(cmd[0]):
                subprocess.run(list(cmd), check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                break
        if tmp_png.is_file():
            raw = QPixmap(str(tmp_png))
            tmp_png.unlink(missing_ok=True)

    if _is_pixmap_blank(raw):
        return None
    w, h = raw.width(), raw.height()
    small = raw.scaled(
        max(40, w // 20),
        max(40, h // 20),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return small.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


class PingPongOverlayWindow(QWidget):
    """Полноэкранный прозрачный оверлей Пинг-Понга поверх рабочего стола и всех приложений."""

    def __init__(self, parent=None, on_finish=None):
        super().__init__(parent)
        self._on_finish = on_finish
        self._blurred_bg: QPixmap | None = None
        self._blur_requested = is_pingpong_blur_enabled()

        self.setWindowTitle(f"Пинг-Понг с {get_assistant_name()} ♡")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)

        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            if self._blur_requested:
                self._blurred_bg = _capture_blurred_desktop(screen)
            self.setGeometry(geo)
        else:
            self.resize(1280, 720)

        self.player_score = 0
        self.aura_score = 0
        self.paddle_h = 130.0
        self.paddle_w = 16.0
        self.player_y = self.height() / 2.0 - self.paddle_h / 2.0
        self.aura_y = self.height() / 2.0 - self.paddle_h / 2.0
        self.ball_x = self.width() / 2.0
        self.ball_y = self.height() / 2.0
        self.ball_vx = 9.5
        self.ball_vy = 5.2
        self.ball_r = 12.0
        self.trail: list[tuple[float, float]] = []
        self.running = True
        self.winner = ""
        self._keys: set[int] = set()

        self._build_hud()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def _build_hud(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        top_row = QHBoxLayout()
        top_row.addStretch(1)

        btn_css = """
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5498, stop:1 #FF85B8);
                color: #FFFFFF;
                border: 1.5px solid rgba(255, 232, 244, 210);
                border-radius: 12px;
                padding: 7px 16px;
                font-size: 13px;
                font-weight: 700;
            }
            QPushButton:hover { background: #FF6FA8; }
        """
        sec_css = """
            QPushButton {
                background-color: rgba(34, 24, 38, 215);
                color: #FFD1E6;
                border: 1.5px solid rgba(255, 174, 212, 160);
                border-radius: 12px;
                padding: 7px 16px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #FF5498; color: #FFFFFF; }
        """

        restart_btn = QPushButton("Новая партия")
        restart_btn.setStyleSheet(btn_css)
        restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        restart_btn.clicked.connect(self.reset_match)
        top_row.addWidget(restart_btn)

        exit_btn = QPushButton("Выход (Esc)")
        exit_btn.setStyleSheet(sec_css)
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.close)
        top_row.addWidget(exit_btn)

        top_row.addStretch(1)
        root.addLayout(top_row)
        root.addStretch(1)

    def reset_match(self) -> None:
        self.player_score = 0
        self.aura_score = 0
        self.winner = ""
        self.running = True
        self.trail.clear()
        self._reset_ball(direction=random.choice((-1, 1)))
        self.update()

    def _reset_ball(self, direction: int = 1) -> None:
        self.ball_x = self.width() / 2.0
        self.ball_y = self.height() / 2.0
        self.ball_vx = 9.5 * direction
        self.ball_vy = random.uniform(-6.0, 6.0)
        if abs(self.ball_vy) < 2.5:
            self.ball_vy = 3.5 if self.ball_vy >= 0 else -3.5
        self.trail.clear()

    def mouseMoveEvent(self, event) -> None:
        y = float(event.position().y()) - self.paddle_h / 2.0
        self.player_y = max(4.0, min(self.height() - self.paddle_h - 4.0, y))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        self._keys.add(event.key())
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        self._keys.discard(event.key())
        super().keyReleaseEvent(event)

    def _step(self) -> None:
        if not self.running or not self.isVisible():
            return
        w, h = float(self.width()), float(self.height())

        if Qt.Key.Key_W in self._keys or Qt.Key.Key_Up in self._keys:
            self.player_y = max(4.0, self.player_y - 11.0)
        if Qt.Key.Key_S in self._keys or Qt.Key.Key_Down in self._keys:
            self.player_y = min(h - self.paddle_h - 4.0, self.player_y + 11.0)

        aura_center = self.aura_y + self.paddle_h / 2.0
        target_y = self.ball_y if self.ball_vx > 0 else h / 2.0
        diff = target_y - aura_center
        max_ai = 8.4
        self.aura_y += max(-max_ai, min(max_ai, diff * 0.14))
        self.aura_y = max(4.0, min(h - self.paddle_h - 4.0, self.aura_y))

        self.ball_x += self.ball_vx
        self.ball_y += self.ball_vy
        self.trail.append((self.ball_x, self.ball_y))
        if len(self.trail) > 10:
            self.trail = self.trail[-10:]

        if self.ball_y - self.ball_r <= 2.0:
            self.ball_y = 2.0 + self.ball_r
            self.ball_vy = abs(self.ball_vy)
        elif self.ball_y + self.ball_r >= h - 2.0:
            self.ball_y = h - 2.0 - self.ball_r
            self.ball_vy = -abs(self.ball_vy)

        px = 14.0
        if (
            self.ball_vx < 0
            and px <= self.ball_x - self.ball_r <= px + self.paddle_w + 8.0
            and self.player_y - 8.0 <= self.ball_y <= self.player_y + self.paddle_h + 8.0
        ):
            rel = ((self.ball_y - self.player_y) / self.paddle_h) - 0.5
            self.ball_vx = min(18.0, abs(self.ball_vx) * 1.06)
            self.ball_vy = rel * 15.0

        ax = w - 14.0 - self.paddle_w
        if (
            self.ball_vx > 0
            and ax - 8.0 <= self.ball_x + self.ball_r <= ax + self.paddle_w
            and self.aura_y - 8.0 <= self.ball_y <= self.aura_y + self.paddle_h + 8.0
        ):
            rel = ((self.ball_y - self.aura_y) / self.paddle_h) - 0.5
            self.ball_vx = -min(18.0, abs(self.ball_vx) * 1.06)
            self.ball_vy = rel * 15.0

        if self.ball_x < -16.0:
            self.aura_score += 1
            self._check_win(-1)
        elif self.ball_x > w + 16.0:
            self.player_score += 1
            self._check_win(1)

        self.update()

    def _check_win(self, next_dir: int) -> None:
        if self.player_score >= 7:
            self.running = False
            self.winner = "Ты победил! ♡"
            if self._on_finish:
                self._on_finish(f"Пинг-Понг ({self.player_score}:{self.aura_score}) — {self.winner}")
        elif self.aura_score >= 7:
            self.running = False
            self.winner = f"{get_assistant_name()} победила! Хи-хи ♡"
            if self._on_finish:
                self._on_finish(f"Пинг-Понг ({self.player_score}:{self.aura_score}) — {self.winner}")
        else:
            self._reset_ball(direction=next_dir)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        # Прозрачный фон поверх живого рабочего стола (или аккуратный блюр, если включён)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        if self._blur_requested and self._blurred_bg is not None and not self._blurred_bg.isNull():
            p.drawPixmap(0, 0, self._blurred_bg)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.fillRect(self.rect(), QColor(20, 14, 26, 110))
        elif self._blur_requested:
            p.fillRect(self.rect(), QColor(18, 12, 24, 95))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        else:
            # alpha=1 -> полностью прозрачно для глаза, но ловит движения мыши по всему экрану!
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        # Тонкая неоновая розовая рамка по краям монитора
        p.setPen(QPen(QColor(255, 142, 192, 165), 3.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(1.5, 1.5, w - 3.0, h - 3.0))

        # Центральная пунктирная линия
        p.setPen(QPen(QColor(255, 174, 212, 115), 3.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(w / 2.0, 72.0), QPointF(w / 2.0, h - 18.0))

        # Счёт сверху с мягкой подложкой (чтобы читался на любом светлом/тёмном рабочем столе)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 14, 28, 145))
        p.drawRoundedRect(QRectF(w / 2.0 - 96, 62, 192, 54), 14, 14)

        p.setPen(QColor(255, 240, 248, 245))
        p.setFont(QFont("JetBrains Mono", 30, QFont.Weight.Bold))
        p.drawText(QRectF(w / 2.0 - 90, 64, 72, 50), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(self.player_score))
        p.drawText(QRectF(w / 2.0 - 14, 64, 28, 50), Qt.AlignmentFlag.AlignCenter, ":")
        p.drawText(QRectF(w / 2.0 + 18, 64, 72, 50), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(self.aura_score))

        # Ракетка игрока (слева)
        p.setPen(QPen(QColor(30, 20, 40, 180), 1.5))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(14.0, self.player_y, self.paddle_w, self.paddle_h), 8, 8)

        # Ракетка Ауры (справа, розовый градиент)
        ag = QLinearGradient(w - 30.0, self.aura_y, w - 14.0, self.aura_y + self.paddle_h)
        ag.setColorAt(0.0, QColor("#FF5498"))
        ag.setColorAt(1.0, QColor("#FF9ECD"))
        p.setBrush(ag)
        p.drawRoundedRect(QRectF(w - 14.0 - self.paddle_w, self.aura_y, self.paddle_w, self.paddle_h), 8, 8)

        # Шлейф мяча
        p.setPen(Qt.PenStyle.NoPen)
        for i, (tx, ty) in enumerate(self.trail):
            frac = (i + 1) / max(1, len(self.trail))
            p.setBrush(QColor(255, 130, 190, int(125 * frac)))
            r = self.ball_r * (0.35 + 0.55 * frac)
            p.drawEllipse(QPointF(tx, ty), r, r)

        # Мяч + свечение
        glow = QRadialGradient(QPointF(self.ball_x, self.ball_y), 26.0)
        glow.setColorAt(0.0, QColor(255, 210, 236, 220))
        glow.setColorAt(1.0, QColor(255, 100, 165, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(self.ball_x, self.ball_y), 26.0, 26.0)
        p.setPen(QPen(QColor(40, 20, 45, 160), 1.2))
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(self.ball_x, self.ball_y), self.ball_r, self.ball_r)

        if self.winner:
            p.setPen(QPen(QColor("#FF85B6"), 2.0))
            p.setBrush(QColor(28, 18, 34, 220))
            box = QRectF(w / 2.0 - 260, h / 2.0 - 50, 520, 100)
            p.drawRoundedRect(box, 18, 18)
            p.setPen(QColor("#FFE4F0"))
            p.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.winner)

        p.end()
