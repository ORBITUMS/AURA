"""[Модуль] Реакция на бездействие пользователя (случайные реплики)."""

import time

from config import IDLE_TIMEOUT_MIN
from core.module_manager import is_module_enabled
from core.prompts import get_idle_phrase
from core.settings import load_settings


class IdleChatTracker:
    def __init__(self, max_nudges_per_afk: int = 2):
        self._last_activity_ts: float = time.monotonic()
        self._last_nudge_ts: float = self._last_activity_ts
        self._nudges_sent: int = 0
        self._max_nudges = max(1, int(max_nudges_per_afk))

    def touch(self) -> None:
        """Сбрасывает таймер бездействия при любом действии пользователя."""
        now = time.monotonic()
        self._last_activity_ts = now
        self._last_nudge_ts = now
        self._nudges_sent = 0

    def get_timeout_seconds(self) -> int:
        saved = load_settings().get("idle_timeout_min", IDLE_TIMEOUT_MIN)
        try:
            minutes = max(1, min(120, int(saved)))
        except Exception:
            minutes = IDLE_TIMEOUT_MIN
        return minutes * 60

    def check_idle(self, is_busy: bool = False) -> tuple[str, str] | None:
        """Возвращает (emotion, text), если пора написать реплику от скуки, иначе None."""
        if is_busy or not is_module_enabled("idle_chat"):
            return None
        if self._nudges_sent >= self._max_nudges:
            return None

        now = time.monotonic()
        timeout_sec = self.get_timeout_seconds()
        if (now - self._last_nudge_ts) < timeout_sec:
            return None

        self._last_nudge_ts = now
        self._nudges_sent += 1
        return get_idle_phrase()