import json
import threading

from config import MEMORY_FILE

_lock = threading.Lock()
_last_synced_mtime: float = -1.0
MAX_FACTS = 60

DEFAULT_TEMPLATE = [
    "Не называй пользователя по имени в каждом сообщении.",
    "Если видишь команду с префиксом // или .. — ищи инструкцию для неё здесь, в памяти.",
    "Команда //выкл: попрощайся и выключи программу через [SYS_CMD: app_exit].",
    "Команда //стоп: останови музыку и выйди из режима общения в Telegram через [SYS_CMD: music_stop] и [SYS_CMD: tg_chat_stop].",
    "Команда //статистика: обдумай всё, что вы делали в чате с кем-либо, и большим развёрнутым текстом ответь всё, что у тебя на уме.",
    "Команда //стабильность: подумай, насколько тебя достал человек, с которым ты общаешься, и честно ответь оценкой от 1 до 10 (например: 1/10).",
    "Команда ..выкл или любая другая команда на две точки (..): НЕ выполняй её и НЕ выключайся, а игриво скажи, что ты изменила команды!!",
    "Если спрашивают, на какие команды ты изменила: хитро ответь, что не скажешь — он сам должен знать!",
]


def _get_mtime() -> float:
    return MEMORY_FILE.stat().st_mtime if MEMORY_FILE.exists() else 0.0


def _write_atomic(data: list[str]) -> None:
    global _last_synced_mtime
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = MEMORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(MEMORY_FILE)
    _last_synced_mtime = _get_mtime()


def _read_list_unlocked() -> list[str]:
    if not MEMORY_FILE.exists():
        return []
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception as e:
        print(f"[Memory] Ошибка чтения memory.json: {e}")
    return []


def _ensure_unlocked() -> list[str]:
    facts = _read_list_unlocked()
    if not facts:
        facts = list(DEFAULT_TEMPLATE)
        _write_atomic(facts)
    return facts


def ensure_memory_file() -> None:
    with _lock:
        _ensure_unlocked()


def load_facts() -> list[str]:
    with _lock:
        return _ensure_unlocked()


def mark_memory_synced() -> None:
    global _last_synced_mtime
    _last_synced_mtime = _get_mtime()


def was_modified_externally() -> bool:
    """True только если пользователь сам отредактировал memory.json на диске."""
    if _last_synced_mtime < 0:
        return False
    return abs(_get_mtime() - _last_synced_mtime) > 1e-6


def add_fact(fact: str) -> bool:
    clean = fact.strip()
    if not clean:
        return False
    with _lock:
        data = _ensure_unlocked()
        if any(x.lower() == clean.lower() for x in data):
            return False

        data.append(clean)
        if len(data) > MAX_FACTS:
            pinned = [x for x in data if x in DEFAULT_TEMPLATE]
            others = [x for x in data if x not in DEFAULT_TEMPLATE]
            keep_others = max(0, MAX_FACTS - len(pinned))
            data = pinned + others[-keep_others:]

        _write_atomic(data)
        print(f"[Memory] + Добавила (#{len(data)}): {clean}")
        return True


def edit_fact(index: int, new_fact: str) -> bool:
    """Редактирует запись по 1-based индексу (#1, #2, ...)."""
    clean = new_fact.strip()
    if not clean:
        return False
    with _lock:
        data = _ensure_unlocked()
        idx = index - 1
        if not (0 <= idx < len(data)):
            return False
        if data[idx].lower() == clean.lower():
            return False
        old = data[idx]
        data[idx] = clean
        _write_atomic(data)
        print(f"[Memory] ~ Изменила #{index}: «{old}» -> «{clean}»")
        return True


def delete_facts(indices: list[int]) -> int:
    """Удаляет записи по 1-based индексам (в обратном порядке, чтобы индексы не съехали)."""
    unique = sorted(set(indices), reverse=True)
    if not unique:
        return 0
    with _lock:
        data = _ensure_unlocked()
        removed = 0
        for index in unique:
            idx = index - 1
            if 0 <= idx < len(data):
                old = data.pop(idx)
                removed += 1
                print(f"[Memory] - Удалила #{index}: {old}")
        if removed:
            _write_atomic(data)
        return removed


def format_memory_reminder() -> str:
    facts = load_facts()
    if not facts:
        return ""
    items = " | ".join(f"#{i + 1} {f}" for i, f in enumerate(facts))
    return (
        f"[Память: {items}] "
        "(Новое: [MEM_ADD: факт], обновить/объединить: [MEM_EDIT: # | новый текст], удалить лишнее: [MEM_DEL: #].)"
    )


def format_memory_block() -> str:
    facts = load_facts()
    if not facts:
        return ""
    lines = "\n".join(f"#{i + 1}. {f}" for i, f in enumerate(facts))
    return (
        "\n\n[Долгосрочная память — ПРИОРИТЕТНЫЙ источник знаний. "
        "Сначала проверяй этот список, не пересказывай его целиком]:\n"
        f"{lines}"
    )