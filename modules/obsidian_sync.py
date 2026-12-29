"""[Модуль] Подключение к Obsidian: 3 способа (прямая папка Vault, obsidian:// URI, Local REST API)."""

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "obsidian_sync",
    "title": "Интеграция с Obsidian",
    "description": "Чтение, создание и дополнение заметок Obsidian тремя способами: папка Vault, obsidian:// URI или Local REST API.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Подключение к Obsidian",
    "guide_body": (
        "В Настройки → Obsidian выбери удобный режим работы:\n"
        "1) Прямая папка Vault (.md) — работает мгновенно и офлайн без плагинов (укажи путь к папке хранилища).\n"
        "2) Obsidian URI (obsidian://) — открывает заметки прямо внутри запущенного приложения Obsidian.\n"
        "3) Local REST API — подключение к плагину obsidian-local-rest-api (http://127.0.0.1:27123 + токен).\n\n"
        "Примеры команд: «запиши в обсидиан заметку Идеи: ...», «прочитай заметку ... из обсидиана», «открой заметку ... в обсидиане»."
    ),
}

IS_WINDOWS = sys.platform == "win32"


def get_obsidian_config() -> dict[str, str]:
    s = load_settings()
    return {
        "mode": str(s.get("obsidian_mode", "vault") or "vault").strip().lower(),
        "vault_path": str(s.get("obsidian_vault_path", "") or "").strip(),
        "vault_name": str(s.get("obsidian_vault_name", "") or "").strip(),
        "default_folder": str(s.get("obsidian_folder", "AURA") or "AURA").strip(),
        "api_url": str(s.get("obsidian_api_url", "http://127.0.0.1:27123") or "http://127.0.0.1:27123").strip().rstrip("/"),
        "api_token": str(s.get("obsidian_api_token", "") or "").strip(),
    }


def save_obsidian_config(**kwargs: str) -> None:
    mapping = {
        "mode": "obsidian_mode",
        "vault_path": "obsidian_vault_path",
        "vault_name": "obsidian_vault_name",
        "default_folder": "obsidian_folder",
        "api_url": "obsidian_api_url",
        "api_token": "obsidian_api_token",
    }
    to_save = {mapping[k]: str(v).strip() for k, v in kwargs.items() if k in mapping}
    if to_save:
        update_settings(**to_save)


def _open_uri(uri: str) -> None:
    if IS_WINDOWS:
        os.startfile(uri)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", uri])
    else:
        subprocess.Popen(["xdg-open", uri]) if os.system("which xdg-open >/dev/null 2>&1") == 0 else webbrowser.open(uri)


def _safe_note_name(title: str) -> str:
    clean = (title or "Заметка").strip().replace("\\", "/").strip("/")
    for ch in (":", "*", "?", '"', "<", ">", "|"):
        clean = clean.replace(ch, "")
    if not clean.lower().endswith(".md"):
        clean += ".md"
    return clean


def append_or_create_note(title: str, content: str) -> tuple[bool, str]:
    if not is_module_enabled("obsidian_sync"):
        return False, "Модуль Obsidian выключен в настройках."
    cfg = get_obsidian_config()
    mode = cfg["mode"]
    note_rel = _safe_note_name(title)
    if cfg["default_folder"] and "/" not in note_rel:
        note_rel = f"{cfg['default_folder'].strip('/')}/{note_rel}"

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    block = f"\n\n<!-- AURA {stamp} -->\n{content.strip()}\n"

    if mode == "rest_api":
        if not cfg["api_token"]:
            return False, "Укажи API-токен плагина Local REST API в Настройки → Obsidian."
        url = f"{cfg['api_url']}/vault/{urllib.parse.quote(note_rel)}"
        req = urllib.request.Request(
            url,
            data=block.encode("utf-8"),
            headers={
                "Authorization": f"Bearer {cfg['api_token']}",
                "Content-Type": "text/markdown",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10.0):
                return True, f"Записала в Obsidian (REST API): «{note_rel}»."
        except Exception as e:
            return False, f"Ошибка Obsidian REST API: {e}"

    if mode == "uri":
        params = {"name": note_rel.removesuffix(".md"), "content": content.strip(), "append": "true"}
        if cfg["vault_name"]:
            params["vault"] = cfg["vault_name"]
        uri = "obsidian://new?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        try:
            _open_uri(uri)
            return True, f"Передала заметку «{title}» в Obsidian через URI!"
        except Exception as e:
            return False, f"Не удалось открыть obsidian:// URI: {e}"

    # Режим по умолчанию: прямая работа с папкой Vault (.md)
    vault = Path(cfg["vault_path"]).expanduser() if cfg["vault_path"] else None
    if not vault or not vault.is_dir():
        return False, "Укажи путь к папке Obsidian Vault в Настройки → Obsidian."
    dst = (vault / note_rel).resolve()
    if vault.resolve() not in dst.parents:
        return False, "Некорректный путь заметки за пределами Vault."
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        with open(dst, "a", encoding="utf-8") as f:
            f.write(block)
        return True, f"Дополнила заметку в Obsidian: «{dst.name}»."
    dst.write_text(f"# {Path(note_rel).stem}\n{block.lstrip()}", encoding="utf-8")
    return True, f"Создала заметку в Obsidian: «{dst.name}»."


def read_note(title_query: str) -> tuple[bool, str]:
    if not is_module_enabled("obsidian_sync"):
        return False, "Модуль Obsidian выключен в настройках."
    cfg = get_obsidian_config()
    q = (title_query or "").strip()
    if not q:
        return False, "Укажи название заметки в Obsidian."

    if cfg["mode"] == "rest_api" and cfg["api_token"]:
        note_rel = _safe_note_name(q)
        url = f"{cfg['api_url']}/vault/{urllib.parse.quote(note_rel)}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {cfg['api_token']}"})
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                txt = resp.read().decode("utf-8", errors="ignore").strip()
                return True, txt[:4500] or "(заметка пуста)"
        except Exception as e:
            return False, f"Не удалось прочитать через REST API: {e}"

    vault = Path(cfg["vault_path"]).expanduser() if cfg["vault_path"] else None
    if not vault or not vault.is_dir():
        return False, "Для чтения заметок укажи путь к папке Vault в Настройки → Obsidian."

    low = q.lower().removesuffix(".md")
    best: Path | None = None
    for md in vault.rglob("*.md"):
        stem = md.stem.lower()
        if stem == low:
            best = md
            break
        if low in stem and best is None:
            best = md
    if not best:
        return False, f"Заметка «{q}» не найдена в Obsidian Vault."
    try:
        txt = best.read_text(encoding="utf-8", errors="ignore").strip()
        return True, f"[Obsidian: {best.name}]\n{txt[:4500]}"
    except Exception as e:
        return False, f"Ошибка чтения «{best.name}»: {e}"


def open_note_in_obsidian(title_query: str) -> tuple[bool, str]:
    cfg = get_obsidian_config()
    q = (title_query or "").strip()
    params = {"file": q.removesuffix(".md")}
    if cfg["vault_name"]:
        params["vault"] = cfg["vault_name"]
    elif cfg["vault_path"]:
        params["vault"] = Path(cfg["vault_path"]).name
    uri = "obsidian://open?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    try:
        _open_uri(uri)
        return True, f"Открыла заметку «{q}» в Obsidian."
    except Exception as e:
        return False, f"Не удалось открыть Obsidian: {e}"
