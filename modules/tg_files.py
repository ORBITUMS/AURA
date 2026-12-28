"""[Модуль] Поиск и отправка файлов с ПК в Telegram по примерному описанию."""

import os
from pathlib import Path
import re

from config import BASE_DIR, MEMORY_FILE, MEMORY_OLD_FILE, NOTES_FILE, SETTINGS_FILE, TIMERS_FILE

MODULE_META = {
    "id": "tg_files",
    "title": "Отправка файлов в Telegram",
    "description": "Ищет нужный файл на ПК по примерному описанию и отправляет его в указанный чат Telegram.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Отправка файлов в Telegram",
    "guide_body": (
        "Попроси отправить файл в любой чат — можно даже примерно, без точного пути! "
        "Например: «отправь Даше конспект по охране труда» или «скинь фото кота в чат ...». "
        "Помощница сама поищет подходящие файлы на Рабочем столе, в Документах, Загрузках, Изображениях и памяти, "
        "выберет нужный и отправит его в Telegram (доступно только хозяину)."
    ),
}

_RE_WORD = re.compile(r"[а-яёa-z0-9]{2,}", flags=re.IGNORECASE)
_STOP_WORDS = {
    "отправь", "скинь", "перешли", "кинь", "файл", "документ", "в", "на", "по",
    "для", "мне", "мой", "моя", "моё", "мои", "с", "из", "чат", "телеграм", "тг",
    "пожалуйста", "этот", "тот", "какой", "нибудь", "там", "где", "лежит",
}

_SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules", ".cache",
    "browser_profile", ".idea", ".vscode", "AppData",
}

_EXT_HINTS: dict[tuple[str, ...], set[str]] = {
    ("фото", "фотк", "картин", "изображ", "скрин", "пикч", "обои", "png", "jpg", "jpeg", "img"): {
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    },
    ("видео", "ролик", "клип", "видос", "mp4", "mkv"): {
        ".mp4", ".mkv", ".mov", ".webm", ".avi",
    },
    ("музык", "трек", "песн", "аудио", "голос", "звук", "mp3", "wav"): {
        ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".opus",
    },
    ("архив", "зип", "рар", "zip", "rar", "7z"): {
        ".zip", ".rar", ".7z", ".tar", ".gz",
    },
    ("пдф", "pdf", "конспект", "доклад", "реферат", "курсов", "диплом", "книг", "ворд", "docx", "текст", "txt"): {
        ".pdf", ".docx", ".doc", ".txt", ".md", ".rtf", ".odt",
    },
    ("таблиц", "эксел", "excel", "xlsx", "csv"): {
        ".xlsx", ".xls", ".csv",
    },
    ("презентац", "слайд", "pptx"): {
        ".pptx", ".ppt",
    },
    ("код", "скрипт", "python", "питон", "json"): {
        ".py", ".js", ".ts", ".cpp", ".c", ".java", ".go", ".json", ".html", ".css",
    },
}

_BUILTIN_FILES: dict[str, Path] = {
    "memory.json": MEMORY_FILE,
    "память": MEMORY_FILE,
    "memory_old.json": MEMORY_OLD_FILE,
    "архив памяти": MEMORY_OLD_FILE,
    "notes.json": NOTES_FILE,
    "заметки": NOTES_FILE,
    "timers.json": TIMERS_FILE,
    "settings.json": SETTINGS_FILE,
}


def _human_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} КБ"
    return f"{num_bytes / (1024 * 1024):.1f} МБ"


def _extract_tokens(query: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in _RE_WORD.findall((query or "").lower()):
        if raw in _STOP_WORDS or raw in seen:
            continue
        seen.add(raw)
        stem = raw[:5] if len(raw) >= 6 else (raw[:4] if len(raw) >= 4 else raw)
        out.append((raw, stem))
    return out


def _detect_preferred_exts(query: str) -> set[str]:
    low = (query or "").lower()
    exts: set[str] = set()
    for keys, ext_set in _EXT_HINTS.items():
        if any(k in low for k in keys):
            exts.update(ext_set)
    return exts


def _iter_search_roots() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "Рабочий стол",
        home / "Downloads",
        home / "Загрузки",
        home / "Documents",
        home / "Документы",
        home / "Pictures",
        home / "Изображения",
        home / "Videos",
        home / "Видео",
        home / "Music",
        home / "Музыка",
        BASE_DIR,
    ]
    roots: list[Path] = []
    seen: set[Path] = set()
    for p in candidates:
        try:
            rp = p.resolve()
        except Exception:
            continue
        if rp.is_dir() and rp not in seen:
            seen.add(rp)
            roots.append(rp)
    return roots


def _walk_limited(root: Path, max_depth: int = 2, max_files: int = 600):
    count = 0
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack and count < max_files:
        cur, depth = stack.pop()
        try:
            entries = list(cur.iterdir())
        except Exception:
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in _SKIP_DIRS:
                continue
            try:
                if entry.is_file():
                    yield entry
                    count += 1
                    if count >= max_files:
                        return
                elif entry.is_dir() and depth < max_depth:
                    stack.append((entry, depth + 1))
            except Exception:
                continue


def search_files_on_pc(query: str, max_results: int = 8) -> list[tuple[Path, int]]:
    """
    Ищет файлы на ПК по точному пути, сохранённым путям в памяти или примерному описанию.
    Возвращает [(Path, score)], отсортированные по релевантности и дате изменения.
    """
    clean = (query or "").strip().strip("\"'«»<>")
    if not clean:
        return []

    # 1. Точный путь на диске
    expanded = Path(os.path.expandvars(clean)).expanduser()
    if expanded.is_file():
        return [(expanded.resolve(), 100)]

    rel = BASE_DIR / clean
    if rel.is_file():
        return [(rel.resolve(), 100)]

    low = clean.lower()
    if low in _BUILTIN_FILES and _BUILTIN_FILES[low].is_file():
        return [(_BUILTIN_FILES[low].resolve(), 100)]

    tokens = _extract_tokens(clean)
    pref_exts = _detect_preferred_exts(clean)

    scored: dict[Path, tuple[int, float]] = {}

    # 2. Проверяем сохранённые пути в memory.json
    try:
        from core.memory import find_saved_paths

        for _idx, _fact, sp in find_saved_paths(clean, max_results=5):
            cand = Path(os.path.expandvars(sp)).expanduser()
            if cand.is_file():
                rp = cand.resolve()
                scored[rp] = (50, rp.stat().st_mtime)
    except Exception:
        pass

    # 3. Сканируем стандартные папки пользователя
    for root in _iter_search_roots():
        for fpath in _walk_limited(root, max_depth=2, max_files=500):
            try:
                rp = fpath.resolve()
            except Exception:
                continue
            name_low = rp.name.lower()
            parent_low = rp.parent.name.lower()
            ext_low = rp.suffix.lower()

            score = 0
            if low == name_low or low == rp.stem.lower():
                score += 40
            elif len(low) >= 4 and low in name_low:
                score += 18

            for full_w, stem in tokens:
                if full_w in name_low:
                    score += 6
                elif len(stem) >= 4 and stem in name_low:
                    score += 3
                elif full_w in parent_low:
                    score += 2

            if pref_exts and ext_low in pref_exts:
                score += 4 if score > 0 else 2

            if score > 0:
                try:
                    mtime = rp.stat().st_mtime
                except Exception:
                    mtime = 0.0
                prev = scored.get(rp)
                if prev is None or score > prev[0]:
                    scored[rp] = (score, mtime)

    ranked = sorted(scored.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))
    return [(path, meta[0]) for path, meta in ranked[:max_results]]


def format_candidates_for_llm(query: str, candidates: list[tuple[Path, int]]) -> str:
    if not candidates:
        return f"По запросу «{query}» на ПК не найдено подходящих файлов."
    lines = [f"Найденные файлы на ПК по запросу «{query}» (выбери нужный и отправь через [TG_FILE: ИмяЧата | полный_путь]):"]
    for idx, (path, _score) in enumerate(candidates, start=1):
        try:
            size_str = _human_size(path.stat().st_size)
        except Exception:
            size_str = "?"
        lines.append(f"#{idx}. {path.name} ({size_str}, папка: {path.parent.name}) -> {path}")
    return "\n".join(lines)
