"""[Модуль] Таймеры/напоминалки без DeepSeek и менеджер заметок/дел."""

from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any

from config import NOTES_FILE, TIMERS_FILE
from core.prompts import get_timer_done_phrase

MODULE_META = {
    "id": "timers_notes",
    "title": "Таймеры, напоминалки и заметки",
    "description": "Локальные таймеры без DeepSeek, список дел на день и напоминания раз в час.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Таймеры и заметки",
    "guide_body": (
        "Примеры: «поставь таймер на 5 минут пельмени», «запиши дело сдать лабу», «покажи мои дела». "
        "Таймеры тикают локально без запросов к DeepSeek, а о невыполненных делах она мягко напомнит раз в час."
    ),
    "settings": [
        {
            "key": "notes_ping_minutes",
            "label": "Напоминать о делах каждые",
            "type": "choice",
            "default": 60,
            "options": [(15, "15 минут"), (30, "30 минут"), (60, "60 минут"), (120, "120 минут")],
        }
    ],
}

_lock = threading.Lock()
_RE_PART = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(h|hr|hrs|ч|час\w*|m|min|мин\w*|s|sec|сек\w*)?",
    flags=re.IGNORECASE,
)


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [x for x in raw if isinstance(x, dict)]
    except Exception as e:
        print(f"[TimersNotes] Ошибка чтения {path.name}: {e}")
    return []


def parse_duration_seconds(raw: str) -> tuple[int, str]:
    """Парсит строку времени ('5', '10m', '30s', '1ч 20м') -> (секунды, читаемая строка)."""
    text = raw.strip().lower()
    if not text:
        return 0, ""

    total_sec = 0.0
    matched_any = False
    for m in _RE_PART.finditer(text):
        num_str = m.group(1).replace(",", ".")
        unit = (m.group(2) or "").lower()
        try:
            val = float(num_str)
        except ValueError:
            continue
        matched_any = True
        if unit.startswith(("h", "ч")):
            total_sec += val * 3600
        elif unit.startswith(("s", "с")):
            total_sec += val
        else:
            total_sec += val * 60

    if not matched_any:
        return 0, ""

    sec = max(1, min(86_400 * 7, int(round(total_sec))))
    return sec, format_duration(sec)


def format_duration(seconds: int) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts: list[str] = []
    if h:
        parts.append(f"{h} ч")
    if m:
        parts.append(f"{m} мин")
    if s and not h:
        parts.append(f"{s} сек")
    return " ".join(parts) or "0 сек"


def add_timer(duration_raw: str, label: str = "") -> tuple[bool, str]:
    seconds, readable = parse_duration_seconds(duration_raw)
    if seconds <= 0:
        return False, f"Не смогла понять время таймера: «{duration_raw}»."

    clean_label = label.strip() or "Напоминалка"
    now = time.time()
    entry = {
        "id": int(now * 1000),
        "label": clean_label,
        "duration_str": readable,
        "created_at": now,
        "end_ts": now + seconds,
    }

    with _lock:
        timers = _read_json(TIMERS_FILE)
        timers.append(entry)
        _write_json_atomic(TIMERS_FILE, timers)

    print(f"[Timer] Поставлен таймер «{clean_label}» на {readable}")
    return True, f"Поставила таймер «{clean_label}» на {readable}."


def list_active_timers() -> list[dict[str, Any]]:
    now = time.time()
    with _lock:
        return [t for t in _read_json(TIMERS_FILE) if float(t.get("end_ts", 0)) > now]


def poll_due_timers() -> list[tuple[str, str]]:
    """Вызывается по таймеру из UI (раз в 1-2 сек). Возвращает [(emotion, text), ...] для сработавших."""
    now = time.time()
    due: list[dict[str, Any]] = []
    with _lock:
        timers = _read_json(TIMERS_FILE)
        if not timers:
            return []
        remaining: list[dict[str, Any]] = []
        for t in timers:
            if float(t.get("end_ts", 0)) <= now:
                due.append(t)
            else:
                remaining.append(t)
        if due:
            _write_json_atomic(TIMERS_FILE, remaining)

    messages: list[tuple[str, str]] = []
    for t in due:
        label = str(t.get("label", "Напоминалка"))
        dur_str = str(t.get("duration_str", "время"))
        emo, phrase = get_timer_done_phrase(label, dur_str)
        print(f"[Timer] Сработал: «{label}» ({dur_str})")
        messages.append((emo, phrase))
    return messages


def load_notes() -> list[dict[str, Any]]:
    with _lock:
        return _read_json(NOTES_FILE)


def add_note(text: str) -> tuple[bool, str]:
    clean = text.strip()
    if not clean:
        return False, "Пустая заметка не добавлена."
    with _lock:
        notes = _read_json(NOTES_FILE)
        if any(not n.get("done") and str(n.get("text", "")).lower() == clean.lower() for n in notes):
            return False, f"Заметка «{clean}» уже есть в списке."
        notes.append(
            {
                "text": clean,
                "done": False,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
        )
        _write_json_atomic(NOTES_FILE, notes)
        num = len(notes)
    print(f"[Notes] + #{num}: {clean}")
    return True, f"Записала дело #{num}: {clean}"


def complete_note(index: int) -> tuple[bool, str]:
    with _lock:
        notes = _read_json(NOTES_FILE)
        idx = index - 1
        if not (0 <= idx < len(notes)):
            return False, f"Нет заметки с номером #{index}."
        notes[idx]["done"] = True
        title = str(notes[idx].get("text", ""))
        _write_json_atomic(NOTES_FILE, notes)
    print(f"[Notes] ✓ #{index}: {title}")
    return True, f"Отметила выполненным #{index}: {title}"


def delete_note(index: int) -> tuple[bool, str]:
    with _lock:
        notes = _read_json(NOTES_FILE)
        idx = index - 1
        if not (0 <= idx < len(notes)):
            return False, f"Нет заметки с номером #{index}."
        removed = notes.pop(idx)
        title = str(removed.get("text", ""))
        _write_json_atomic(NOTES_FILE, notes)
    print(f"[Notes] - #{index}: {title}")
    return True, f"Удалила заметку #{index}: {title}"


def clear_done_notes() -> int:
    with _lock:
        notes = _read_json(NOTES_FILE)
        active = [n for n in notes if not n.get("done")]
        removed = len(notes) - len(active)
        if removed:
            _write_json_atomic(NOTES_FILE, active)
        return removed


def has_active_notes() -> bool:
    return any(not n.get("done") for n in load_notes())


def format_notes_block(only_active: bool = False) -> str:
    notes = load_notes()
    lines: list[str] = []
    for i, n in enumerate(notes, start=1):
        done = bool(n.get("done", False))
        if only_active and done:
            continue
        mark = "[✓]" if done else "[ ]"
        created = n.get("created_at", "")
        suffix = f" ({created})" if created else ""
        lines.append(f"#{i} {mark} {n.get('text', '')}{suffix}")
    if not lines:
        return "Список заметок/дел пуст."
    return "Заметки и дела пользователя:\n" + "\n".join(lines)
