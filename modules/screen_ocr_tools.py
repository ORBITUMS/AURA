"""[Модуль] Скрин по области (Region Capture), Быстрый OCR без LLM и Переводчик на лету — AURA 5.9.1:
Объединяет 3 экранно-текстовых инструмента:
- п. 18: Region Capture — полупрозрачный Qt-оверлей выделения прямоугольника на экране (Esc для отмены).
- п. 19: Быстрый OCR без LLM — распознавание текста (rus+eng) через pytesseract / системный tesseract / easyocr
         с мгновенным копированием результата в буфер обмена.
- п. 23: Переводчик выделенного текста и области экрана на лету (через быстрый Google Translate API без ключей)."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

from core.module_manager import is_module_enabled
from core.settings import load_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "screen_ocr_tools",
    "title": "Скрин области, OCR и Переводчик на лету",
    "description": "Выделение области экрана (Region Capture), мгновенный OCR текста в буфер без LLM и перевод выделенного текста/экрана.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Скрин области, OCR и Переводчик",
    "guide_body": (
        "• Скрин по области (Region Capture): скажи «скрин области» (или нажми хоткей) — выдели мышкой нужный график/задачу, и Аура разберёт именно его.\n"
        "• Быстрый OCR без LLM: скажи «прочитай текст с области» / «ocr области» — выдели кусок экрана, и текст мгновенно скопируется в буфер обмена (нужен tesseract-ocr).\n"
        "• Переводчик на лету: скажи «переведи из буфера» или «переведи область экрана» — мгновенный перевод прямо в бабл Ауры."
    ),
    "prompt_hint": (
        "Экран, OCR и перевод: [SYS_CMD: region_capture | ask или ocr или translate], "
        "[SYS_CMD: quick_translate | текст]."
    ),
    "settings": [
        {
            "key": "ocr_langs",
            "label": "Языки OCR (Tesseract)",
            "type": "choice",
            "default": "rus+eng",
            "options": [
                ("rus+eng", "Русский + Английский (rus+eng)"),
                ("eng", "Только английский (eng)"),
                ("rus", "Только русский (rus)"),
            ],
        },
        {
            "key": "translate_target_lang",
            "label": "Целевой язык быстрого переводчика",
            "type": "choice",
            "default": "ru",
            "options": [("ru", "Русский (ru)"), ("en", "Английский (en)"), ("de", "Немецкий (de)")],
        },
    ],
}


# ============================================================
# п. 19: Быстрый OCR без LLM
# ============================================================

def ocr_image_fast(image_path: Path, langs: str = "") -> tuple[bool, str]:
    """Извлекает текст с изображения локально без LLM (pytesseract -> tesseract CLI -> easyocr)."""
    p = Path(image_path)
    if not p.is_file():
        return False, f"Изображение не найдено: {p}"

    lang_spec = (langs or str(load_settings().get("ocr_langs") or "rus+eng")).strip()

    # 1. pytesseract
    try:
        import pytesseract  # type: ignore
        from PIL import Image

        with Image.open(p) as im:
            txt = pytesseract.image_to_string(im, lang=lang_spec).strip()
        if txt:
            return True, txt
    except ImportError:
        pass
    except Exception as e:
        print(f"[OCR] pytesseract ошибка: {e}")

    # 2. Системный tesseract CLI
    tess = shutil.which("tesseract")
    if tess:
        try:
            kwargs: dict = {"capture_output": True, "text": True, "timeout": 15, "check": False}
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            res = subprocess.run([tess, str(p), "stdout", "-l", lang_spec], **kwargs)
            if res.returncode == 0 and res.stdout.strip():
                return True, res.stdout.strip()
            # Фоллбэк только на eng, если не установлен русский пакет tesseract-ocr-rus
            if "rus" in lang_spec:
                res2 = subprocess.run([tess, str(p), "stdout", "-l", "eng"], **kwargs)
                if res2.returncode == 0 and res2.stdout.strip():
                    return True, res2.stdout.strip()
        except Exception as e:
            print(f"[OCR] tesseract CLI ошибка: {e}")

    # 3. easyocr (если установлен)
    try:
        import easyocr  # type: ignore

        code_list = ["ru", "en"] if "rus" in lang_spec else ["en"]
        reader = easyocr.Reader(code_list, gpu=False, verbose=False)
        parts = reader.readtext(str(p), detail=0)
        txt = "\n".join(str(x).strip() for x in parts if str(x).strip()).strip()
        if txt:
            return True, txt
    except ImportError:
        pass
    except Exception as e:
        print(f"[OCR] easyocr ошибка: {e}")

    return (
        False,
        "Не найден OCR-движок. На Linux: `sudo apt install tesseract-ocr tesseract-ocr-rus`, "
        "на Windows: `winget install UB-Mannheim.TesseractOCR` (или `pip install pytesseract`).",
    )


# ============================================================
# п. 23: Быстрый переводчик текста на лету
# ============================================================

def quick_translate_text(text: str, target_lang: str = "") -> tuple[bool, str]:
    """Мгновенно переводит текст через бесплатный Google Translate API (без ключей и LLM)."""
    clean = (text or "").strip()
    if not clean:
        return False, "Нет текста для перевода."

    tl = (target_lang or str(load_settings().get("translate_target_lang") or "ru")).strip().lower()
    # Авто-инверсия: если текст уже на русском и цель ru — переводим на английский
    if tl == "ru":
        cyr = sum(1 for c in clean if ("а" <= c.lower() <= "я") or c.lower() == "ё")
        lat = sum(1 for c in clean if "a" <= c.lower() <= "z")
        if cyr > lat * 2 and cyr >= 4:
            tl = "en"

    clipped = clean[:2500]
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": "auto",
        "tl": tl,
        "dt": "t",
        "q": clipped,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AURA/5.9.1"})
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = "".join(str(seg[0]) for seg in (data[0] or []) if seg and seg[0]).strip()
        if translated:
            return True, f"[{tl.upper()}] {translated}"
        return False, "Сервис перевода вернул пустой ответ."
    except Exception as e:
        return False, f"Ошибка быстрого перевода: {e}"


# ============================================================
# п. 18: Region Capture (Qt-оверлей выделения области экрана)
# ============================================================

def capture_screen_region_interactive() -> Path | None:
    """Показывает полноэкранный оверлей выделения прямоугольника и сохраняет вырезанный фрагмент в JPG.
    Вызывать из главного UI-потока PyQt6. Возвращает Path или None при отмене (Esc)."""
    from PyQt6.QtCore import QPoint, QRect, Qt
    from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
    from PyQt6.QtWidgets import QApplication, QDialog

    screen = QApplication.primaryScreen()
    if screen is None:
        return None
    full_pix: QPixmap = screen.grabWindow(0)
    if full_pix.isNull():
        return None

    class _RegionSelectorDialog(QDialog):
        def __init__(self, bg_pix: QPixmap):
            super().__init__(None)
            self._bg = bg_pix
            self._start: QPoint | None = None
            self._cur: QPoint | None = None
            self.selected_rect = QRect()
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.setGeometry(screen.geometry())

        def mousePressEvent(self, event) -> None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._start = event.position().toPoint()
                self._cur = self._start
                self.update()
            elif event.button() == Qt.MouseButton.RightButton:
                self.reject()

        def mouseMoveEvent(self, event) -> None:
            if self._start is not None:
                self._cur = event.position().toPoint()
                self.update()

        def mouseReleaseEvent(self, event) -> None:
            if event.button() == Qt.MouseButton.LeftButton and self._start is not None:
                self._cur = event.position().toPoint()
                rect = QRect(self._start, self._cur).normalized()
                if rect.width() >= 12 and rect.height() >= 12:
                    self.selected_rect = rect
                    self.accept()
                else:
                    self.reject()

        def keyPressEvent(self, event) -> None:
            if event.key() == Qt.Key.Key_Escape:
                self.reject()
            else:
                super().keyPressEvent(event)

        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            p.drawPixmap(0, 0, self._bg)
            p.fillRect(self.rect(), QColor(12, 10, 16, 130))
            if self._start is not None and self._cur is not None:
                r = QRect(self._start, self._cur).normalized()
                # Показываем выделенный кусок ярким без затемнения
                dpr = self._bg.devicePixelRatio()
                src_r = QRect(
                    int(r.x() * dpr),
                    int(r.y() * dpr),
                    int(r.width() * dpr),
                    int(r.height() * dpr),
                )
                p.drawPixmap(r, self._bg, src_r)
                p.setPen(QPen(QColor("#FF6FA8"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(r)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(r.x() + 6, max(16, r.y() - 6), f"{r.width()}×{r.height()} (Esc — отмена)")
            else:
                p.setPen(QColor("#FFE4F0"))
                p.drawText(24, 34, "Выдели область экрана мышкой (Esc или ПКМ — отмена)")
            p.end()

    dlg = _RegionSelectorDialog(full_pix)
    if dlg.exec() != QDialog.DialogCode.Accepted or dlg.selected_rect.isNull():
        return None

    r = dlg.selected_rect
    dpr = full_pix.devicePixelRatio()
    cropped = full_pix.copy(
        int(r.x() * dpr),
        int(r.y() * dpr),
        int(r.width() * dpr),
        int(r.height() * dpr),
    )
    out = Path(tempfile.gettempdir()) / "aura_region_capture.jpg"
    cropped.save(str(out), "JPG", 92)
    return out
