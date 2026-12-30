"""[Модуль] Dev Co-Pilot (JARVIS для разработчика) — AURA 5.9.1:
Объединяет 5 инструментов разработки в одном модуле:
- п. 7: Watch-режим на логи и терминал (отслеживает новые ошибки/стектрейсы в выбранном лог-файле).
- п. 8: Git & GitHub ассистент (diff -> коммит, commit & push, открытые Issues/PR через gh или GitHub API).
- п. 9: Локальный поиск по проектам (индексация и поиск файлов/функций по смыслу без внешних БД).
- п. 10: Быстрое ревью выделенного кода по хоткею (разбор багов и оптимизация в LongTextPanel).
- п. 11: Сетевой статус, занятые порты и SSH-туннели (localhost.run / pinggy с извлечением HTTPS-ссылки)."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

try:
    import psutil
except ImportError:
    psutil = None

from config import BASE_DIR
from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "dev_copilot",
    "title": "Dev Co-Pilot (Git, RAG, Логи, Туннели)",
    "description": "Watch-режим на логи, Git/GitHub ассистент, поиск по коду проектов, ревью выделенного кода, порты и SSH-туннели.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Dev Co-Pilot (Git, Код, Логи и Туннели)",
    "guide_body": (
        "• Watch-режим на логи: «следи за логом /путь/к/app.log» — как только появится ошибка или стектрейс, Аура сама разберёт причину.\n"
        "• Git и GitHub: «посмотри git diff», «сделай коммит и пуш <сообщение>», «проверь PR и issues на GitHub».\n"
        "• Поиск по проектам (RAG): «найди в проектах где обрабатывается вебхук» — ищет по всем проектам в рабочей папке и возвращает точный файл и строку.\n"
        "• Быстрое ревью кода: скопируй фрагмент и нажми хоткей ревью (или «сделай ревью кода из буфера»).\n"
        "• Порты и SSH-туннели: «какие порты заняты», «подними туннель на порт 8000» (localhost.run / pinggy — ссылка сразу копируется в буфер), «останови туннель»."
    ),
    "prompt_hint": (
        "Модуль Dev Co-Pilot: [SYS_CMD: dev_log_watch | путь_или_stop], "
        "[SYS_CMD: dev_git_diff | путь_или_пусто], "
        "[SYS_CMD: dev_git_push | сообщение_коммита | путь_или_пусто], "
        "[SYS_CMD: dev_github | owner/repo или username], "
        "[SYS_CMD: dev_code_search | запрос], "
        "[SYS_CMD: dev_ports | порт_или_пусто], "
        "[SYS_CMD: dev_tunnel_start | порт | localhost.run или pinggy], "
        "[SYS_CMD: dev_tunnel_stop | порт_или_all]."
    ),
    "settings": [
        {
            "key": "dev_projects_root",
            "label": "Корневая папка проектов (для поиска кода)",
            "type": "text",
            "default": str(BASE_DIR.parent),
            "hint": "Например /home/user/Work/Me — поиск идёт по всем подпроектам внутри.",
        },
        {
            "key": "dev_github_user",
            "label": "Ник GitHub (для проверки реп/PR/Issues)",
            "type": "text",
            "default": "",
            "hint": "Например ORBITUMS",
        },
        {
            "key": "dev_tunnel_provider",
            "label": "Сервис SSH-туннелей по умолчанию",
            "type": "choice",
            "default": "localhost.run",
            "options": [
                ("localhost.run", "localhost.run (бесплатно, без регистрации)"),
                ("pinggy", "Pinggy (a.pinggy.io, порт 443)"),
            ],
        },
        {
            "key": "dev_log_watch_path",
            "label": "Путь к лог-файлу для Watch-режима",
            "type": "text",
            "default": "",
            "hint": "Оставь пустым, чтобы выключить фоновое слежение за логом.",
        },
    ],
}

_SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".mypy_cache",
    ".pytest_cache", "dist", "build", "target", ".godot", ".idea", ".vscode",
    "browser_profile", "tts_cache", "models", "rvc",
}
_CODE_EXTS = {
    ".py", ".go", ".js", ".ts", ".tsx", ".jsx", ".cpp", ".cc", ".c", ".h", ".hpp",
    ".rs", ".java", ".kt", ".cs", ".gd", ".sql", ".sh", ".ps1", ".yaml", ".yml",
    ".toml", ".json", ".html", ".css", ".md",
}
_RE_SYMBOL_DEF = re.compile(
    r"^\s*(?:async\s+def|def|class|func|function|export\s+(?:async\s+)?function|const|type|struct|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_RE_LOG_ERROR = re.compile(
    r"(?:Traceback \(most recent call last\):|\b(?:ERROR|FATAL|CRITICAL|PANIC|FAILED)\b|"
    r"\b(?:Exception|Error|SyntaxError|TypeError|ValueError|RuntimeError|ImportError|panic:)\b|"
    r"exit status [1-9]\d*|undefined reference to)",
    re.IGNORECASE,
)
_RE_TUNNEL_URL = re.compile(r"https://[a-zA-Z0-9._-]+\.(?:lhr\.life|localhost\.run|pinggy\.link|a\.free\.pinggy\.link|pinggy\.io)[^\s\"']*")


def _run_cmd(cmd: list[str], cwd: Path | None = None, timeout: float = 20.0) -> subprocess.CompletedProcess:
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "check": False,
    }
    if cwd is not None:
        kwargs["cwd"] = str(cwd)
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return subprocess.run(cmd, **kwargs)


def _get_projects_root() -> Path:
    raw = str(load_settings().get("dev_projects_root") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_dir():
            return p.resolve()
    return BASE_DIR.parent.resolve()


# ============================================================
# п. 7: Watch-режим на логи и терминал
# ============================================================

class LogWatcher:
    """Следит за выбранным лог-файлом и ловит новые ошибки/падения сборки без лишней нагрузки."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Path | None = None
        self._offset: int = 0
        self._last_alert_ts: float = 0.0
        self._last_sig: str = ""
        self._cooldown_sec: float = 20.0

    def set_watch_file(self, raw_path: str) -> tuple[bool, str]:
        clean = (raw_path or "").strip().strip("\"'«»")
        if clean.lower() in ("", "stop", "off", "выкл", "стоп"):
            with self._lock:
                self._path = None
                self._offset = 0
            update_settings(dev_log_watch_path="")
            return True, "Выключила Watch-режим на логи."

        p = Path(clean).expanduser()
        if not p.is_file():
            # Попробуем относительно папки проектов
            cand = _get_projects_root() / clean
            if cand.is_file():
                p = cand
            else:
                return False, f"Файл лога не найден: {clean}"

        resolved = p.resolve()
        with self._lock:
            self._path = resolved
            try:
                self._offset = resolved.stat().st_size
            except Exception:
                self._offset = 0
            self._last_sig = ""
        update_settings(dev_log_watch_path=str(resolved))
        return True, f"Слежу за логом «{resolved.name}» — как только упадёт ошибка, сразу подскажу!"

    def _sync_from_settings(self) -> None:
        saved = str(load_settings().get("dev_log_watch_path") or "").strip()
        if not saved:
            self._path = None
            return
        p = Path(saved).expanduser()
        if self._path != p and p.is_file():
            self._path = p
            try:
                self._offset = p.stat().st_size
            except Exception:
                self._offset = 0

    def poll(self) -> str | None:
        """Возвращает фрагмент новой ошибки из лога или None."""
        if not is_module_enabled("dev_copilot"):
            return None
        with self._lock:
            self._sync_from_settings()
            if self._path is None or not self._path.is_file():
                return None
            now = time.monotonic()
            if (now - self._last_alert_ts) < self._cooldown_sec:
                return None
            try:
                size = self._path.stat().st_size
                if size < self._offset:
                    self._offset = 0  # файл перезаписали/ротировали
                if size == self._offset:
                    return None
                with self._path.open("r", encoding="utf-8", errors="replace") as f:
                    f.seek(self._offset)
                    chunk = f.read(16384)
                    self._offset = f.tell()
            except Exception:
                return None

            if not chunk or not _RE_LOG_ERROR.search(chunk):
                return None

            lines = [ln for ln in chunk.splitlines() if ln.strip()]
            # Берём контекст вокруг первой найденной строки с ошибкой
            err_idx = next((i for i, ln in enumerate(lines) if _RE_LOG_ERROR.search(ln)), 0)
            snippet = "\n".join(lines[max(0, err_idx - 2) : err_idx + 14])[:1800]
            sig = snippet[:160]
            if sig == self._last_sig:
                return None
            self._last_sig = sig
            self._last_alert_ts = now
            return f"[Лог «{self._path.name}»]\n{snippet}"


log_watcher = LogWatcher()


# ============================================================
# п. 8: Git & GitHub ассистент
# ============================================================

def _resolve_git_repo(raw_path: str = "") -> Path | None:
    clean = (raw_path or "").strip().strip("\"'«»")
    candidates: list[Path] = []
    if clean:
        p = Path(clean).expanduser()
        candidates.append(p)
        candidates.append(_get_projects_root() / clean)
    candidates.append(BASE_DIR)
    for c in candidates:
        if c.is_dir() and (c / ".git").exists():
            return c.resolve()
    return None


def git_status_and_diff(repo_path: str = "") -> tuple[bool, str]:
    if not shutil.which("git"):
        return False, "Git не найден в PATH."
    repo = _resolve_git_repo(repo_path)
    if repo is None:
        return False, f"Git-репозиторий не найден ({repo_path or BASE_DIR})."

    branch = _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo).stdout.strip() or "HEAD"
    status = _run_cmd(["git", "status", "--short"], cwd=repo).stdout.strip()
    diff_stat = _run_cmd(["git", "diff", "--stat"], cwd=repo).stdout.strip()
    diff_body = _run_cmd(["git", "diff", "--no-color"], cwd=repo).stdout.strip()
    if not diff_body:
        diff_body = _run_cmd(["git", "diff", "--cached", "--no-color"], cwd=repo).stdout.strip()

    if not status and not diff_body:
        return True, f"Репозиторий «{repo.name}» (ветка {branch}): рабочее дерево чистое, изменений нет."

    out = [f"Репозиторий: {repo.name} (ветка {branch})"]
    if status:
        out.append("Статус:\n" + status[:1000])
    if diff_stat:
        out.append("Сводка diff:\n" + diff_stat[:800])
    if diff_body:
        out.append("Diff:\n" + diff_body[:3500])
    return True, "\n\n".join(out)


def git_commit_and_push(message: str, repo_path: str = "", push: bool = True) -> tuple[bool, str]:
    if not shutil.which("git"):
        return False, "Git не найден в PATH."
    repo = _resolve_git_repo(repo_path)
    if repo is None:
        return False, f"Git-репозиторий не найден ({repo_path or BASE_DIR})."
    msg = (message or "").strip().strip("\"'«»")
    if not msg:
        return False, "Не указано сообщение коммита."

    add_res = _run_cmd(["git", "add", "-A"], cwd=repo)
    if add_res.returncode != 0:
        return False, f"Ошибка git add: {(add_res.stderr or add_res.stdout).strip()[:200]}"

    st_res = _run_cmd(["git", "status", "--porcelain"], cwd=repo)
    if not st_res.stdout.strip():
        return True, f"В «{repo.name}» нет изменений для коммита."

    c_res = _run_cmd(["git", "commit", "-m", msg], cwd=repo)
    if c_res.returncode != 0:
        return False, f"Ошибка git commit: {(c_res.stderr or c_res.stdout).strip()[:250]}"

    if not push:
        return True, f"Сделала коммит в «{repo.name}»: «{msg}»."

    p_res = _run_cmd(["git", "push"], cwd=repo, timeout=30.0)
    if p_res.returncode != 0:
        return False, f"Коммит создан, но git push не прошёл: {(p_res.stderr or p_res.stdout).strip()[:250]}"
    return True, f"Закоммитила и запушила «{repo.name}»: «{msg}»!"


def github_check_activity(target: str = "") -> tuple[bool, str]:
    """Проверяет открытые PR/Issues в репозитории (owner/repo) или список свежих реп пользователя."""
    clean = (target or "").strip().strip("/")
    if not clean:
        clean = str(load_settings().get("dev_github_user") or "").strip()
    if not clean:
        # Попробуем вытащить owner/repo из git remote origin
        repo = _resolve_git_repo("")
        if repo:
            rem = _run_cmd(["git", "remote", "get-url", "origin"], cwd=repo).stdout.strip()
            m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", rem)
            if m:
                clean = m.group(1)
    if not clean:
        return False, "Укажи GitHub-ник (в Настройках → Dev Co-Pilot) или конкретный репозиторий owner/repo."

    # 1. Если указан owner/repo — пробуем gh CLI или GitHub REST API
    if "/" in clean:
        gh_bin = shutil.which("gh")
        if gh_bin:
            prs = _run_cmd([gh_bin, "pr", "list", "-R", clean, "--limit", "8"], timeout=12.0)
            iss = _run_cmd([gh_bin, "issue", "list", "-R", clean, "--limit", "8"], timeout=12.0)
            if prs.returncode == 0 or iss.returncode == 0:
                pr_txt = prs.stdout.strip() or "(нет открытых PR)"
                is_txt = iss.stdout.strip() or "(нет открытых Issues)"
                return True, f"GitHub {clean}:\nPR:\n{pr_txt}\n\nIssues:\n{is_txt}"

        url = f"https://api.github.com/repos/{clean}/issues?state=open&per_page=10"
        req = urllib.request.Request(url, headers={"User-Agent": "AURA-DevCoPilot/5.9.1"})
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                items = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not items:
                return True, f"В {clean} сейчас нет открытых Issues и Pull Requests!"
            lines = []
            for it in items[:10]:
                kind = "PR" if "pull_request" in it else "Issue"
                lines.append(f"• [{kind} #{it.get('number')}] {it.get('title')}")
            return True, f"Открытые задачи в {clean}:\n" + "\n".join(lines)
        except Exception as e:
            return False, f"Не удалось получить данные GitHub ({clean}): {e}"

    # 2. Указан только username — показываем свежие репозитории и открытые issues
    url = f"https://api.github.com/users/{clean}/repos?sort=updated&per_page=8"
    req = urllib.request.Request(url, headers={"User-Agent": "AURA-DevCoPilot/5.9.1"})
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            repos = json.loads(resp.read().decode("utf-8", errors="replace"))
        if not repos:
            return True, f"У пользователя GitHub «{clean}» не найдено публичных репозиториев."
        lines = []
        for r in repos[:8]:
            name = r.get("name", "?")
            issues = int(r.get("open_issues_count", 0))
            stars = int(r.get("stargazers_count", 0))
            lang = r.get("language") or "—"
            lines.append(f"• {name} ({lang}) — ★{stars}, открытых issues/PR: {issues}")
        return True, f"Свежие репозитории {clean} на GitHub:\n" + "\n".join(lines)
    except Exception as e:
        return False, f"Ошибка GitHub API для «{clean}»: {e}"


# ============================================================
# п. 9: Локальный поиск по коду проектов (Code RAG)
# ============================================================

def _tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-zA-Zа-яА-ЯёЁ0-9_]{2,}", (text or "").lower()) if len(w) >= 2]


def search_projects_code(query: str, root_dir: Path | None = None, max_hits: int = 8) -> tuple[bool, str]:
    """Ищет релевантные файлы, функции и строки по всем проектам в рабочей папке."""
    tokens = _tokenize(query)
    if not tokens:
        return False, "Укажи, что именно искать в коде проектов."

    root = (root_dir or _get_projects_root()).resolve()
    if not root.is_dir():
        return False, f"Папка проектов не найдена: {root}"

    scored: list[tuple[float, Path, int, str]] = []
    files_scanned = 0
    max_files = 1800

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            if files_scanned >= max_files:
                break
            p = Path(dirpath) / fname
            if p.suffix.lower() not in _CODE_EXTS:
                continue
            try:
                if p.stat().st_size > 350_000:
                    continue
                files_scanned += 1
                raw = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            low_raw = raw.lower()
            low_path = str(p.relative_to(root)).lower()
            score = 0.0
            for tok in tokens:
                if tok in low_path:
                    score += 6.0
                cnt = low_raw.count(tok)
                if cnt > 0:
                    score += min(10.0, 2.0 + cnt * 0.6)

            if score <= 0:
                continue

            # Ищем лучшую строку (символ или максимальное совпадение токенов)
            lines = raw.splitlines()
            best_line_idx = 0
            best_line_score = -1.0
            for idx, ln in enumerate(lines):
                ln_low = ln.lower()
                lscore = sum(2.5 for t in tokens if t in ln_low)
                if lscore > 0 and _RE_SYMBOL_DEF.match(ln):
                    lscore += 4.0
                if lscore > best_line_score:
                    best_line_score = lscore
                    best_line_idx = idx

            if best_line_score > 0:
                score += best_line_score

            start = max(0, best_line_idx - 1)
            end = min(len(lines), best_line_idx + 4)
            snippet = "\n".join(f"    {i+1}: {lines[i][:120]}" for i in range(start, end))
            scored.append((score, p, best_line_idx + 1, snippet))

    if not scored:
        return False, f"По запросу «{query}» ничего не нашлось в {root} (проверено файлов: {files_scanned})."

    scored.sort(key=lambda x: x[0], reverse=True)
    out_lines = [f"Нашла совпадения в проектах ({root.name}, проверено {files_scanned} файлов):"]
    for _sc, path_obj, line_no, snip in scored[:max_hits]:
        rel = path_obj.relative_to(root)
        out_lines.append(f"• {rel}:{line_no}\n{snip}")
    return True, "\n".join(out_lines)


# ============================================================
# п. 10: Быстрое ревью выделенного кода
# ============================================================

def build_code_review_prompt(code_text: str) -> tuple[bool, str]:
    clean = (code_text or "").strip()
    if len(clean) < 10:
        return False, "В буфере обмена нет фрагмента кода для ревью — выдели код и скопируй (Ctrl+C)."
    clipped = clean[:8000]
    prompt = (
        "[СИСТЕМА — Быстрое ревью выделенного кода пользователя. Поставь тег [EXPLAIN] в начале, "
        "разбери возможные баги, граничные случаи и предложи конкретное улучшение/исправленный вариант]:\n"
        f"```\n{clipped}\n```"
    )
    return True, prompt


# ============================================================
# п. 11: Сетевой статус, занятые порты и SSH-туннели
# ============================================================

_tunnels_lock = threading.Lock()
_active_tunnels: dict[int, tuple[subprocess.Popen, str, str]] = {}  # port -> (proc, provider, url)


def list_listening_ports(filter_port: str = "") -> tuple[bool, str]:
    """Показывает локально слушающие TCP-порты с PID и именем процесса."""
    target_port = int(filter_port) if filter_port.strip().isdigit() else None
    rows: list[tuple[int, int, str]] = []

    if psutil is not None:
        try:
            seen: set[tuple[int, int]] = set()
            for conn in psutil.net_connections(kind="tcp"):
                if conn.status != "LISTEN" or not conn.laddr:
                    continue
                port = int(conn.laddr.port)
                if target_port is not None and port != target_port:
                    continue
                pid = int(conn.pid or 0)
                if (port, pid) in seen:
                    continue
                seen.add((port, pid))
                pname = "system"
                if pid > 0:
                    try:
                        pname = psutil.Process(pid).name()
                    except Exception:
                        pname = f"pid:{pid}"
                rows.append((port, pid, pname))
        except Exception:
            pass

    if not rows and not IS_WINDOWS and shutil.which("ss"):
        res = _run_cmd(["ss", "-tlnp"])
        for ln in res.stdout.splitlines()[1:]:
            m_p = re.search(r":(\d+)\s", ln)
            if not m_p:
                continue
            port = int(m_p.group(1))
            if target_port is not None and port != target_port:
                continue
            m_u = re.search(r'"([^"]+)",pid=(\d+)', ln)
            pname = m_u.group(1) if m_u else "unknown"
            pid = int(m_u.group(2)) if m_u else 0
            rows.append((port, pid, pname))

    if not rows:
        if target_port is not None:
            return True, f"Порт {target_port} сейчас свободен."
        return True, "Активных слушающих TCP-портов не обнаружено (или нужны права для просмотра)."

    rows.sort(key=lambda r: r[0])
    lines = [f"• :{port} — {pname} (PID {pid})" for port, pid, pname in rows[:20]]
    hdr = f"Порт {target_port} занят:" if target_port is not None else f"Слушающие порты ({len(rows)}):"
    return True, hdr + "\n" + "\n".join(lines)


def start_ssh_tunnel(raw_port: str, provider: str = "") -> tuple[bool, str, str]:
    """Поднимает HTTPS SSH-туннель (localhost.run / pinggy) на локальный порт.
    Возвращает (ok, message, public_url)."""
    m_p = re.search(r"\d{2,5}", str(raw_port or ""))
    if not m_p:
        return False, "Укажи номер локального порта (например: 8000 или 3000).", ""
    port = int(m_p.group())
    if not (1 <= port <= 65535):
        return False, f"Некорректный порт: {port}", ""

    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return False, "Клиент ssh не найден в PATH.", ""

    prov = (provider or str(load_settings().get("dev_tunnel_provider") or "localhost.run")).strip().lower()
    if "pinggy" in prov:
        prov_name = "pinggy"
        cmd = [
            ssh_bin, "-p", "443", "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30",
            "-o", "BatchMode=yes", "-R", f"0:localhost:{port}", "a.pinggy.io",
        ]
    else:
        prov_name = "localhost.run"
        cmd = [
            ssh_bin, "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30",
            "-o", "BatchMode=yes", "-R", f"80:localhost:{port}", "nokey@localhost.run",
        ]

    # Если туннель на этот порт уже открыт — возвращаем существующую ссылку
    with _tunnels_lock:
        existing = _active_tunnels.get(port)
        if existing and existing[0].poll() is None:
            return True, f"Туннель на порт {port} уже работает ({existing[1]}): {existing[2]}", existing[2]

    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "bufsize": 1,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(cmd, **kwargs)
    except Exception as e:
        return False, f"Не удалось запустить ssh: {e}", ""

    found_url: list[str] = []
    ready_ev = threading.Event()

    def _reader() -> None:
        if not proc.stdout:
            return
        for line in proc.stdout:
            m = _RE_TUNNEL_URL.search(line)
            if m and not found_url:
                found_url.append(m.group(0).rstrip(".,;)"))
                ready_ev.set()

    threading.Thread(target=_reader, daemon=True).start()
    ready_ev.wait(timeout=12.0)

    if found_url:
        url = found_url[0]
        with _tunnels_lock:
            _active_tunnels[port] = (proc, prov_name, url)
        return True, f"Подняла туннель на порт {port} ({prov_name}): {url}", url

    if proc.poll() is not None:
        return False, f"SSH-туннель ({prov_name}) завершился сразу — проверь интернет или доступность {prov_name}.", ""

    with _tunnels_lock:
        _active_tunnels[port] = (proc, prov_name, "")
    return True, f"Туннель на порт {port} ({prov_name}) запущен, но публичная ссылка ещё не появилась.", ""


def stop_ssh_tunnel(raw_port: str = "all") -> tuple[bool, str]:
    clean = (raw_port or "all").strip().lower()
    with _tunnels_lock:
        if clean in ("", "all", "все", "всё"):
            if not _active_tunnels:
                return True, "Активных SSH-туннелей нет."
            cnt = 0
            for p_num, (proc, _prov, _u) in list(_active_tunnels.items()):
                try:
                    proc.terminate()
                except Exception:
                    pass
                _active_tunnels.pop(p_num, None)
                cnt += 1
            return True, f"Остановила все SSH-туннели ({cnt})."

        m_p = re.search(r"\d{2,5}", clean)
        if not m_p:
            return False, "Укажи номер порта или «all»."
        port = int(m_p.group())
        item = _active_tunnels.pop(port, None)
        if not item:
            return True, f"На порту {port} нет активного туннеля."
        try:
            item[0].terminate()
        except Exception:
            pass
        return True, f"Остановила SSH-туннель на порту {port}."


def stop_all_tunnels() -> None:
    stop_ssh_tunnel("all")


def execute_dev_command(action: str, arg: str = "") -> tuple[bool, str, str]:
    """Универсальный обработчик команд Dev Co-Pilot.
    Возвращает (ok, message, copy_to_clipboard_text)."""
    if not is_module_enabled("dev_copilot"):
        return False, "Модуль «Dev Co-Pilot» выключен в Настройках → Модули.", ""

    act = (action or "").strip().lower()
    if act == "dev_log_watch":
        ok, msg = log_watcher.set_watch_file(arg)
        return ok, msg, ""
    if act == "dev_git_diff":
        ok, msg = git_status_and_diff(arg)
        return ok, msg, ""
    if act == "dev_git_push":
        parts = [p.strip() for p in arg.split("|", 1)]
        msg_c = parts[0] if parts else ""
        repo_p = parts[1] if len(parts) > 1 else ""
        ok, msg = git_commit_and_push(msg_c, repo_path=repo_p, push=True)
        return ok, msg, ""
    if act == "dev_github":
        ok, msg = github_check_activity(arg)
        return ok, msg, ""
    if act == "dev_code_search":
        ok, msg = search_projects_code(arg)
        return ok, msg, ""
    if act == "dev_ports":
        ok, msg = list_listening_ports(arg)
        return ok, msg, ""
    if act == "dev_tunnel_start":
        parts = [p.strip() for p in arg.split("|", 1)]
        port_s = parts[0] if parts else ""
        prov = parts[1] if len(parts) > 1 else ""
        ok, msg, url = start_ssh_tunnel(port_s, provider=prov)
        return ok, msg, url
    if act == "dev_tunnel_stop":
        ok, msg = stop_ssh_tunnel(arg or "all")
        return ok, msg, ""
    return False, f"Неизвестная команда dev_copilot: {action}", ""
