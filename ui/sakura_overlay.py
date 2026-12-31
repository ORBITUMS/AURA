"""Прозрачный некликабельный оверлей лепестков сакуры AURA 6.0 на все мониторы."""

import math
import random
import sys

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PyQt6.QtWidgets import QApplication, QWidget

from core.settings import load_settings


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
        spread_f = self._spread / 50.0
        start_x = local_x + random.uniform(10.0, max(18.0, vn_w - 10.0))
        start_y = local_y - 2.0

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
        wind_norm = self._wind_speed / 100.0
        wind_k = self._wind_speed / 35.0
        spread_f = self._spread / 50.0

        self._wind_phase += 0.032 + 0.02 * wind_k
        dir_change_prob = 0.0014 + 0.0031 * ((1.0 - wind_norm) ** 1.6)
        if random.random() < dir_change_prob:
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
