"""[Модуль] Проверка и установка обновлений AURA прямо из ZIP-архива ветки main на GitHub (ORBITUMS/AURA)."""

import io
import json
from pathlib import Path
import shutil
import urllib.request
import zipfile

from config import APP_VERSION, BASE_DIR
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "auto_updater",
    "title": "Автообновление (GitHub)",
    "description": "Проверяет свежие коммиты ORBITUMS/AURA и обновляет код из ZIP-архива в один клик, не трогая твои данные.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Автообновление (GitHub)",
    "guide_body": (
        "В Настройки → Автообновление нажми «Проверить обновления» или «Обновить из GitHub (ZIP)».\n"
        "Модуль скачивает свежий ZIP ветки main репозитория ORBITUMS/AURA и аккуратно обновляет файлы проекта, "
        "НЕ затрагивая твои личные данные: browser_profile/, assets/rvc/, assets/music/, assets/models/, "
        "modules/custom/, .venv/ и rmvpe.pt."
    ),
}

REPO_OWNER = "ORBITUMS"
REPO_NAME = "AURA"
REPO_BRANCH = "main"

COMMIT_API_URL = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/commits/{REPO_BRANCH}"
ARCHIVE_ZIP_URL = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/archive/refs/heads/{REPO_BRANCH}.zip"

# Папки и файлы, которые НИКОГДА не перезаписываются при обновлении
_PROTECTED_TOP_NAMES = {
    "browser_profile",
    ".venv",
    "venv",
    ".git",
    "rmvpe.pt",
    "__pycache__",
}
_PROTECTED_PREFIXES = (
    "assets/rvc/",
    "assets/music/",
    "assets/models/",
    "modules/custom/",
    "browser_profile/",
)


def _is_protected_rel(rel_posix: str) -> bool:
    clean = rel_posix.lstrip("/")
    if not clean:
        return True
    top = clean.split("/", 1)[0]
    if top in _PROTECTED_TOP_NAMES:
        return True
    for pref in _PROTECTED_PREFIXES:
        if clean.startswith(pref):
            return True
    return False


def get_installed_commit() -> str:
    return str(load_settings().get("github_last_commit", "") or "").strip()


def check_for_updates(timeout: float = 10.0) -> tuple[bool, dict]:
    """
    Проверяет последний коммит ветки main на GitHub.
    Возвращает (ok, info_dict):
      info_dict = {sha, short_sha, message, date, has_update, installed_sha, error}
    """
    req = urllib.request.Request(
        COMMIT_API_URL,
        headers={
            "User-Agent": f"AURA-Updater/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        sha = str(data.get("sha", "")).strip()
        commit = data.get("commit") or {}
        msg = str(commit.get("message", "")).splitlines()[0].strip() if commit.get("message") else ""
        date_str = str((commit.get("committer") or {}).get("date", "")).replace("T", " ").replace("Z", "")
        installed = get_installed_commit()
        has_update = (not installed) or (bool(sha) and sha != installed)
        return True, {
            "sha": sha,
            "short_sha": sha[:7] if sha else "?",
            "message": msg or "Обновление репозитория",
            "date": date_str,
            "has_update": has_update,
            "installed_sha": installed[:7] if installed else "не зафиксирован",
        }
    except Exception as e:
        return False, {"error": f"Не удалось связаться с GitHub: {e}"}


def download_and_apply_zip_update(timeout: float = 35.0) -> tuple[bool, str, int]:
    """
    Скачивает ZIP ветки main (ORBITUMS/AURA) и распаковывает поверх BASE_DIR,
    сохраняя browser_profile, RVC-голоса, музыку, модели и пользовательские модули.
    Возвращает (ok, message, updated_files_count).
    """
    ok_chk, info = check_for_updates(timeout=10.0)
    latest_sha = info.get("sha", "") if ok_chk else ""

    req = urllib.request.Request(
        ARCHIVE_ZIP_URL,
        headers={"User-Agent": f"AURA-Updater/{APP_VERSION}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            zip_bytes = resp.read()
    except Exception as e:
        return False, f"Ошибка скачивания ZIP с GitHub: {e}", 0

    updated = 0
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            members = zf.infolist()
            if not members:
                return False, "Архив с GitHub оказался пустым.", 0

            # Первая папка внутри GitHub ZIP имеет вид AURA-main/
            root_prefix = members[0].filename.split("/", 1)[0] + "/"
            for member in members:
                if member.is_dir():
                    continue
                name = member.filename
                rel = name[len(root_prefix):] if name.startswith(root_prefix) else name
                rel_posix = rel.replace("\\", "/").lstrip("/")
                if not rel_posix or _is_protected_rel(rel_posix):
                    continue

                dst = (BASE_DIR / rel_posix).resolve()
                if BASE_DIR.resolve() not in dst.parents and dst != BASE_DIR.resolve():
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_f, open(dst, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                updated += 1
    except Exception as e:
        return False, f"Ошибка распаковки обновления: {e}", updated

    if latest_sha:
        update_settings(github_last_commit=latest_sha)

    # Если у пользователя уже был ярлык на Рабочем столе — автоматически обновляем его иконку и версию
    try:
        import os as _os
        import sys as _sys
        from modules.desktop_shortcut import create_desktop_shortcut

        has_shortcut = False
        if _sys.platform == "win32":
            desk = Path.home() / "Desktop"
            if desk.is_dir() and any(desk.glob("AURA*.lnk")):
                has_shortcut = True
        else:
            app_entry = Path.home() / ".local" / "share" / "applications" / "aura.desktop"
            if app_entry.is_file() or (Path.home() / "Desktop" / "AURA.desktop").is_file() or (Path.home() / "Рабочий стол" / "AURA.desktop").is_file():
                has_shortcut = True
        if has_shortcut:
            create_desktop_shortcut()
            print("[Updater] Ярлык и иконка AURA на Рабочем столе обновлены.")
    except Exception as e_sc:
        print(f"[Updater] Не удалось обновить ярлык: {e_sc}")

    print(f"[Updater] Обновлено файлов: {updated} (commit: {latest_sha[:7] or 'main'})")
    return True, f"Обновление установлено! Обновлено файлов: {updated}. Перезапусти AURA для применения.", updated
