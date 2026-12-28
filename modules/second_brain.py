"""[Модуль] Второй мозг: сжатие истории диалога и перенос фактов в memory.json."""

import re
import threading
from typing import Any, Callable

from config import DEEPSEEK_URL, SECOND_BRAIN_EVERY
from core.memory import format_memory_block, merge_facts
from core.module_manager import is_module_enabled
from core.prompts import build_second_brain_prompt
from core.settings import load_settings

MODULE_META = {
    "id": "second_brain",
    "title": "Второй мозг",
    "description": "Раз в 50/75/100 ответов сжимает историю чата, открывает чистый диалог и переносит факты в память.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Второй мозг",
    "guide_body": (
        "Чтобы длинный чат в DeepSeek не тормозил, «Второй мозг» периодически открывает вторую вкладку, "
        "делает краткую выжимку диалога, переносит новые факты в memory.json и начинает свежую переписку "
        "без потери контекста."
    ),
    "settings": [
        {
            "key": "second_brain_every",
            "label": "Запускать Второй мозг каждые",
            "type": "choice",
            "default": 75,
            "options": [(50, "50 ответов"), (75, "75 ответов"), (100, "100 ответов")],
        }
    ],
}

_RE_SUMMARY = re.compile(
    r"===\s*SUMMARY\s*===\s*(.*?)(?====\s*NEW_FACTS\s*===|$)",
    flags=re.IGNORECASE | re.DOTALL,
)
_RE_NEW_FACTS = re.compile(
    r"===\s*NEW_FACTS\s*===\s*(.*)$",
    flags=re.IGNORECASE | re.DOTALL,
)
_RE_BULLET = re.compile(r"^[\-\*•\d\.\)\s]+")
_NO_FACTS_MARKERS = {"нет", "none", "пусто", "-", "—", "новых фактов нет"}

MAX_TRANSCRIPT_CHARS = 24_000


def parse_second_brain_output(raw: str) -> tuple[str, list[str]]:
    """Разбирает ответ Второго мозга на (выжимка_диалога, список_новых_фактов)."""
    text = (raw or "").strip()
    if not text:
        return "", []

    m_sum = _RE_SUMMARY.search(text)
    summary = m_sum.group(1).strip() if m_sum else ""

    facts: list[str] = []
    m_facts = _RE_NEW_FACTS.search(text)
    if m_facts:
        block = m_facts.group(1).strip()
        for line in block.splitlines():
            cleaned = _RE_BULLET.sub("", line).strip()
            if not cleaned:
                continue
            if cleaned.lower().rstrip(".!") in _NO_FACTS_MARKERS:
                continue
            if len(cleaned) >= 4:
                facts.append(cleaned)

    # Если модель не поставила заголовки, считаем весь ответ выжимкой
    if not summary and not m_facts:
        summary = text

    return summary, facts


class SecondBrainManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._transcript: list[tuple[str, str]] = []
        self._reply_count: int = 0
        self._running: bool = False

    def get_interval(self) -> int:
        saved = load_settings().get("second_brain_every", SECOND_BRAIN_EVERY)
        try:
            val = int(saved)
            return val if val in (50, 75, 100) else SECOND_BRAIN_EVERY
        except Exception:
            return SECOND_BRAIN_EVERY

    @property
    def reply_count(self) -> int:
        with self._lock:
            return self._reply_count

    def record_turn(self, role: str, text: str) -> None:
        """Записывает реплику в локальный буфер диалога (role: 'Пользователь' или имя помощницы)."""
        clean = (text or "").strip()
        if not clean:
            return
        with self._lock:
            self._transcript.append((role, clean[:1200]))
            if role != "Пользователь":
                self._reply_count += 1
            if len(self._transcript) > 260:
                self._transcript = self._transcript[-260:]

    def reset_buffer(self, seed_summary: str = "") -> None:
        with self._lock:
            self._reply_count = 0
            self._transcript.clear()
            if seed_summary.strip():
                self._transcript.append(("Краткий итог прошлого чата", seed_summary.strip()))

    def should_trigger(self) -> bool:
        if not is_module_enabled("second_brain"):
            return False
        with self._lock:
            if self._running:
                return False
            return self._reply_count >= self.get_interval()

    def build_transcript_text(self) -> str:
        with self._lock:
            lines = [f"{role}: {msg}" for role, msg in self._transcript]
        joined = "\n".join(lines)
        if len(joined) > MAX_TRANSCRIPT_CHARS:
            joined = "...[начало обрезано]...\n" + joined[-MAX_TRANSCRIPT_CHARS:]
        return joined

    def run_optimization(
        self,
        browser_context: Any,
        ask_on_page: Callable[[Any, str], str],
    ) -> tuple[bool, str, int]:
        """
        Открывает вторую вкладку DeepSeek, прогоняет через неё историю чата,
        сохраняет новые факты в memory.json и возвращает (ok, summary, added_facts_count).
        """
        if not browser_context:
            return False, "", 0

        with self._lock:
            if self._running:
                return False, "", 0
            self._running = True

        second_page = None
        try:
            transcript = self.build_transcript_text()
            if not transcript:
                return False, "", 0

            current_memory = format_memory_block().strip()
            prompt = build_second_brain_prompt(transcript, current_memory)

            print("[SecondBrain] Открываю второе окно DeepSeek для оптимизации диалога...")
            second_page = browser_context.new_page()
            second_page.goto(DEEPSEEK_URL, wait_until="domcontentloaded", timeout=45_000)

            raw_reply = ask_on_page(second_page, prompt)
            summary, new_facts = parse_second_brain_output(raw_reply)

            added_count = merge_facts(new_facts) if new_facts else 0
            if summary:
                self.reset_buffer(seed_summary=summary)
                print(
                    f"[SecondBrain] Готово! Выжимка: {len(summary)} симв., "
                    f"новых фактов в memory.json: {added_count}."
                )
                return True, summary, added_count

            print("[SecondBrain] Не удалось получить выжимку от Второго мозга.")
            return False, "", added_count
        except Exception as e:
            print(f"[SecondBrain] Ошибка оптимизации: {e}")
            return False, "", 0
        finally:
            if second_page is not None:
                try:
                    second_page.close()
                except Exception:
                    pass
            with self._lock:
                self._running = False