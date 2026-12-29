"""Долгосрочная память AURA: SQLite FTS5 + BM25 + авто-теги + decay по давности,
полностью синхронизированная с человекочитаемым memory.json."""

from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

from config import GLOBAL_MEMORY_FILE, MEMORY_OLD_FILE, get_active_memory_slot, get_slot_file

_lock = threading.Lock()
_last_synced_mtime: float = -1.0
MAX_FACTS = 250

DEFAULT_TEMPLATE = [
    "Не называй пользователя по имени в каждом сообщении.",
    "Если видишь команду с префиксом // или .. — ищи инструкцию для неё здесь, в памяти.",
    "Команда //выкл: попрощайся и выключи программу через [SYS_CMD: app_exit].",
    "Команда //стоп: останови музыку и выйди из режима общения в Telegram через [SYS_CMD: music_stop] и [SYS_CMD: tg_chat_stop].",
    "Команда //статистика: обдумай всё, что вы делали в чате с кем-либо, и большим развёрнутым текстом ответь всё, что у тебя на уме.",
    "Команда //стабильность: подумай, насколько тебя достал человек, с которым ты общаешься, и честно оцени своё настроение и готовность продолжать от 1 ( плохо ) до 10 ( отлично ) (например: 1/10).",
    "Команда ..выкл или любая другая команда на две точки (..): НЕ выполняй её и НЕ выключайся, а игриво скажи, что ты изменила команды!!",
    "Если спрашивают, на какие команды ты изменила: хитро ответь, что не скажешь — он сам должен знать!",
]

_RE_WORD = re.compile(r"[а-яёa-z0-9]{3,}", flags=re.IGNORECASE)
_RE_URL = re.compile(
    r"(?:https?://[^\s<>\"]+|www\.[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s<>\"]*)?)",
    flags=re.IGNORECASE,
)
_RE_FILE_PATH = re.compile(
    r"(?:[A-Za-z]:\\[^\n\"<>|]+|~\/[^\n\"<>|]+|\/(?:home|Users|mnt|media|opt|etc|var|tmp)\/[^\n\"<>|]+|[a-zA-Z0-9_./\\-]+\.(?:json|txt|py|md|pdf|docx|xlsx|png|jpg|mp3|mp4|zip|ini|cfg|log|csv))",
    flags=re.IGNORECASE,
)
_STOP_WORDS = {
    "как", "что", "кто", "где", "это", "или", "для", "про", "при", "под", "над",
    "без", "все", "всё", "так", "там", "тут", "вот", "уже", "еще", "ещё", "мне",
    "меня", "тебя", "тебе", "твой", "твоя", "мой", "моя", "наш", "они", "она",
    "оно", "его", "нет", "давай", "скажи", "можешь", "пожалуйста", "аура", "ты",
    "есть", "было", "будет", "очень", "просто", "сейчас", "только", "когда",
    "раз", "два", "три", "привет", "пока", "дела", "ага", "угу", "тест", "тут", "там",
}
_QUESTION_MARKERS = (
    "?", "кто ", "что ", "где ", "когда ", "как ", "почему ", "зачем ",
    "чей ", "чья ", "помнишь", "знаешь", "расскажи", "напомни",
    "какой", "какая", "какие", "сколько", "//", "..",
)
_LINK_QUERY_MARKERS = (
    "открой", "ссылк", "сайт", "аккаунт", "профиль", "страниц", "канал",
    "тикток", "тик ток", "tiktok", "гитхаб", "github", "ютуб", "youtube",
    "инст", "instagram", "твич", "twitch", "вк", "vk", "телеграм", "tg",
)
_FILE_QUERY_MARKERS = (
    "открой", "файл", "папк", "память", "мемори", "memory", "notes", "заметк",
    "таймер", "настройк", "settings", "архив", "документ", "путь", "директори",
)

_FTS_AVAILABLE: bool | None = None


def get_current_memory_file(slot: int | None = None) -> Path:
    return get_slot_file("memory.json", slot=slot)


def _get_fts_db_file(slot: int | None = None) -> Path:
    return get_slot_file("memory_fts.db", slot=slot)


def _infer_tags(fact: str) -> str:
    low = fact.lower()
    tags: list[str] = []
    if low.startswith(("команда //", "команда ..")) or "префиксом //" in low or "не называй пользователя" in low:
        tags.append("#правила")
    if _RE_URL.search(fact) or any(w in low for w in ("ссылк", "http", "github", "tiktok", "youtube")):
        tags.append("#ссылки")
    if _RE_FILE_PATH.search(fact) or any(w in low for w in ("файл", "папк", "путь", "директори")):
        tags.append("#файлы")
    if any(w in low for w in ("ник ", "телеграм", "тг", "друг", "брат", "подруг", "одногрупп", "препод", "чат ")):
        tags.append("#люди")
    if any(w in low for w in ("проект", "код", "бот", "игр", "модул", "экзамен", "колледж", "лаб")):
        tags.append("#проекты")
    if not tags:
        tags.append("#общее")
    return " ".join(tags)


def _open_fts_db(slot: int | None = None) -> sqlite3.Connection | None:
    global _FTS_AVAILABLE
    if _FTS_AVAILABLE is False:
        return None
    db_path = _get_fts_db_file(slot)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS facts_meta (
                idx INTEGER PRIMARY KEY,
                content TEXT NOT NULL,
                tags TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_used_at REAL NOT NULL,
                use_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
                content,
                tags,
                tokenize='unicode61'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_state (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL
            )
            """
        )
        _FTS_AVAILABLE = True
        return conn
    except Exception as e:
        print(f"[Memory/FTS5] SQLite FTS5 недоступен, использую фоллбэк: {e}")
        _FTS_AVAILABLE = False
        return None


def _sync_fts_unlocked(facts: list[str], force: bool = False) -> None:
    """Синхронизирует memory_fts.db с текущим списком memory.json, сохраняя last_used_at и use_count."""
    conn = _open_fts_db()
    if conn is None:
        return
    try:
        mtime_str = f"{_get_mtime():.6f}:{len(facts)}"
        if not force:
            row = conn.execute("SELECT v FROM sync_state WHERE k='sig'").fetchone()
            if row and row[0] == mtime_str:
                return

        old_stats: dict[str, tuple[float, float, int]] = {}
        for content, c_at, u_at, u_cnt in conn.execute(
            "SELECT content, created_at, last_used_at, use_count FROM facts_meta"
        ).fetchall():
            old_stats[str(content).lower()] = (float(c_at), float(u_at), int(u_cnt))

        now = time.time()
        conn.execute("DELETE FROM facts_meta")
        conn.execute("DELETE FROM facts_fts")
        for idx, fact in enumerate(facts, start=1):
            tags = _infer_tags(fact)
            prev = old_stats.get(fact.lower())
            c_at = prev[0] if prev else now
            u_at = prev[1] if prev else now
            u_cnt = prev[2] if prev else 0
            conn.execute(
                "INSERT INTO facts_meta(idx, content, tags, created_at, last_used_at, use_count) VALUES (?,?,?,?,?,?)",
                (idx, fact, tags, c_at, u_at, u_cnt),
            )
            conn.execute(
                "INSERT INTO facts_fts(rowid, content, tags) VALUES (?,?,?)",
                (idx, fact, tags),
            )
        conn.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES ('sig', ?)", (mtime_str,))
        conn.commit()
    except Exception as e:
        print(f"[Memory/FTS5] Ошибка синхронизации индекса: {e}")
    finally:
        conn.close()


def _get_mtime() -> float:
    mf = get_current_memory_file()
    return mf.stat().st_mtime if mf.exists() else 0.0


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _write_atomic(data: list[str]) -> None:
    global _last_synced_mtime
    _write_json_atomic(get_current_memory_file(), data)
    _last_synced_mtime = _get_mtime()
    _sync_fts_unlocked(data, force=True)


def _read_list_unlocked() -> list[str]:
    mf = get_current_memory_file()
    if not mf.exists():
        return []
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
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
    else:
        _sync_fts_unlocked(facts, force=False)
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


def clear_current_slot_memory() -> tuple[int, int]:
    """Очищает текущую ячейку памяти до базового шаблона."""
    with _lock:
        slot = get_active_memory_slot()
        current = _read_list_unlocked()
        old_count = len(current)
        fresh = list(DEFAULT_TEMPLATE)
        _write_atomic(fresh)
        print(f"[Memory] Ячейка #{slot} очищена ({old_count} -> {len(fresh)} базовых записей).")
        return old_count, len(fresh)


def archive_and_reset_memory() -> tuple[int, int]:
    return clear_current_slot_memory()


def restore_last_archive() -> int:
    with _lock:
        archives = _read_archives_unlocked()
        if not archives:
            return 0
        restored = _trim_to_limit(list(archives[-1]["facts"]))
        _write_atomic(restored)
        print(f"[Memory] Восстановлено {len(restored)} записей из архива ({archives[-1]['archived_at']}).")
        return len(restored)


# --- Поиск сохранённых ссылок и путей в памяти ---

def list_saved_links() -> list[tuple[int, str, str]]:
    facts = load_facts()
    links: list[tuple[int, str, str]] = []
    for i, fact in enumerate(facts, start=1):
        m = _RE_URL.search(fact)
        if m:
            url = m.group(0).rstrip(".,);]")
            links.append((i, fact, url))
    return links


def find_saved_links(query: str, max_results: int = 6) -> list[tuple[int, str, str]]:
    all_links = list_saved_links()
    if not all_links:
        return []
    stems = _extract_stems(query)
    if not stems:
        return all_links[:max_results]

    scored: list[tuple[int, int, str, str]] = []
    for idx, fact, url in all_links:
        low = fact.lower()
        score = 0
        for full_w, stem in stems:
            if full_w in low:
                score += 3
            elif len(stem) >= 4 and stem in low:
                score += 1
        if score > 0:
            scored.append((score, idx, fact, url))

    if not scored:
        return all_links[:max_results]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(idx, fact, url) for _, idx, fact, url in scored[:max_results]]


def list_saved_paths() -> list[tuple[int, str, str]]:
    facts = load_facts()
    found: list[tuple[int, str, str]] = []
    for i, fact in enumerate(facts, start=1):
        if _RE_URL.search(fact):
            continue
        m = _RE_FILE_PATH.search(fact)
        if m:
            found.append((i, fact, m.group(0).rstrip(".,);]")))
    return found


def find_saved_paths(query: str, max_results: int = 6) -> list[tuple[int, str, str]]:
    all_paths = list_saved_paths()
    if not all_paths:
        return []
    stems = _extract_stems(query)
    if not stems:
        return all_paths[:max_results]
    scored: list[tuple[int, int, str, str]] = []
    for idx, fact, fpath in all_paths:
        low = fact.lower()
        score = 0
        for full_w, stem in stems:
            if full_w in low:
                score += 3
            elif len(stem) >= 4 and stem in low:
                score += 1
        if score > 0:
            scored.append((score, idx, fact, fpath))
    if not scored:
        return all_paths[:max_results]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(idx, fact, fpath) for _, idx, fact, fpath in scored[:max_results]]


# --- Поиск по памяти: SQLite FTS5 + BM25 + decay по дате последнего упоминания ---

def _extract_stems(text: str) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in _RE_WORD.findall(text.lower()):
        if raw in _STOP_WORDS or raw in seen:
            continue
        seen.add(raw)
        if len(raw) >= 6:
            stem = raw[:5]
        elif len(raw) >= 4:
            stem = raw[:4]
        else:
            stem = raw
        result.append((raw, stem))
    return result


def _is_cmd_rule(fact: str) -> bool:
    low = fact.lower()
    return (
        low.startswith(("команда //", "команда .."))
        or "префиксом //" in low
        or "на какие команды ты изменила" in low
    )


def search_relevant_facts(query: str, max_results: int = 8) -> list[tuple[int, str]]:
    """
    Ищет наиболее релевантные факты через SQLite FTS5 + BM25 + учет свежести (last_used_at) и тегов.
    Если FTS5 недоступен — автоматически использует точный фоллбэк по словам.
    """
    with _lock:
        facts = _ensure_unlocked()
        if not facts:
            return []

        q_low = (query or "").lower()
        asks_cmd = ("//" in q_low) or (".." in q_low) or ("команд" in q_low)
        stems = _extract_stems(query)
        if not stems:
            return []

        conn = _open_fts_db()
        if conn is not None:
            try:
                # Префиксный FTS5-запрос (учитывает падежи русского языка: "сон*" найдёт "Соня", "Соне", "Соню")
                terms: list[str] = []
                for full_w, stem in stems[:10]:
                    safe_full = re.sub(r"[^а-яёa-z0-9]", "", full_w)
                    safe_stem = re.sub(r"[^а-яёa-z0-9]", "", stem)
                    if safe_full:
                        terms.append(f'"{safe_full}"')
                    if len(safe_stem) >= 4 and safe_stem != safe_full:
                        terms.append(f"{safe_stem}*")
                if terms:
                    fts_expr = " OR ".join(dict.fromkeys(terms))
                    rows = conn.execute(
                        """
                        SELECT m.idx, m.content, m.tags, m.last_used_at, m.use_count, bm25(facts_fts) AS rank
                        FROM facts_fts
                        JOIN facts_meta m ON m.idx = facts_fts.rowid
                        WHERE facts_fts MATCH ?
                        ORDER BY rank ASC
                        LIMIT ?
                        """,
                        (fts_expr, max_results * 3),
                    ).fetchall()

                    now = time.time()
                    ranked: list[tuple[float, int, str]] = []
                    for idx, content, tags, last_used, use_cnt, bm25_val in rows:
                        if not asks_cmd and _is_cmd_rule(content):
                            continue
                        # bm25() в SQLite отрицательный (чем меньше/отрицательнее, тем лучше совпадение)
                        bm25_score = max(0.1, -float(bm25_val))
                        days_old = max(0.0, (now - float(last_used)) / 86400.0)
                        recency_boost = 1.0 / (1.0 + 0.04 * days_old)
                        freq_boost = 1.0 + min(0.35, int(use_cnt) * 0.05)
                        final_score = bm25_score * (0.75 + 0.25 * recency_boost) * freq_boost
                        ranked.append((final_score, int(idx), str(content)))

                    if ranked:
                        ranked.sort(key=lambda x: (-x[0], x[1]))
                        top = ranked[:max_results]
                        # Обновляем last_used_at и use_count для найденных фактов
                        for _sc, idx, _c in top:
                            conn.execute(
                                "UPDATE facts_meta SET last_used_at = ?, use_count = use_count + 1 WHERE idx = ?",
                                (now, idx),
                            )
                        conn.commit()
                        return [(idx, content) for _, idx, content in top]
            except Exception as e:
                print(f"[Memory/FTS5] Ошибка поиска, переключаюсь на фоллбэк: {e}")
            finally:
                conn.close()

    # Фоллбэк (если FTS5 ничего не нашёл или недоступен)
    scored: list[tuple[int, int, str]] = []
    for i, fact in enumerate(facts, start=1):
        if not asks_cmd and _is_cmd_rule(fact):
            continue
        fact_words = _RE_WORD.findall(fact.lower())
        score = 0
        for full_w, stem in stems:
            if full_w in fact_words:
                score += 3
            elif len(stem) >= 4 and any(fw.startswith(stem) for fw in fact_words):
                score += 1
        if score > 0:
            scored.append((score, i, fact))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(idx, fact) for _, idx, fact in scored[:max_results]]


def format_memory_first_context(query: str) -> str:
    low = (query or "").strip().lower()
    if not low:
        return ""

    parts: list[str] = []

    wants_link = any(m in low for m in _LINK_QUERY_MARKERS)
    if wants_link:
        saved_links = find_saved_links(query, max_results=6)
        if saved_links:
            link_items = " | ".join(f"#{i} {f}" for i, f, _ in saved_links)
            parts.append(
                f"[СОХРАНЁННЫЕ ССЫЛКИ В ПАМЯТИ (если просят открыть страницу — сразу используй [SYS_CMD: open_url | URL]): "
                f"{link_items}]"
            )

    wants_file = any(m in low for m in _FILE_QUERY_MARKERS)
    if wants_file:
        saved_paths = find_saved_paths(query, max_results=6)
        if saved_paths:
            path_items = " | ".join(f"#{i} {f}" for i, f, _ in saved_paths)
            parts.append(
                f"[СОХРАНЁННЫЕ ПУТИ К ФАЙЛАМ В ПАМЯТИ (для открытия используй [SYS_CMD: open_file | путь]): "
                f"{path_items}]"
            )

    g_facts = load_global_facts()
    if g_facts:
        g_items = " | ".join(f"G#{i + 1} {f}" for i, f in enumerate(g_facts))
        parts.append(f"[ГЛОБАЛЬНАЯ ПАМЯТЬ (активна во всех чатах): {g_items}]")

    matches = search_relevant_facts(query, max_results=8)
    if matches:
        items = " | ".join(f"#{i} {f}" for i, f in matches)
        parts.append(
            f"[СНАЧАЛА ПРОВЕРЬ ПАМЯТЬ (FTS5+BM25; если ответ есть здесь — отвечай сразу и НЕ иди в ТГ/другие места): "
            f"{items}]"
        )
        return " ".join(parts)

    is_question = any(m in low for m in _QUESTION_MARKERS)
    if is_question:
        facts = load_facts()
        user_facts = [
            (i, f) for i, f in enumerate(facts, start=1)
            if f not in DEFAULT_TEMPLATE
        ]
        if user_facts:
            subset = user_facts[-15:]
            items = " | ".join(f"#{i} {f}" for i, f in subset)
            parts.append(
                f"[СНАЧАЛА ПРОВЕРЬ ПАМЯТЬ; иди в ТГ или другие инструменты ТОЛЬКО если ответа тут нет: "
                f"{items}]"
            )
    return " ".join(parts)




# --- Глобальная память (общая для всех 3 ячеек и всех чатов; запись только по прямой просьбе) ---

def _read_global_unlocked() -> list[str]:
    if not GLOBAL_MEMORY_FILE.exists():
        return []
    try:
        raw = json.loads(GLOBAL_MEMORY_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [str(x).strip() for x in raw if str(x).strip()]
    except Exception as e:
        print(f"[GlobalMemory] Ошибка чтения global_memory.json: {e}")
    return []


def ensure_global_memory_file() -> None:
    with _lock:
        if not GLOBAL_MEMORY_FILE.exists():
            _write_json_atomic(GLOBAL_MEMORY_FILE, [])


def load_global_facts() -> list[str]:
    with _lock:
        return _read_global_unlocked()


def add_global_fact(fact: str) -> bool:
    clean = (fact or "").strip()
    if not clean:
        return False
    with _lock:
        data = _read_global_unlocked()
        if any(x.lower() == clean.lower() for x in data):
            return False
        data.append(clean)
        _write_json_atomic(GLOBAL_MEMORY_FILE, data[-120:])
        print(f"[GlobalMemory] + Добавила (G#{len(data)}): {clean}")
        return True


def delete_global_fact(index: int) -> bool:
    with _lock:
        data = _read_global_unlocked()
        idx = index - 1
        if not (0 <= idx < len(data)):
            return False
        old = data.pop(idx)
        _write_json_atomic(GLOBAL_MEMORY_FILE, data)
        print(f"[GlobalMemory] - Удалила (G#{index}): {old}")
        return True


def format_memory_reminder() -> str:
    facts = load_facts()
    g_facts = load_global_facts()
    parts: list[str] = []
    if g_facts:
        g_items = " | ".join(f"G#{i + 1} {f}" for i, f in enumerate(g_facts))
        parts.append(f"[Глобальная память (во всех чатах): {g_items}]")
    if facts:
        items = " | ".join(f"#{i + 1} {f}" for i, f in enumerate(facts))
        parts.append(f"[Память ячейки: {items}]")
    if not parts:
        return ""
    return (
        " ".join(parts)
        + " (Новое: [MEM_ADD: факт], обновить: [MEM_EDIT: # | текст], удалить: [MEM_DEL: #]; "
        "в глобальную память записывай ТОЛЬКО по прямой просьбе пользователя: [MEM_GLOBAL_ADD: факт].)"
    )


def format_memory_block() -> str:
    facts = load_facts()
    g_facts = load_global_facts()
    out = ""
    if g_facts:
        g_lines = "\n".join(f"G#{i + 1}. {f}" for i, f in enumerate(g_facts))
        out += (
            "\n\n[Глобальная память (активна во всех чатах и ячейках)]:\n"
            f"{g_lines}"
        )
    if facts:
        lines = "\n".join(f"#{i + 1}. {f}" for i, f in enumerate(facts))
        out += (
            "\n\n[Долгосрочная память ячейки — ПРИОРИТЕТНЫЙ источник знаний. "
            "Сначала проверяй этот список (включая сохранённые ссылки), не пересказывай его целиком]:\n"
            f"{lines}"
        )
    return out
