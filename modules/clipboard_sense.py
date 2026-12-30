"""[Модуль] Умный буфер обмена (Clipboard Sense) для AURA 5.9.1:
- Мягко отслеживает скопированный текст (только если модуль включён).
- Игнорирует пароли, API-ключи, токены и короткие обрывки.
- Распознаёт 3 полезных типа:
  1) Ошибки / стектрейсы (Python, JS/TS, Go, C++, Java) -> предлагает разобрать и подсказать фикс.
  2) Ссылки (YouTube, GitHub, статьи) -> предлагает выжимку / открытие / сохранение.
  3) Иностранный текст -> предлагает мгновенный перевод на русский.
- Ответ «да / нет» перехватывается без задержки."""

from dataclasses import dataclass
import re
import time

from core.module_manager import is_module_enabled
from core.settings import load_settings

MODULE_META = {
    "id": "clipboard_sense",
    "title": "Умный буфер обмена (Clipboard Sense)",
    "description": "Замечает скопированные ошибки/стектрейсы, ссылки YouTube/статей и английский текст — и предлагает помощь.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Умный буфер обмена (Clipboard Sense)",
    "guide_body": (
        "Когда модуль включён, Аура следит за новыми фрагментами в буфере обмена (пароли и токены автоматически фильтруются):\n"
        "• Скопировал Traceback / ошибку компилятора → предложит объяснить причину и дать фикс.\n"
        "• Скопировал ссылку на YouTube или статью → предложит краткую выжимку или сохранить в заметки.\n"
        "• Скопировал абзац на английском → предложит перевод на русский.\n"
        "Достаточно ответить «да» или «нет»."
    ),
    "settings": [
        {
            "key": "clip_detect_errors",
            "label": "Реагировать на стектрейсы и ошибки кода",
            "type": "bool",
            "default": True,
        },
        {
            "key": "clip_detect_urls",
            "label": "Реагировать на ссылки (YouTube / статьи)",
            "type": "bool",
            "default": True,
        },
        {
            "key": "clip_detect_foreign",
            "label": "Реагировать на иностранный текст (перевод)",
            "type": "bool",
            "default": True,
        },
    ],
}

_RE_SECRET = re.compile(
    r"(?:sk-[a-zA-Z0-9]{16,}|ghp_[a-zA-Z0-9]{20,}|AIza[0-9A-Za-z\-_]{25,}|"
    r"Bearer\s+[A-Za-z0-9\-._~+/]+=*|-----BEGIN\s+[A-Z ]+PRIVATE KEY-----|"
    r"eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,})",
    re.IGNORECASE,
)
_RE_TRACEBACK = re.compile(
    r"(?:Traceback \(most recent call last\):|"
    r"\b(?:TypeError|ValueError|AttributeError|KeyError|ImportError|ModuleNotFoundError|RuntimeError|SyntaxError|ZeroDivisionError|IndexError|OSError):|"
    r"\bpanic:\s+|goroutine\s+\d+\s+\[|"
    r"Exception in thread|NullPointerException|"
    r"\berror\s*(?:TS\d+|C\d{4}|E\d{4})?:|undefined reference to|"
    r"^\s*at\s+\S+\s+\([^)]+:\d+:\d+\))",
    re.MULTILINE,
)
_RE_URL = re.compile(r"^https?://[^\s]{8,500}$", re.IGNORECASE)
_RE_YOUTUBE = re.compile(r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)", re.IGNORECASE)
_RE_CODE_TOKENS = re.compile(r"(?:\bdef\s+|\bclass\s+|\bimport\s+|\bfunction\s+|=>|[{};]{2,}|</?\w+>)")

_YES_WORDS = {"да", "давай", "го", "разбери", "объясни", "переведи", "сделай", "ага", "ок", "окей", "yes"}
_NO_WORDS = {"нет", "неа", "не надо", "отмена", "пропусти", "no"}


@dataclass
class ClipboardOffer:
    kind: str  # "traceback" | "youtube" | "url" | "foreign"
    content: str
    created_at: float


def _is_secret_or_noise(text: str) -> bool:
    if not text or len(text) < 12 or len(text) > 15000:
        return True
    if _RE_SECRET.search(text):
        return True
    # Одно длинное слово без пробелов (похоже на пароль / хэш / ключ), если это не URL
    if " " not in text and "\n" not in text and not _RE_URL.match(text):
        return True
    return False


def classify_clipboard_text(text: str) -> str | None:
    """Классифицирует текст буфера обмена. Возвращает 'traceback' | 'youtube' | 'url' | 'foreign' | None."""
    clean = (text or "").strip()
    if _is_secret_or_noise(clean):
        return None

    s = load_settings()
    if bool(s.get("clip_detect_errors", True)) and _RE_TRACEBACK.search(clean):
        return "traceback"

    if bool(s.get("clip_detect_urls", True)) and _RE_URL.match(clean):
        if _RE_YOUTUBE.search(clean):
            return "youtube"
        return "url"

    if bool(s.get("clip_detect_foreign", True)) and len(clean) >= 45 and not _RE_CODE_TOKENS.search(clean):
        latin = sum(1 for c in clean if "a" <= c.lower() <= "z")
        cyr = sum(1 for c in clean if ("а" <= c.lower() <= "я") or c.lower() == "ё")
        letters = latin + cyr
        if letters >= 30 and (latin / letters) >= 0.78 and len(clean.split()) >= 6:
            return "foreign"

    return None


class ClipboardSenseController:
    def __init__(self) -> None:
        self._last_seen: str = ""
        self._last_offer_ts: float = 0.0
        self._cooldown_sec: float = 18.0
        self._pending: ClipboardOffer | None = None

    def seed_initial(self, text: str) -> None:
        """Запоминает текущее содержимое буфера при старте, чтобы не сработать на старый текст."""
        self._last_seen = (text or "").strip()

    def process_clipboard(self, text: str) -> tuple[str, str] | None:
        """Проверяет новый текст буфера. Возвращает (emotion, offer_phrase) или None."""
        if not is_module_enabled("clipboard_sense"):
            return None
        clean = (text or "").strip()
        if not clean or clean == self._last_seen:
            return None
        self._last_seen = clean

        now = time.monotonic()
        if (now - self._last_offer_ts) < self._cooldown_sec:
            return None

        kind = classify_clipboard_text(clean)
        if not kind:
            return None

        self._last_offer_ts = now
        self._pending = ClipboardOffer(kind=kind, content=clean[:4000], created_at=now)

        if kind == "traceback":
            return "idea", "Заметила ошибку в буфере обмена! Разобрать её и подсказать фикс? (да / нет)"
        if kind == "youtube":
            return "wink", "В буфере ссылка на YouTube — сделать краткую выжимку видео? (да / нет)"
        if kind == "url":
            return "search", "В буфере новая ссылка — сделать краткий пересказ страницы? (да / нет)"
        if kind == "foreign":
            return "wink", "Вижу текст на английском в буфере обмена — перевести на русский? (да / нет)"
        return None

    def handle_user_reply(self, user_text: str) -> tuple[str, str] | None:
        """Возвращает ('cancel', msg) | ('llm_prompt', prompt) | ('sys_cmd', cmd) | None."""
        if self._pending is None:
            return None
        if (time.monotonic() - self._pending.created_at) > 75.0:
            self._pending = None
            return None

        low = " ".join((user_text or "").strip().lower().rstrip("!.?").split())
        if len(low.split()) > 3:
            return None
        if low in _NO_WORDS:
            self._pending = None
            return "cancel", "Хорошо, не трогаю буфер обмена ♡"

        if low in _YES_WORDS or any(low.startswith(w + " ") for w in ("да", "давай", "переведи", "разбери", "объясни")):
            offer = self._pending
            self._pending = None
            if offer.kind == "traceback":
                return (
                    "llm_prompt",
                    "[СИСТЕМА — Ошибка из буфера обмена пользователя]:\n"
                    f"{offer.content}\n\n"
                    "Кратко и чётко объясни причину этой ошибки и дай конкретное решение (используй [EXPLAIN], если ответ подробный).",
                )
            if offer.kind == "foreign":
                return (
                    "llm_prompt",
                    "[СИСТЕМА — Переведи этот текст из буфера обмена на естественный русский язык]:\n"
                    f"{offer.content}",
                )
            if offer.kind in ("youtube", "url"):
                return "sys_cmd", f"summarize_url | {offer.content}"
        return None


clipboard_sense = ClipboardSenseController()
