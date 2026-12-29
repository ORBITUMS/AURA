"""[Модуль] Таймер заботы о глазах 20-20-20."""

import random
import time

from core.module_manager import is_module_enabled
from core.settings import load_settings

MODULE_META = {
    "id": "eye_care",
    "title": "Забота о глазах (20-20-20)",
    "description": "Раз в 20 минут мягко напоминает оторваться от экрана на 20 секунд.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Таймер 20-20-20",
    "guide_body": (
        "Каждые 20 минут работы за экраном помощница "
        "со спрайтом sleepy.png или idea.png напоминает посмотреть вдаль (на 6+ метров) на 20 секунд, "
        "а затем мягко сообщает, что перерыв окончен."
    ),
    "settings": [
        {
            "key": "eye_care_work_min",
            "label": "Напоминать каждые (минут)",
            "type": "choice",
            "default": 20,
            "options": [(15, "15 минут"), (20, "20 минут (20-20-20)"), (30, "30 минут"), (45, "45 минут")],
        },
        {
            "key": "eye_care_break_sec",
            "label": "Длительность отдыха глаз (сек)",
            "type": "choice",
            "default": 20,
            "options": [(15, "15 секунд"), (20, "20 секунд (20-20-20)"), (30, "30 секунд")],
        },
    ],
}

_BREAK_START_PHRASES: tuple[tuple[str, str], ...] = (
    ("sleepy", "Прошло {work} мин! Отведи взгляд от экрана на {sec} сек и посмотри вдаль, побереги глазки!"),
    ("idea", "Перерыв 20-20-20! Посмотри в окно или вдаль на {sec} секунд и поморгай — я засекла время!"),
    ("sleepy", "Ты уже {work} минут смотришь в монитор. Дай глазам отдохнуть {sec} секунд, я подожду!"),
)

_BREAK_DONE_PHRASES: tuple[tuple[str, str], ...] = (
    ("happy", "Готово, {sec} секунд прошли! Глазки отдохнули, можно возвращаться к делам!"),
    ("wink", "Умничка! Перерыв для глаз окончен — продолжаем!"),
)


class EyeCareTracker:
    """Трекер правила 20-20-20 (работа -> короткий отдых 20 сек -> завершение)."""

    def __init__(self):
        self._last_break_ts: float = time.monotonic()
        self._in_break: bool = False
        self._break_end_ts: float = 0.0

    def reset(self) -> None:
        self._last_break_ts = time.monotonic()
        self._in_break = False
        self._break_end_ts = 0.0

    @staticmethod
    def get_work_minutes() -> int:
        try:
            return max(5, min(90, int(load_settings().get("eye_care_work_min", 20))))
        except Exception:
            return 20

    @staticmethod
    def get_break_seconds() -> int:
        try:
            return max(10, min(60, int(load_settings().get("eye_care_break_sec", 20))))
        except Exception:
            return 20

    def poll(self, is_busy: bool = False) -> tuple[str, str] | None:
        if not is_module_enabled("eye_care"):
            return None

        now = time.monotonic()
        sec = self.get_break_seconds()

        if self._in_break:
            if now >= self._break_end_ts:
                self._in_break = False
                self._last_break_ts = now
                emo, tpl = random.choice(_BREAK_DONE_PHRASES)
                return emo, tpl.format(sec=sec)
            return None

        if is_busy:
            return None

        work_min = self.get_work_minutes()
        if (now - self._last_break_ts) >= work_min * 60:
            self._in_break = True
            self._break_end_ts = now + sec
            emo, tpl = random.choice(_BREAK_START_PHRASES)
            return emo, tpl.format(work=work_min, sec=sec)

        return None
