"""[Модуль] Наблюдатель входящих сообщений Telegram без LLM:
уведомляет о новых сообщениях, спрашивает «посмотреть?», затем «ответить?» (да/нет без ИИ)."""

import threading
import time

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings
from modules.wedding import get_wedding_pet_name, is_wedding_active

MODULE_META = {
    "id": "tg_watcher",
    "title": "Наблюдатель входящих в Telegram",
    "description": "Следит за новыми входящими в Telegram без участия ИИ, уведомляет и предлагает посмотреть или ответить.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Наблюдатель входящих в Telegram",
    "guide_body": (
        "Работает автономно без запросов к ИИ: проверяет непрочитанные чаты в Telegram Web и мягко сообщает: "
        "«Тебе/вам написали в Telegram (чат ...). Посмотреть, что там?»\n"
        "Ответь «да» (текстом или голосом) — она прочитает и перескажет, а потом предложит ответить."
    ),
}


def get_watcher_address_mode() -> str:
    return str(load_settings().get("tg_watcher_address", "ты") or "ты").strip().lower()


def set_watcher_address_mode(mode: str) -> None:
    update_settings(tg_watcher_address=mode.strip().lower())


def format_watcher_greeting(chat_title: str, unread_count: int = 1) -> str:
    mode = get_watcher_address_mode()
    if mode == "вы":
        prefix = "Вам"
    elif mode == "wedding" and is_wedding_active():
        prefix = f"{get_wedding_pet_name().capitalize()}, тебе"
    elif mode == "custom":
        custom = str(load_settings().get("tg_watcher_custom_addr", "") or "").strip()
        prefix = f"{custom}, тебе" if custom else "Тебе"
    else:
        prefix = "Тебе"

    cnt_note = f" ({unread_count} новых)" if unread_count > 1 else ""
    return f"{prefix} написали в Telegram в чате «{chat_title}»{cnt_note}! Посмотреть, что там?"


class TelegramIncomingWatcher:
    """Хранит состояние непрочитанных чатов и интерактивного диалога (ask_read -> ask_reply)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._seen_unread: dict[str, int] = {}
        self._last_notify_ts: float = 0.0
        # stage: None | "ask_read" | "ask_reply"
        self.pending_stage: str | None = None
        self.pending_chat: str | None = None

    def process_unread_snapshot(self, unread_list: list[tuple[str, int]]) -> tuple[str, int] | None:
        """Сравнивает новый снимок непрочитанных чатов с прошлым и возвращает первый новый (chat_title, count)."""
        if not is_module_enabled("telegram") or not is_module_enabled("tg_watcher"):
            return None
        now = time.monotonic()
        with self._lock:
            current_map = {title: cnt for title, cnt in unread_list if title}
            newly_arrived: tuple[str, int] | None = None
            for title, cnt in unread_list:
                prev = self._seen_unread.get(title, 0)
                if cnt > prev and newly_arrived is None:
                    newly_arrived = (title, cnt)
            self._seen_unread = current_map

            if newly_arrived and (now - self._last_notify_ts) >= 8.0:
                self._last_notify_ts = now
                self.pending_stage = "ask_read"
                self.pending_chat = newly_arrived[0]
                return newly_arrived
        return None

    def mark_waiting_reply_confirm(self, chat_title: str) -> None:
        with self._lock:
            self.pending_stage = "ask_reply"
            self.pending_chat = chat_title

    def clear_pending(self) -> None:
        with self._lock:
            self.pending_stage = None
            self.pending_chat = None

    def handle_user_answer(self, user_text: str) -> tuple[str, str, str] | None:
        """
        Мгновенная обработка ответа пользователя («да» / «нет» / «да, напиши ...») без ИИ!
        Возвращает:
          ("read", chat_name, "")
          ("reply_prompt", chat_name, custom_hint)
          ("cancel", "", "Хорошо, не буду открывать!")
          или None если не относится к ожидающему уведомлению.
        """
        with self._lock:
            if not self.pending_stage or not self.pending_chat:
                return None
            stage = self.pending_stage
            chat = self.pending_chat

        low = " ".join((user_text or "").strip().lower().split()).rstrip("!.?,")
        yes_exact = {"да", "ага", "угу", "давай", "посмотри", "глянь", "прочитай", "ответь", "yes", "ок", "ok"}
        no_exact = {"нет", "неа", "не надо", "потом", "позже", "не стоит", "отмена", "no"}

        if low in no_exact or low.startswith(("нет ", "не надо")):
            self.clear_pending()
            return ("cancel", "", "Хорошо, оставляю как есть!")

        is_yes = low in yes_exact or low.startswith(("да ", "да,", "давай ", "ответь ", "напиши "))
        if not is_yes:
            return None

        if stage == "ask_read":
            self.mark_waiting_reply_confirm(chat)
            return ("read", chat, "")

        if stage == "ask_reply":
            self.clear_pending()
            # Если пользователь сказал «да, напиши что я занят» — передаём уточнение
            extra = user_text.strip()
            for pref in ("да,", "да ", "давай,", "давай "):
                if extra.lower().startswith(pref):
                    extra = extra[len(pref):].strip()
                    break
            return ("reply_prompt", chat, extra)

        return None


tg_watcher = TelegramIncomingWatcher()
