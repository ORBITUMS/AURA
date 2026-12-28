"""[Модуль] Координатная сетка и управление мышью/клавиатурой (Windows, X11, Wayland/ydotool)."""

import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen

MODULE_META = {
    "id": "screen_control",
    "title": "Управление мышью по экрану",
    "description": "Координатная сетка поверх экрана, клики мышкой, ввод текста и самопроверка результата.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Управление мышью по экрану",
    "guide_body": (
        "Помощница может наложить координатную сетку A1..L8 на экран, кликнуть по нужной кнопке, "
        "ввести текст или нажать горячую клавишу, а затем сама проверить результат скриншотом. "
        "На Wayland используется ydotool, на X11 и Windows — pyautogui."
    ),
}

GRID_COLS = "ABCDEFGHIJKL"  # 12 колонок (A..L)
GRID_ROWS = 8               # 8 строк (1..8)

_RE_CELL = re.compile(r"^\s*([A-La-l])\s*([1-8])\s*$")
_RE_XY = re.compile(r"^\s*(\d{1,4})\s*[,;:\s]\s*(\d{1,4})\s*$")

_IS_LINUX = sys.platform.startswith("linux")
_IS_WAYLAND = _IS_LINUX and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

_pyautogui = None
_pyautogui_error: str | None = None


def _get_ydotool() -> str | None:
    return shutil.which("ydotool") if _IS_LINUX else None


def _ydotool_click(x: int, y: int, button: str = "left", clicks: int = 1) -> tuple[bool, str]:
    """Кликает через ydotool (работает на Wayland на уровне ядра /dev/uinput)."""
    ydo = _get_ydotool()
    if not ydo:
        return False, "ydotool не установлен."

    mv = subprocess.run(
        [ydo, "mousemove", "--absolute", "-x", str(x), "-y", str(y)],
        capture_output=True,
        text=True,
        timeout=3,
        check=False,
    )
    if mv.returncode != 0:
        mv = subprocess.run(
            [ydo, "mousemove", "-a", str(x), str(y)],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    if mv.returncode != 0:
        err = (mv.stderr or mv.stdout or "").strip()
        return False, f"ydotool не смог сдвинуть курсор ({err or 'проверь службу ydotoold / права на /dev/uinput'})."

    time.sleep(0.08)

    code_new = "0xC1" if button == "right" else "0xC0"
    code_old = "2" if button == "right" else "1"
    for _ in range(max(1, clicks)):
        clk = subprocess.run(
            [ydo, "click", code_new],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if clk.returncode != 0:
            clk = subprocess.run(
                [ydo, "click", code_old],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        if clk.returncode != 0:
            err = (clk.stderr or clk.stdout or "").strip()
            return False, f"ydotool ошибка клика: {err}"
        if clicks > 1:
            time.sleep(0.08)

    return True, "OK"


def _get_pyautogui():
    """Ленивый импорт pyautogui: не роняет приложение при запуске из-за Xlib/Wayland."""
    global _pyautogui, _pyautogui_error
    if _pyautogui is not None:
        return _pyautogui, None
    if _IS_LINUX:
        xhost = shutil.which("xhost")
        if xhost:
            try:
                subprocess.run(
                    [xhost, "+local:"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                    check=False,
                )
            except Exception:
                pass
    try:
        import pyautogui as pg
        pg.FAILSAFE = True
        pg.PAUSE = 0.08
        _pyautogui = pg
        _pyautogui_error = None
        return _pyautogui, None
    except ImportError:
        _pyautogui_error = "Библиотека pyautogui не установлена (pip install pyautogui)."
        return None, _pyautogui_error
    except Exception as e:
        err_text = str(e)
        if "DisplayConnectionError" in type(e).__name__ or "Authorization required" in err_text:
            _pyautogui_error = (
                "Нет доступа к X11-дисплею для pyautogui. Выполни в терминале: xhost +local:"
            )
        else:
            _pyautogui_error = f"Не удалось инициализировать pyautogui: {e}"
        print(f"[ScreenControl] {_pyautogui_error}")
        return None, _pyautogui_error


def is_mouse_available() -> bool:
    if _get_ydotool():
        return True
    try:
        return importlib.util.find_spec("pyautogui") is not None
    except Exception:
        return False


class ScreenController:
    def __init__(self):
        self._last_geo: tuple[int, int, int, int] | None = None

    def set_monitor_geometry(self, x: int, y: int, width: int, height: int) -> None:
        self._last_geo = (int(x), int(y), max(1, int(width)), max(1, int(height)))

    def draw_grid_on_image(self, src_path: Path) -> Path | None:
        """Рисует координатную сетку A1..L8 поверх скриншота и сохраняет во временный JPG."""
        img = QImage(str(src_path))
        if img.isNull():
            print("[ScreenControl] Не удалось загрузить скриншот для сетки.")
            return None

        w, h = img.width(), img.height()
        cols = len(GRID_COLS)
        rows = GRID_ROWS
        cell_w = w / cols
        cell_h = h / rows

        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        line_pen = QPen(QColor(255, 60, 60, 150), max(1, w // 900))
        painter.setPen(line_pen)

        for c in range(1, cols):
            x = int(round(c * cell_w))
            painter.drawLine(x, 0, x, h)
        for r in range(1, rows):
            y = int(round(r * cell_h))
            painter.drawLine(0, y, w, y)

        font_size = max(11, int(min(cell_w, cell_h) * 0.22))
        font = QFont("Sans Serif", font_size, QFont.Weight.Bold)
        painter.setFont(font)

        for r in range(rows):
            for c in range(cols):
                label = f"{GRID_COLS[c]}{r + 1}"
                cx = c * cell_w + cell_w / 2.0
                cy = r * cell_h + cell_h / 2.0

                badge_w = max(30.0, font_size * 2.4)
                badge_h = max(20.0, font_size * 1.55)
                rect = QRectF(cx - badge_w / 2.0, cy - badge_h / 2.0, badge_w, badge_h)

                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(20, 20, 24, 165))
                painter.drawRoundedRect(rect, 5, 5)

                painter.setPen(QColor(255, 240, 120, 240))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        painter.end()

        out_path = Path(tempfile.gettempdir()) / "aura_screen_grid.jpg"
        if img.save(str(out_path), "JPG", 88):
            return out_path
        return None

    def _resolve_target(self, target: str, pg=None) -> tuple[int, int] | None:
        if self._last_geo:
            gx, gy, gw, gh = self._last_geo
        elif pg is not None:
            sw, sh = pg.size()
            gx, gy, gw, gh = 0, 0, int(sw), int(sh)
        else:
            gx, gy, gw, gh = 0, 0, 1920, 1080

        m_cell = _RE_CELL.match(target)
        if m_cell:
            col = GRID_COLS.index(m_cell.group(1).upper())
            row = int(m_cell.group(2)) - 1
            x = int(gx + (col + 0.5) * (gw / len(GRID_COLS)))
            y = int(gy + (row + 0.5) * (gh / GRID_ROWS))
            return x, y

        m_xy = _RE_XY.match(target)
        if m_xy:
            rx, ry = int(m_xy.group(1)), int(m_xy.group(2))
            if rx <= 1000 and ry <= 1000 and (gw > 1000 or gh > 1000):
                x = int(gx + (rx / 1000.0) * gw)
                y = int(gy + (ry / 1000.0) * gh)
            else:
                x, y = gx + rx, gy + ry
            return x, y

        return None

    def click(self, target: str, button: str = "left", clicks: int = 1) -> tuple[bool, str]:
        kind = "Двойной клик" if clicks == 2 else ("Правый клик" if button == "right" else "Клик")

        if _IS_WAYLAND:
            coords = self._resolve_target(target)
            if not coords:
                return False, f"Неверные координаты «{target}». Укажи ячейку сетки A1..L8."
            x, y = coords
            if _get_ydotool():
                ok, err = _ydotool_click(x, y, button=button, clicks=clicks)
                if ok:
                    print(f"[ScreenControl/ydotool] {kind} -> {target.upper()} ({x}, {y})")
                    return True, f"{kind} по {target.upper()} ({x}, {y})."
                print(f"[ScreenControl/ydotool] {err}")
                return False, (
                    f"Сессия Wayland: {err} "
                    "Чтобы клики работали на Wayland, запусти ydotoold с правами на /dev/uinput "
                    "или войди в Ubuntu в сессию X11 (Ubuntu on Xorg)."
                )
            return False, (
                "На Ubuntu Wayland система блокирует виртуальные клики pyautogui в браузере и окнах. "
                "Установи ydotool (`sudo apt install ydotool`) либо переключись на X11 (Ubuntu on Xorg) при входе в систему."
            )

        pg, err = _get_pyautogui()
        if not pg:
            return False, err or "pyautogui недоступен."
        coords = self._resolve_target(target, pg)
        if not coords:
            return False, f"Неверные координаты «{target}». Укажи ячейку сетки A1..L8."
        x, y = coords
        try:
            pg.moveTo(x, y, duration=0.18)
            pg.click(x=x, y=y, clicks=clicks, button=button)
            print(f"[ScreenControl] {kind} -> {target.upper()} ({x}, {y})")
            return True, f"{kind} по {target.upper()} ({x}, {y})."
        except Exception as e:
            return False, f"Ошибка клика: {e}"

    def type_text(self, text: str) -> tuple[bool, str]:
        clean = text.strip()
        if not clean:
            return False, "Не указан текст для ввода."

        if _IS_WAYLAND and _get_ydotool():
            res = subprocess.run(
                [_get_ydotool(), "type", clean],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if res.returncode == 0:
                return True, f"Напечатала текст: «{clean[:40]}»."

        pg, err = _get_pyautogui()
        if not pg:
            return False, err or "pyautogui недоступен."
        try:
            if all(ord(ch) < 128 for ch in clean):
                pg.write(clean, interval=0.02)
            else:
                try:
                    import pyperclip
                    pyperclip.copy(clean)
                    time.sleep(0.05)
                    pg.hotkey("ctrl", "v")
                except Exception:
                    pg.write(clean, interval=0.02)
            print(f"[ScreenControl] Введён текст ({len(clean)} симв.)")
            return True, f"Напечатала текст: «{clean[:40]}»."
        except Exception as e:
            return False, f"Ошибка ввода текста: {e}"

    def press_key(self, combo: str) -> tuple[bool, str]:
        pg, err = _get_pyautogui()
        if not pg:
            return False, err or "pyautogui недоступен."
        keys = [k.strip().lower() for k in combo.split("+") if k.strip()]
        if not keys:
            return False, "Не указана клавиша."
        try:
            if len(keys) == 1:
                pg.press(keys[0])
            else:
                pg.hotkey(*keys)
            print(f"[ScreenControl] Клавиша: {'+'.join(keys)}")
            return True, f"Нажала {'+'.join(keys)}."
        except Exception as e:
            return False, f"Ошибка нажатия клавиши: {e}"
