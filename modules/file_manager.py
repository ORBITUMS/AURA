"""[Модуль] Управление файлами: поиск, замена текста, перенос/переименование,
собственный реестр путей (file_paths.json), подтверждение «да/нет» без ИИ и AST-проверка самосоздаваемых модулей."""

import ast
from datetime import datetime
import json
from pathlib import Path
import shutil
import threading
import time
from typing import Any, Callable

from config import get_slot_file
from core.memory import add_fact
from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings
from modules.tg_files import search_files_on_pc

MODULE_META = {
    "id": "file_manager",
    "title": "Управление файлами и путями",
    "description": "Поиск файлов, замена текста, перенос/переименование, запоминание путей в собственный JSON, AST-защита и подтверждение «да/нет» без ИИ.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Управление файлами и путями",
    "guide_body": (
        "Модуль хранит запомненные пути и описания файлов в своём отдельном файле file_paths.json (рядом с текущей ячейкой памяти).\n"
        "• Поиск: «найди файл конспект»\n"
        "• Замена текста: «замени в файле ... слово X на Y»\n"
        "• Перенос / переименование: «перемести файл ... в ...»\n"
        "• Самосоздание модулей защищено статическим AST-анализатором от опасных вызовов (os.system, subprocess, shutil.rmtree и др.)."
    ),
}

_lock = threading.Lock()
_pending_op: dict[str, Any] | None = None

_FORBIDDEN_IMPORTS = {"subprocess", "ctypes", "pty", "fcntl", "winreg", "pickle", "marshal"}
_FORBIDDEN_CALL_NAMES = {"eval", "exec", "compile", "__import__"}
_FORBIDDEN_ATTR_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "spawnl"),
    ("os", "spawnv"),
    ("os", "remove"),
    ("os", "unlink"),
    ("os", "rmdir"),
    ("shutil", "rmtree"),
    ("subprocess", "run"),
    ("subprocess", "Popen"),
    ("subprocess", "call"),
    ("subprocess", "check_output"),
    ("subprocess", "check_call"),
}


def ast_security_check(code: str) -> tuple[bool, str]:
    """Лёгкий статический анализ AST: блокирует опасные системные вызовы в сгенерированных LLM модулях."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return False, f"Синтаксическая ошибка: {e}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = (alias.name or "").split(".")[0]
                if root in _FORBIDDEN_IMPORTS:
                    return False, f"Запрещённый импорт «{root}» в автогенерируемом модуле."
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _FORBIDDEN_IMPORTS:
                return False, f"Запрещённый импорт из «{root}» в автогенерируемом модуле."
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALL_NAMES:
                return False, f"Запрещённый вызов «{node.func.id}()» в автогенерируемом модуле."
            if isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                if isinstance(node.func.value, ast.Name):
                    pair = (node.func.value.id, attr)
                    if pair in _FORBIDDEN_ATTR_CALLS:
                        return False, f"Запрещённый вызов «{pair[0]}.{pair[1]}()» в автогенерируемом модуле."
                if attr in ("rmtree", "system", "popen"):
                    return False, f"Запрещённый потенциально опасный метод «.{attr}()»."
    return True, "OK"


def run_with_timeout(fn: Callable[[], Any], timeout_sec: float = 10.0) -> tuple[bool, Any]:
    """Запускает функцию кастомного модуля в изолированном daemon-потоке с таймаутом."""
    result: dict[str, Any] = {"ok": False, "val": None, "err": None}

    def _target() -> None:
        try:
            result["val"] = fn()
            result["ok"] = True
        except Exception as e:
            result["err"] = e

    th = threading.Thread(target=_target, daemon=True)
    th.start()
    th.join(timeout=max(0.5, float(timeout_sec)))
    if th.is_alive():
        return False, f"Таймаут выполнения модуля ({timeout_sec:.1f} сек)."
    if result["err"] is not None:
        return False, f"Ошибка выполнения модуля: {result['err']}"
    return True, result["val"]


def _paths_file() -> Path:
    return get_slot_file("file_paths.json")


def is_confirm_enabled() -> bool:
    return bool(load_settings().get("file_confirm_before_edit", True))


def set_confirm_enabled(enabled: bool) -> None:
    update_settings(file_confirm_before_edit=bool(enabled))


def load_saved_file_paths() -> list[dict[str, str]]:
    with _lock:
        p = _paths_file()
        if not p.exists():
            return []
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [x for x in raw if isinstance(x, dict) and x.get("path")]
        except Exception as e:
            print(f"[FileManager] Ошибка чтения file_paths.json: {e}")
        return []


def remember_file_path(path: str | Path, note: str = "", also_memory: bool = True) -> None:
    """Сохраняет путь и пояснение в собственный file_paths.json модуля (и опционально в memory.json)."""
    resolved = str(Path(path).expanduser().resolve())
    clean_note = (note or Path(resolved).name).strip()
    with _lock:
        p = _paths_file()
        items = []
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    items = [x for x in raw if isinstance(x, dict)]
            except Exception:
                items = []
        items = [x for x in items if str(x.get("path", "")) != resolved]
        items.append({
            "path": resolved,
            "note": clean_note,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        items = items[-80:]
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)

    if also_memory:
        try:
            add_fact(f"Файл «{clean_note}»: {resolved}")
        except Exception:
            pass


def format_saved_paths_hint(query: str = "", limit: int = 8) -> str:
    items = load_saved_file_paths()
    if not items:
        return ""
    low = (query or "").lower()
    if low:
        matched = [x for x in items if any(w in (x.get("note", "") + " " + x.get("path", "")).lower() for w in low.split() if len(w) >= 3)]
        chosen = matched[:limit] if matched else items[-limit:]
    else:
        chosen = items[-limit:]
    lines = [f"{x.get('note', '')} -> {x.get('path', '')}" for x in chosen]
    return "[Запомненные пути модуля файлов: " + " | ".join(lines) + "]"


def resolve_best_file(query_or_path: str) -> Path | None:
    clean = (query_or_path or "").strip().strip("\"'«»<>")
    if not clean:
        return None
    direct = Path(clean).expanduser()
    if direct.exists():
        return direct.resolve()

    low = clean.lower()
    for item in reversed(load_saved_file_paths()):
        cand = Path(item["path"])
        if cand.exists() and (low in item.get("note", "").lower() or low in cand.name.lower()):
            return cand.resolve()

    found = search_files_on_pc(clean, max_results=3)
    if found:
        return found[0][0].resolve()
    return None


def has_pending_confirmation() -> bool:
    with _lock:
        return _pending_op is not None


def _execute_op(op: dict[str, Any]) -> tuple[bool, str]:
    kind = op.get("kind")
    src = Path(op["src"])
    if not src.exists():
        return False, f"Файл «{src.name}» больше не существует."

    if kind == "replace":
        old_s = str(op.get("old", ""))
        new_s = str(op.get("new", ""))
        if not old_s:
            return False, "Не указан текст для замены."
        try:
            text = src.read_text(encoding="utf-8")
        except Exception as e:
            return False, f"Не удалось прочитать «{src.name}» как текст: {e}"
        if old_s not in text:
            return False, f"Фрагмент «{old_s[:40]}» не найден в файле «{src.name}»."
        count = text.count(old_s)
        updated = text.replace(old_s, new_s)
        src.write_text(updated, encoding="utf-8")
        remember_file_path(src, src.name)
        print(f"[FileManager] Замена в {src.name}: {count} совпад.")
        return True, f"Готово! В файле «{src.name}» заменено совпадений: {count}."

    if kind == "move":
        dst_raw = str(op.get("dst", "")).strip().strip("\"'«»<>")
        if not dst_raw:
            return False, "Не указан путь назначения."
        dst = Path(dst_raw).expanduser()
        if not dst.is_absolute():
            dst = src.parent / dst
        if dst.is_dir():
            dst = dst / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(src), str(dst))
            remember_file_path(dst, dst.name)
            print(f"[FileManager] Перемещён: {src} -> {dst}")
            return True, f"Переместила «{src.name}» → «{dst}»."
        except Exception as e:
            return False, f"Ошибка переноса: {e}"

    if kind == "write":
        try:
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text(str(op.get("content", "")), encoding="utf-8")
            remember_file_path(src, src.name, also_memory=True)
            return True, f"Перезаписала файл «{src.name}»!"
        except Exception as e:
            return False, f"Ошибка записи «{src.name}»: {e}"

    return False, "Неизвестная файловая операция."


def request_file_replace(target: str, old_text: str, new_text: str) -> tuple[bool, str]:
    if not is_module_enabled("file_manager"):
        return False, "Модуль «Управление файлами» выключен в настройках."
    found = resolve_best_file(target)
    if not found:
        return False, f"Не нашла файл «{target}»."
    remember_file_path(found, found.name)
    op = {"kind": "replace", "src": str(found), "old": old_text, "new": new_text}
    if is_confirm_enabled():
        with _lock:
            global _pending_op
            op["_ts"] = time.monotonic()
            _pending_op = op
        return True, f"Нашла файл «{found.name}» ({found}). Это тот файл? Скажи или напиши «да» для замены или «нет» для отмены!"
    return _execute_op(op)


def request_file_move(target: str, destination: str) -> tuple[bool, str]:
    if not is_module_enabled("file_manager"):
        return False, "Модуль «Управление файлами» выключен в настройках."
    found = resolve_best_file(target)
    if not found:
        return False, f"Не нашла файл «{target}»."
    remember_file_path(found, found.name)
    op = {"kind": "move", "src": str(found), "dst": destination}
    if is_confirm_enabled():
        with _lock:
            global _pending_op
            op["_ts"] = time.monotonic()
            _pending_op = op
        return True, f"Нашла файл «{found.name}» ({found}). Переместить его в «{destination}»? Скажи «да» или «нет»!"
    return _execute_op(op)


def handle_confirmation_reply(user_text: str) -> tuple[bool, str] | None:
    """Мгновенно (без LLM) обрабатывает короткий ответ «да» / «нет» на ожидающее изменение файла (TTL 75 сек)."""
    global _pending_op
    with _lock:
        if _pending_op is None:
            return None
        if (time.monotonic() - float(_pending_op.get("_ts", 0.0))) > 75.0:
            _pending_op = None
            return None
        low = " ".join((user_text or "").strip().lower().split()).rstrip("!.?,")
        # Длинные разговорные фразы («нет не устал, обновляю же я тебя») НЕ перехватываем!
        if len(low.split()) > 3:
            return None
        yes_words = {"да", "ага", "угу", "верно", "тот", "давай", "подтверждаю", "yes", "ok", "ок", "да давай"}
        no_words = {"нет", "неа", "не тот", "не надо", "отмена", "отмени", "стой", "no", "cancel", "нет отмена"}
        if low in yes_words:
            op = _pending_op
            _pending_op = None
        elif low in no_words:
            _pending_op = None
            return True, "Хорошо, отменила — файл не трогала!"
        else:
            return None
    return _execute_op(op)


def is_self_mod_enabled() -> bool:
    return bool(load_settings().get("file_self_mod_enabled", True))


def set_self_mod_enabled(enabled: bool) -> None:
    update_settings(file_self_mod_enabled=bool(enabled))


def get_self_mod_chat_mode() -> str:
    val = str(load_settings().get("file_self_mod_chat_mode", "separate") or "separate").strip().lower()
    return val if val in ("same", "separate") else "separate"


def set_self_mod_chat_mode(mode: str) -> None:
    clean = "same" if str(mode).strip().lower() == "same" else "separate"
    update_settings(file_self_mod_chat_mode=clean)


def create_directory(dir_path: str, note: str = "") -> tuple[bool, str]:
    """Создаёт папку (и все родительские) на ПК и запоминает путь в file_paths.json + memory.json."""
    if not is_module_enabled("file_manager"):
        return False, "Модуль «Управление файлами и ПК» выключен в настройках."
    clean = (dir_path or "").strip().strip("\"'«»<>")
    if not clean:
        return False, "Не указан путь создаваемой папки."
    target = Path(clean).expanduser()
    if not target.is_absolute():
        target = Path.home() / "Desktop" / target
    try:
        target.mkdir(parents=True, exist_ok=True)
        resolved = target.resolve()
        remember_file_path(resolved, note or f"Папка {resolved.name}", also_memory=True)
        print(f"[FileManager] Создана папка: {resolved}")
        return True, f"Создала папку «{resolved.name}» ({resolved}) и запомнила путь!"
    except Exception as e:
        return False, f"Не удалось создать папку: {e}"


def request_file_write(file_path: str, content: str, append: bool = False) -> tuple[bool, str]:
    """Создаёт файл (и папки по пути) и записывает в него информацию."""
    if not is_module_enabled("file_manager"):
        return False, "Модуль «Управление файлами и ПК» выключен в настройках."
    clean = (file_path or "").strip().strip("\"'«»<>")
    if not clean:
        return False, "Не указан путь к файлу."
    target = Path(clean).expanduser()
    if not target.is_absolute():
        target = Path.home() / "Desktop" / target
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not append and is_confirm_enabled():
            global _pending_op
            with _lock:
                _pending_op = {"kind": "write", "src": str(target.resolve()), "content": content}
            return True, f"Файл «{target.name}» уже существует ({target}). Перезаписать его? Скажи или напиши «да» или «нет»!"
        mode = "a" if append else "w"
        with open(target, mode, encoding="utf-8") as f:
            f.write(content)
        resolved = target.resolve()
        remember_file_path(resolved, resolved.name, also_memory=True)
        print(f"[FileManager] Записан файл: {resolved} ({len(content)} симв.)")
        return True, f"Создала и записала файл «{resolved.name}» ({resolved})!"
    except Exception as e:
        return False, f"Ошибка записи файла: {e}"


def build_self_mod_instruction_prompt(task_description: str) -> str:
    """Официальная инструкция для DeepSeek по созданию нового самостоятельного модуля AURA."""
    return (
        "[СИСТЕМНАЯ ИНСТРУКЦИЯ — СОЗДАНИЕ НОВОГО МОДУЛЯ ДЛЯ AURA 5.9]\n"
        f"Задача пользователя: {task_description}\n\n"
        "Создай чистый, безопасный и синтаксически корректный Python-модуль для AURA (папка modules/custom/<id>/module.py).\n"
        "ТРЕБОВАНИЯ К КОДУ:\n"
        "1. В начале файла обязательно объяви словарь MODULE_META с ключами:\n"
        "   - 'id': уникальный идентификатор латиницей (snake_case)\n"
        "   - 'title': красивое название на русском\n"
        "   - 'description': короткое описание (1 предложение)\n"
        "   - 'guide_title': заголовок для окна Инструкции\n"
        "   - 'guide_body': понятная инструкция по использованию\n"
        "   - 'prompt_hint': инструкция для ИИ (как реагировать/какие теги использовать, если нужно)\n"
        "   - 'settings': (опционально) список настроек вида [{'key': '...', 'label': '...', 'type': 'bool|choice|text', 'default': ...}]\n"
        "2. Если модулю нужно хранить свои данные — используй JSON рядом с файлом: Path(__file__).parent / 'data.json'.\n"
        "3. ЗАПРЕЩЕНЫ опасные вызовы: os.system, subprocess, shutil.rmtree, eval, exec, ctypes.\n"
        "4. Не используй сторонние библиотеки, которых нет в стандартном Python / PyQt6.\n\n"
        "ФОРМАТ ОТВЕТА — верни СТРОГО блок:\n"
        "===MOD_ID===\n"
        "короткий_id_латиницей\n"
        "===MOD_TITLE===\n"
        "Название модуля\n"
        "===MOD_CODE===\n"
        "```python\n"
        "# полный код module.py\n"
        "```"
    )


def create_self_module_from_llm_output(raw_output: str) -> tuple[bool, str]:
    """Парсит ответ DeepSeek, проверяет безопасность через AST + синтаксис и подключает модуль."""
    import re as _re
    from config import USER_MODULES_DIR
    from core.module_manager import reload_custom_modules, set_module_enabled

    text = (raw_output or "").strip()
    m_id = _re.search(r"===\s*MOD_ID\s*===\s*([^\n]+)", text, flags=_re.IGNORECASE)
    m_title = _re.search(r"===\s*MOD_TITLE\s*===\s*([^\n]+)", text, flags=_re.IGNORECASE)
    m_code = _re.search(r"===\s*MOD_CODE\s*===\s*(?:```(?:python)?\s*)?(.*?)(?:```|$)", text, flags=_re.IGNORECASE | _re.DOTALL)

    if not m_code:
        m_code = _re.search(r"```python\s*(.*?)```", text, flags=_re.IGNORECASE | _re.DOTALL)
    if not m_code:
        return False, "Не удалось извлечь Python-код модуля из ответа модели."

    code = m_code.group(1).strip()
    raw_id = (m_id.group(1).strip() if m_id else "aura_auto_mod").lower()
    safe_id = _re.sub(r"[^a-z0-9_]+", "_", raw_id).strip("_") or "aura_auto_mod"
    title = m_title.group(1).strip() if m_title else safe_id

    safe_ok, safe_err = ast_security_check(code)
    if not safe_ok:
        print(f"[SelfMod AST] Блокировка модуля {safe_id}: {safe_err}")
        return False, f"Модуль отклонён проверкой безопасности AST: {safe_err}"

    try:
        compile(code, f"{safe_id}/module.py", "exec")
    except Exception as e:
        return False, f"В сгенерированном модуле синтаксическая ошибка: {e}"

    mod_dir = USER_MODULES_DIR / safe_id
    mod_dir.mkdir(parents=True, exist_ok=True)
    mod_file = mod_dir / "module.py"
    mod_file.write_text(code + "\n", encoding="utf-8")
    data_file = mod_dir / "data.json"
    if not data_file.exists():
        data_file.write_text("{}\n", encoding="utf-8")

    reload_custom_modules()
    set_module_enabled(safe_id, True)
    remember_file_path(mod_file, f"Самодельный модуль {title}", also_memory=True)
    print(f"[SelfMod] Создан и подключён новый модуль (AST OK): {title} ({mod_file})")
    return True, f"Создала и подключила новый модуль «{title}» в modules/custom/{safe_id}/! Он прошёл AST-проверку и уже включён."


def read_file_for_llm(query_or_path: str, max_chars: int = 12000) -> tuple[bool, str, Path | None]:
    """Находит и читает текстовый файл на ПК, чтобы передать его содержимое модели DeepSeek."""
    if not is_module_enabled("file_manager"):
        return False, "Модуль «Управление файлами и путями» выключен в настройках.", None
    found = resolve_best_file(query_or_path)
    if not found or not found.is_file():
        return False, f"Не нашла файл «{query_or_path}» на ПК.", None
    remember_file_path(found, found.name, also_memory=False)
    try:
        raw = found.read_text(encoding="utf-8", errors="replace")
        body = raw[:max_chars]
        note = f"\n...[обрезано, всего {len(raw)} симв.]" if len(raw) > max_chars else ""
        print(f"[FileManager] Прочитан файл для ИИ: {found.name} ({len(raw)} симв.)")
        return True, f"[Файл «{found.name}» ({found})]:\n{body}{note}", found
    except Exception as e:
        return False, f"Не удалось прочитать «{found.name}» как текст: {e}", found
