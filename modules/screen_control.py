"""[Модуль] Высокоточное управление мышью и клавиатурой по экрану (AURA 5.9.1):
- Сетка 16x10 (A1..P10) с поддержкой 9 подзон внутри каждой ячейки (например E4.1..E4.9 или E4:tr, E4:bl).
- Поддержка точных нормализованных координат 0..1000 (например «512, 340») и процентов («51.2%, 34.0%»).
- Режим приближения (screen_zoom | E4): вырезает область 3x3 вокруг ячейки и рисует микросетку A1..H6 (~15px точность).
- Поиск и клик по тексту кнопки через OCR (click_text | Скачать) — попадание в точный центр слова.
- Красный маркер последнего клика на следующем скриншоте, чтобы ИИ видел, куда попал, и мог мгновенно поправиться."""

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

try:
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.08
except Exception:
    pyautogui = None

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None

MODULE_META = {
    "id": "screen_control",
    "title": "Управление мышью по экрану (высокая точность)",
    "description": "Сетка 16×10 с подзонами, микро-зум (screen_zoom), клик по тексту кнопки (click_text) и ввод с клавиатуры.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Управление мышью по экрану",
    "guide_body": (
        "Аура умеет точно нажимать на кнопки и печатать текст:\n"
        "• Сетка 16×10 (A1..P10) + 9 подзон внутри ячейки (E4.1..E4.9) или точные координаты 0..1000 (512, 340).\n"
        "• Приближение области (screen_zoom | E4) — увеличивает нужный угол экрана с микросеткой A1..H6 (~15px).\n"
        "• Клик по тексту кнопки (click_text | Скачать) — находит слово через OCR и кликает строго в его центр.\n"
        "• Экстренная остановка: резко уведи курсор в самый угол экрана (PyAutoGUI FailSafe)."
    ),
}

_COLS = "ABCDEFGHIJKLMNOP"  # 16 колонок (A..P)
_ROWS = 10                  # 10 строк (1..10)
_ZOOM_COLS = "ABCDEFGH"     # 8 колонок микро-зума (A..H)
_ZOOM_ROWS = 6              # 6 строк микро-зума (1..6)

# 9 подзон внутри ячейки (как телефонная клавиатура: 1=верх-лево .. 5=центр .. 9=низ-право)
_SUBZONE_OFFSETS: dict[str, tuple[float, float]] = {
    "1": (0.18, 0.18), "tl": (0.18, 0.18), "nw": (0.18, 0.18),
    "2": (0.50, 0.18), "t":  (0.50, 0.18), "n":  (0.50, 0.18),
    "3": (0.82, 0.18), "tr": (0.82, 0.18), "ne": (0.82, 0.18),
    "4": (0.18, 0.50), "l":  (0.18, 0.50), "w":  (0.18, 0.50),
    "5": (0.50, 0.50), "c":  (0.50, 0.50), "":   (0.50, 0.50),
    "6": (0.82, 0.50), "r":  (0.82, 0.50), "e":  (0.82, 0.50),
    "7": (0.18, 0.82), "bl": (0.18, 0.82), "sw": (0.18, 0.82),
    "8": (0.50, 0.82), "b":  (0.50, 0.82), "s":  (0.50, 0.82),
    "9": (0.82, 0.82), "br": (0.82, 0.82), "se": (0.82, 0.82),
}

_RE_CELL = re.compile(r"^([A-Pa-p])\s*(10|[1-9])(?:[.:/_\- ]?(tl|tr|bl|br|nw|ne|sw|se|[1-9tlrbc]))?$", re.IGNORECASE)
_RE_ZOOM_CELL = re.compile(r"^(?:z|zoom)[.:_\- ]*([A-Ha-h])\s*([1-6])$", re.IGNORECASE)
_RE_PCT = re.compile(r"^(\d+(?:[.,]\d+)?)\s*%\s*[,;\s]+\s*(\d+(?:[.,]\d+)?)\s*%$")
_RE_NUM_PAIR = re.compile(r"^(\d+(?:[.,]\d+)?)\s*[,;\s/xX]+\s*(\d+(?:[.,]\d+)?)$")


def is_mouse_available() -> bool:
    return pyautogui is not None


def _load_font(size: int):
    if ImageFont is None:
        return None
    for cand in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ):
        try:
            if Path(cand).is_file():
                return ImageFont.truetype(cand, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default()
    except Exception:
        return None


class ScreenController:
    def __init__(self) -> None:
        self._mon_x = 0
        self._mon_y = 0
        self._mon_w = 1920
        self._mon_h = 1080
        # Активная область микро-зума в нормализованных координатах (nx0, ny0, nx1, ny1)
        self._zoom_norm_box: tuple[float, float, float, float] | None = None
        # Последний клик в нормализованных координатах (nx, ny) для визуальной проверки на следующем скрине
        self._last_click_norm: tuple[float, float] | None = None

    def set_monitor_geometry(self, x: int, y: int, width: int, height: int) -> None:
        self._mon_x = int(x)
        self._mon_y = int(y)
        self._mon_w = max(320, int(width))
        self._mon_h = max(240, int(height))

    def _effective_screen_rect(self) -> tuple[int, int, int, int]:
        """Возвращает (ox, oy, w, h) в логических координатах PyAutoGUI (защита от DPI-рассинхрона)."""
        ox, oy, w, h = self._mon_x, self._mon_y, self._mon_w, self._mon_h
        if pyautogui is not None:
            try:
                pw, ph = pyautogui.size()
                if pw > 0 and ph > 0 and ox == 0 and oy == 0:
                    return 0, 0, int(pw), int(ph)
            except Exception:
                pass
        return ox, oy, w, h

    def _norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        ox, oy, w, h = self._effective_screen_rect()
        nx_c = max(0.002, min(0.998, float(nx)))
        ny_c = max(0.002, min(0.998, float(ny)))
        return int(round(ox + nx_c * w)), int(round(oy + ny_c * h))

    def _draw_last_click_crosshair(self, draw, w: int, h: int) -> None:
        if not self._last_click_norm:
            return
        cx = int(round(self._last_click_norm[0] * w))
        cy = int(round(self._last_click_norm[1] * h))
        r = 16
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 60, 100, 230), width=3)
        draw.line((cx - r - 6, cy, cx + r + 6, cy), fill=(255, 60, 100, 230), width=2)
        draw.line((cx, cy - r - 6, cx, cy + r + 6), fill=(255, 60, 100, 230), width=2)

    def draw_grid_on_image(self, img_path: Path | str) -> Path | None:
        """Рисует контрастную сетку 16×10 (A1..P10) + линейку 0..1000 по краям и маркер прошлого клика."""
        if Image is None or not img_path:
            return Path(img_path) if img_path else None
        src = Path(img_path)
        if not src.is_file():
            return None
        try:
            self._zoom_norm_box = None
            base = Image.open(src).convert("RGBA")
            w, h = base.size
            overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)

            cw = w / len(_COLS)
            ch = h / _ROWS
            font = _load_font(max(13, int(min(cw, ch) * 0.22)))
            small_font = _load_font(max(10, int(min(cw, ch) * 0.14)))

            # Вертикальные и горизонтальные линии сетки + тонкие пунктирные суб-линии
            for c in range(1, len(_COLS)):
                x = int(round(c * cw))
                draw.line((x, 0, x, h), fill=(255, 110, 175, 145), width=2)
            for r in range(1, _ROWS):
                y = int(round(r * ch))
                draw.line((0, y, w, y), fill=(255, 110, 175, 145), width=2)

            # Подписи ячеек A1..P10 в верхнем левом углу каждой ячейки (чтобы не закрывать центр кнопки!)
            for r in range(_ROWS):
                for c, col_ch in enumerate(_COLS):
                    label = f"{col_ch}{r + 1}"
                    lx = int(round(c * cw)) + 4
                    ly = int(round(r * ch)) + 3
                    bw = len(label) * 9 + 8
                    bh = 19
                    draw.rectangle((lx - 2, ly - 1, lx + bw, ly + bh), fill=(20, 12, 26, 165))
                    draw.text((lx + 2, ly), label, fill=(255, 224, 240, 240), font=font)

            # Шкала 0..1000 по нижнему и правому краям для точных координат (x, y)
            for val in range(100, 1000, 100):
                px = int(round(w * val / 1000.0))
                draw.rectangle((px - 16, h - 18, px + 16, h - 2), fill=(15, 10, 20, 185))
                draw.text((px - 12, h - 17), str(val), fill=(160, 245, 255, 240), font=small_font)
                py = int(round(h * val / 1000.0))
                draw.rectangle((w - 34, py - 8, w - 2, py + 8), fill=(15, 10, 20, 185))
                draw.text((w - 31, py - 7), str(val), fill=(160, 245, 255, 240), font=small_font)

            self._draw_last_click_crosshair(draw, w, h)

            out = Image.alpha_composite(base, overlay).convert("RGB")
            out_path = Path(tempfile.gettempdir()) / "aura_screen_grid.jpg"
            out.save(str(out_path), "JPEG", quality=88)
            return out_path
        except Exception as e:
            print(f"[ScreenCtrl] Ошибка рисования сетки: {e}")
            return src

    def draw_zoom_on_image(self, img_path: Path | str, target_cell: str) -> tuple[Path | None, str]:
        """Увеличивает область 3×3 вокруг указанной ячейки (или точки) и рисует микросетку Z:A1..Z:H6 (~15px точность)."""
        if Image is None or not img_path:
            return None, "Pillow недоступен для приближения."
        src = Path(img_path)
        if not src.is_file():
            return None, "Скриншот не найден."

        norm = self._parse_to_norm(target_cell, allow_zoom=False)
        if norm is None:
            return None, f"Не поняла ячейку для приближения: «{target_cell}» (пример: E4)."

        nx, ny = norm
        half_w = 1.6 / len(_COLS)   # ~3.2 ячейки в ширину (~380px)
        half_h = 1.6 / _ROWS        # ~3.2 ячейки в высоту (~345px)
        nx0 = max(0.0, min(1.0 - half_w * 2, nx - half_w))
        ny0 = max(0.0, min(1.0 - half_h * 2, ny - half_h))
        nx1 = min(1.0, nx0 + half_w * 2)
        ny1 = min(1.0, ny0 + half_h * 2)
        self._zoom_norm_box = (nx0, ny0, nx1, ny1)

        try:
            base = Image.open(src).convert("RGBA")
            w, h = base.size
            crop_box = (
                int(round(nx0 * w)),
                int(round(ny0 * h)),
                int(round(nx1 * w)),
                int(round(ny1 * h)),
            )
            cropped = base.crop(crop_box).resize((1120, 780), Image.Resampling.LANCZOS)
            zw, zh = cropped.size
            overlay = Image.new("RGBA", (zw, zh), (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)

            cw = zw / len(_ZOOM_COLS)
            ch = zh / _ZOOM_ROWS
            font = _load_font(16)

            for c in range(1, len(_ZOOM_COLS)):
                x = int(round(c * cw))
                draw.line((x, 0, x, zh), fill=(90, 235, 255, 165), width=2)
            for r in range(1, _ZOOM_ROWS):
                y = int(round(r * ch))
                draw.line((0, y, zw, y), fill=(90, 235, 255, 165), width=2)

            for r in range(_ZOOM_ROWS):
                for c, col_ch in enumerate(_ZOOM_COLS):
                    label = f"Z:{col_ch}{r + 1}"
                    lx = int(round(c * cw)) + 5
                    ly = int(round(r * ch)) + 4
                    draw.rectangle((lx - 2, ly - 1, lx + 46, ly + 22), fill=(12, 22, 32, 185))
                    draw.text((lx + 2, ly), label, fill=(180, 250, 255, 250), font=font)

            out = Image.alpha_composite(cropped, overlay).convert("RGB")
            out_path = Path(tempfile.gettempdir()) / "aura_screen_zoom.jpg"
            out.save(str(out_path), "JPEG", quality=92)
            return out_path, f"Приблизила область вокруг {target_cell.upper()} (микросетка Z:A1..Z:H6)."
        except Exception as e:
            return None, f"Ошибка приближения области: {e}"

    def _parse_to_norm(self, raw_target: str, allow_zoom: bool = True) -> tuple[float, float] | None:
        s = (raw_target or "").strip()
        if not s:
            return None

        # 1. Микро-зум ячейка (Z:D3 / z_d3 / zoom:D3)
        if allow_zoom and self._zoom_norm_box is not None:
            mz = _RE_ZOOM_CELL.match(s)
            if mz:
                c_idx = _ZOOM_COLS.index(mz.group(1).upper())
                r_idx = int(mz.group(2)) - 1
                nx0, ny0, nx1, ny1 = self._zoom_norm_box
                nx = nx0 + ((c_idx + 0.5) / len(_ZOOM_COLS)) * (nx1 - nx0)
                ny = ny0 + ((r_idx + 0.5) / _ZOOM_ROWS) * (ny1 - ny0)
                return nx, ny

        # 2. Ячейка сетки 16x10 с опциональной подзоной (E4, E4.3, E4:tr)
        mc = _RE_CELL.match(s)
        if mc:
            col_ch = mc.group(1).upper()
            row_num = int(mc.group(2))
            sub = (mc.group(3) or "").lower()
            c_idx = _COLS.index(col_ch)
            r_idx = row_num - 1
            ox_f, oy_f = _SUBZONE_OFFSETS.get(sub, (0.5, 0.5))
            return (c_idx + ox_f) / len(_COLS), (r_idx + oy_f) / _ROWS

        # 3. Проценты (51.2%, 34.0%)
        mp = _RE_PCT.match(s)
        if mp:
            px = float(mp.group(1).replace(",", ".")) / 100.0
            py = float(mp.group(2).replace(",", ".")) / 100.0
            return max(0.0, min(1.0, px)), max(0.0, min(1.0, py))

        # 4. Пара чисел: 0..1000 (нормализованная шкала) ИЛИ реальные пиксели (если > 1000)
        mn = _RE_NUM_PAIR.match(s)
        if mn:
            vx = float(mn.group(1).replace(",", "."))
            vy = float(mn.group(2).replace(",", "."))
            _, _, sw, sh = self._effective_screen_rect()
            if vx <= 1000.0 and vy <= 1000.0:
                return vx / 1000.0, vy / 1000.0
            return max(0.0, min(1.0, vx / max(1, sw))), max(0.0, min(1.0, vy / max(1, sh)))

        return None

    def click(self, target: str, button: str = "left", clicks: int = 1) -> tuple[bool, str]:
        if pyautogui is None:
            return False, "pyautogui не установлен (pip install pyautogui)."
        norm = self._parse_to_norm(target, allow_zoom=True)
        if norm is None:
            return (
                False,
                f"Не поняла координаты «{target}». Используй ячейку A1..P10 (или с подзоной E4.1..E4.9), "
                "микросетку Z:A1..Z:H6 или числа 0..1000 (например 520, 340).",
            )
        nx, ny = norm
        sx, sy = self._norm_to_screen(nx, ny)
        self._last_click_norm = (nx, ny)
        try:
            pyautogui.moveTo(sx, sy, duration=0.18)
            time.sleep(0.06)
            pyautogui.click(x=sx, y=sy, clicks=max(1, int(clicks)), interval=0.08, button=button)
            print(f"[ScreenCtrl] Клик ({button} x{clicks}) target={target} -> ({sx}, {sy}) [norm={nx:.3f},{ny:.3f}]")
            return True, f"Кликнула в {target} ({sx}, {sy})."
        except Exception as e:
            return False, f"Ошибка клика: {e}"

    def click_text_on_image(self, img_path: Path | str, needle_text: str, button: str = "left", clicks: int = 1) -> tuple[bool, str]:
        """Ищет слово/кнопку на скриншоте через Tesseract OCR (tsv) и кликает строго в центр найденного текста!"""
        if pyautogui is None:
            return False, "pyautogui не установлен."
        needle = " ".join((needle_text or "").strip().lower().split())
        if not needle:
            return False, "Не указан текст кнопки для поиска."
        tess = shutil.which("tesseract")
        if not tess or Image is None:
            return False, "Для click_text нужен tesseract-ocr. Используй screen_zoom для точного клика."
        src = Path(img_path)
        if not src.is_file():
            return False, "Скриншот для OCR не найден."

        try:
            img = Image.open(src)
            iw, ih = img.size
            res = subprocess.run(
                [tess, str(src), "stdout", "-l", "rus+eng", "--psm", "11", "tsv"],
                capture_output=True,
                text=True,
                timeout=12.0,
                check=False,
            )
            if res.returncode != 0 or not res.stdout:
                return False, "OCR не смог прочитать текст на экране."

            words: list[dict] = []
            lines = res.stdout.splitlines()
            for ln in lines[1:]:
                cols = ln.split("\t")
                if len(cols) < 12:
                    continue
                txt = cols[11].strip()
                if not txt:
                    continue
                try:
                    conf = float(cols[10])
                    if conf < 20:
                        continue
                    left, top, width, height = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
                except Exception:
                    continue
                words.append({"text": txt.lower(), "x": left, "y": top, "w": width, "h": height, "conf": conf})

            needle_tokens = needle.split()
            best_box: tuple[int, int, int, int] | None = None
            best_score = -1.0

            if len(needle_tokens) == 1:
                tok = needle_tokens[0]
                for wd in words:
                    wt = wd["text"].strip(".,:;!?()[]\"'«»")
                    if wt == tok:
                        score = 100.0 + wd["conf"]
                    elif tok in wt and len(tok) >= 3:
                        score = 60.0 + wd["conf"] - abs(len(wt) - len(tok)) * 2
                    else:
                        continue
                    if score > best_score:
                        best_score = score
                        best_box = (wd["x"], wd["y"], wd["w"], wd["h"])
            else:
                for i in range(len(words) - len(needle_tokens) + 1):
                    chunk = words[i:i + len(needle_tokens)]
                    joined = " ".join(c["text"].strip(".,:;!?()[]\"'«»") for c in chunk)
                    if needle in joined:
                        x0 = min(c["x"] for c in chunk)
                        y0 = min(c["y"] for c in chunk)
                        x1 = max(c["x"] + c["w"] for c in chunk)
                        y1 = max(c["y"] + c["h"] for c in chunk)
                        best_box = (x0, y0, x1 - x0, y1 - y0)
                        break

            if best_box is None:
                return False, f"Не нашла на экране текст «{needle_text}». Попробуй [SYS_CMD: screen_zoom | ячейка]."

            bx, by, bw, bh = best_box
            nx = (bx + bw * 0.5) / max(1, iw)
            ny = (by + bh * 0.5) / max(1, ih)
            sx, sy = self._norm_to_screen(nx, ny)
            self._last_click_norm = (nx, ny)
            pyautogui.moveTo(sx, sy, duration=0.18)
            time.sleep(0.06)
            pyautogui.click(x=sx, y=sy, clicks=max(1, int(clicks)), interval=0.08, button=button)
            print(f"[ScreenCtrl/OCR] Клик по тексту «{needle_text}» -> ({sx}, {sy})")
            return True, f"Нашла «{needle_text}» и точно кликнула ({sx}, {sy})!"
        except Exception as e:
            return False, f"Ошибка OCR-клика: {e}"

    def type_text(self, text: str) -> tuple[bool, str]:
        if pyautogui is None:
            return False, "pyautogui не установлен."
        clean = str(text or "")
        if not clean:
            return False, "Пустой текст для ввода."
        try:
            # Для кириллицы надёжнее вставлять через буфер обмена + Ctrl+V
            if any(ord(ch) > 127 for ch in clean):
                try:
                    from PyQt6.QtWidgets import QApplication
                    cb = QApplication.clipboard()
                    if cb is not None:
                        cb.setText(clean)
                        time.sleep(0.06)
                        pyautogui.hotkey("ctrl", "v")
                        return True, f"Ввела текст: «{clean[:40]}»."
                except Exception:
                    pass
            pyautogui.write(clean, interval=0.02)
            return True, f"Напечатала: «{clean[:40]}»."
        except Exception as e:
            return False, f"Ошибка ввода текста: {e}"

    def press_key(self, combo: str) -> tuple[bool, str]:
        if pyautogui is None:
            return False, "pyautogui не установлен."
        raw = (combo or "").strip().lower()
        if not raw:
            return False, "Не указана клавиша."
        try:
            parts = [p.strip() for p in re.split(r"[+\s]+", raw) if p.strip()]
            if len(parts) > 1:
                pyautogui.hotkey(*parts)
            else:
                pyautogui.press(parts[0])
            return True, f"Нажала {combo}."
        except Exception as e:
            return False, f"Ошибка нажатия {combo}: {e}"
