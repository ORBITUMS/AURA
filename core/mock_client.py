"""Тестовый Mock-клиент (--mock) для мгновенной отладки UI, тем, анимаций и модулей без Chromium."""

from pathlib import Path
import re
from typing import Any, Callable

from config import VALID_EMOTIONS
from core.system_control import SystemController

_RE_TAG = re.compile(r"^\s*\[([A-Za-z]+)\]\s*(.*)$", flags=re.DOTALL)


class MockDeepSeekClient:
    """Подменяет DeepSeekClient и TelegramWebClient в режиме `python main.py --mock`."""

    def __init__(self, screen_capturer: Callable[[], Path | None] | None = None):
        self._screen_capturer = screen_capturer
        self._sys = SystemController()
        self._aborted = False
        self._cancel_current = False
        self.pending_chat_start = None
        self.pending_stop_tg = False
        self.pending_shutdown = False
        self.pending_restart: str | None = None
        self.last_error_kind = None

    def set_interim_callback(self, _cb) -> None:
        pass

    def set_setting_changed_callback(self, _cb) -> None:
        pass

    def set_voice_synthesizer(self, _cb) -> None:
        pass

    def set_status_lamp_callback(self, _cb) -> None:
        pass

    def set_screen_geometry(self, *_args) -> None:
        pass

    def abort(self) -> None:
        self._aborted = True

    def cancel_current(self) -> None:
        self._cancel_current = True

    def clear_cancel(self) -> None:
        self._cancel_current = False

    def start(self) -> tuple[str, str]:
        return (
            "happy",
            "Тестовый режим --mock активен! Chromium не запускался — можно тестировать темы, "
            "эмоции (напиши [SLEEPY] текст или [LOVE] текст) и модули мгновенно.",
        )

    def send_message(self, text: str, image_path: str | None = None, **_kwargs) -> tuple[str, str]:
        clean = (text or "").strip()
        m = _RE_TAG.match(clean)
        if m and m.group(1).lower() in VALID_EMOTIONS:
            emo = m.group(1).lower()
            body = m.group(2).strip() or f"Тест эмоции [{emo.upper()}]!"
            return emo, body
        if "--long" in clean.lower():
            return "explain", (
                "Тест длинного ответа в боковой панели LongTextPanel (--mock).\n\n"
                "• Строка 1: проверка прокрутки и отступов.\n"
                "• Строка 2: проверка спрайта explain.png.\n"
                "• Строка 3: всё работает мгновенно без браузера!\n" * 6
            )
        if image_path:
            return "search", f"[MOCK] Получен скриншот: {Path(image_path).name}. Выглядит отлично!"
        return "wink", f"[MOCK] Ты написал: «{clean[:120]}»."

    def reset_memory(self, archive_facts: bool = False) -> tuple[str, str]:
        return "happy", "[MOCK] Чат сброшен!"

    def switch_memory_slot(self, slot: int) -> tuple[str, str]:
        return "idea", f"[MOCK] Переключилась на ячейку памяти #{slot}."

    def analyze_tg_full_history(self, chat_name: str, limit: int = 0, user_task: str = "") -> tuple[str, str]:
        return "explain", f"[MOCK] Анализ чата «{chat_name}» (лимит={limit or 'все'}): всё спокойно."

    def comment_screen(self, _img: str, stream_mode: bool = False) -> tuple[str, str]:
        return "wink", "[MOCK] Комментарий экрана!"

    def ping_notes(self) -> tuple[str, str]:
        return "idea", "[MOCK] Напоминание о заметках!"

    def open_tg_chat_mode(self, chat_name: str) -> tuple[bool, str, list[str], bool]:
        return True, f"[MOCK] Открыт чат «{chat_name}».", [], False

    def poll_tg_messages(self) -> list[str]:
        return []

    def poll_tg_unread(self) -> list[tuple[str, int]]:
        return []

    def stop_tg_chat_mode(self) -> None:
        pass

    def reply_in_tg_chat(self, chat_name: str, _msgs=None, **_kwargs) -> tuple[str, str]:
        return "wink", f"[MOCK {chat_name}] Ответила в чате!"

    def open_telegram(self) -> None:
        pass

    def set_headless(self, _headless: bool) -> None:
        pass

    def set_tg_enabled(self, _v: bool) -> None:
        pass

    def set_tg_auto(self, _v: bool) -> None:
        pass

    def set_tg_prefix(self, _v: bool) -> None:
        pass

    def set_tg_prefix_text(self, _v: str) -> None:
        pass

    def set_tg_history_limit(self, _v: int) -> None:
        pass

    def set_memory_enabled(self, _v: bool) -> None:
        pass

    def set_remind_every(self, _v: int) -> None:
        pass

    def set_yt_player(self, _v: str) -> None:
        pass

    def set_sc_player(self, _v: str) -> None:
        pass

    def set_music_volume(self, v: int) -> None:
        self._sys.set_volume(v)

    def set_yt_audio_only(self, _v: bool) -> None:
        pass

    def set_yt_window_size(self, _v: str) -> None:
        pass

    def set_yt_cookies_browser(self, _v: str) -> None:
        pass

    def close(self) -> None:
        self._sys.stop_music()
