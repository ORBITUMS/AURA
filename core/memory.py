from datetime import datetime
import json
from pathlib import Path
import threading
from typing import Any

from config import MEMORY_FILE, MEMORY_OLD_FILE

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


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _write_atomic(data: list[str]) -> None:
    global _last_synced_mtime
    _write_json_atomic(MEMORY_FILE, data)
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


def _read_archives_unlocked() -> list[dict[str, Any]]:
    if not MEMORY_OLD_FILE.exists():
        return []
    try:
        raw = json.loads(MEMORY_OLD_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        if raw and all(isinstance(x, str) for x in raw):
            return [{"archived_at": "legacy", "facts": [x.strip() for x in raw if x.strip()]}]
        snapshots: list[dict[str, Any]] = []
        for entry in raw:
            if isinstance(entry, dict) and isinstance(entry.get("facts"), list):
                facts = [str(x).strip() for x in entry["facts"] if str(x).strip()]
                if facts:
                    snapshots.append(
                        {
                            "archived_at": str(entry.get("archived_at", "unknown")),
                            "facts": facts,
                        }
                    )
        return snapshots
    except Exception as e:
        print(f"[Memory] Ошибка чтения memory_old.json: {e}")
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


def load_archives() -> list[dict[str, Any]]:
    with _lock:
        return _read_archives_unlocked()


def mark_memory_synced() -> None:
    global _last_synced_mtime
    _last_synced_mtime = _get_mtime()


def was_modified_externally() -> bool:
    """True только если пользователь сам отредактировал memory.json на диске."""
    if _last_synced_mtime < 0:
        return False
    return abs(_get_mtime() - _last_synced_mtime) > 1e-6


def _trim_to_limit(data: list[str]) -> list[str]:
    if len(data) <= MAX_FACTS:
        return data
    pinned = [x for x in data if x in DEFAULT_TEMPLATE]
    others = [x for x in data if x not in DEFAULT_TEMPLATE]
    keep_others = max(0, MAX_FACTS - len(pinned))
    return pinned + others[-keep_others:]


def add_fact(fact: str) -> bool:
    clean = fact.strip()
    if not clean:
        return False
    with _lock:
        data = _ensure_unlocked()
        if any(x.lower() == clean.lower() for x in data):
            return False

        data = _trim_to_limit(data + [clean])
        _write_atomic(data)
        print(f"[Memory] + Добавила (#{len(data)}): {clean}")
        return True


def merge_facts(new_facts: list[str]) -> int:
    """Пакетно добавляет новые факты без дублей (для модуля «Второй мозг»)."""
    with _lock:
        data = _ensure_unlocked()
        existing_low = {x.lower() for x in data}
        added = 0
        for raw in new_facts:
            clean = str(raw).strip()
            if not clean or clean.lower() in existing_low:
                continue
            data.append(clean)
            existing_low.add(clean.lower())
            added += 1
        if added:
            data = _trim_to_limit(data)
            _write_atomic(data)
            print(f"[Memory] + Пакетно добавлено фактов: {added}")
        return added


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


def archive_and_reset_memory() -> tuple[int, int]:
    """Сохраняет текущий memory.json в memory_old.json и создаёт новый memory.json из шаблона."""
    with _lock:
        current = _read_list_unlocked()
        archived_count = 0

        if current and current != DEFAULT_TEMPLATE:
            archives = _read_archives_unlocked()
            if not archives or archives[-1]["facts"] != current:
                snapshot = {
                    "archived_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "facts": list(current),
                }
                archives.append(snapshot)
                _write_json_atomic(MEMORY_OLD_FILE, archives)
                archived_count = len(current)
                print(f"[Memory] Архив обновлён: сохранено {archived_count} записей в {MEMORY_OLD_FILE.name}")
            else:
                print(f"[Memory] Такой снимок уже есть в {MEMORY_OLD_FILE.name} — пропуск дубля.")

        fresh = list(DEFAULT_TEMPLATE)
        _write_atomic(fresh)
        print(f"[Memory] Создан новый memory.json ({len(fresh)} базовых записей).")
        return archived_count, len(fresh)


def restore_last_archive() -> int:
    """Восстанавливает последний снимок из memory_old.json в memory.json."""
    with _lock:
        archives = _read_archives_unlocked()
        if not archives:
            return 0
        restored = _trim_to_limit(list(archives[-1]["facts"]))
        _write_atomic(restored)
        print(f"[Memory] Восстановлено {len(restored)} записей из архива ({archives[-1]['archived_at']}).")
        return len(restored)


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