"""[Модуль] Безопасный Shell / Terminal-агент AURA 5.9.1 (bash / PowerShell):
- Выполняет системные команды терминала по просьбе пользователя.
- Безопасные команды чтения (df, free, ps, ss, ls, ping и др.) могут выполняться сразу.
- Опасные или изменяющие систему команды (rm, kill, sudo, docker prune, shutdown и т.д.)
  ВСЕГДА требуют подтверждения «да / нет» (без обращения к LLM).
- Катастрофические команды (rm -rf /, mkfs, format c:, fork-бомбы) жёстко заблокированы."""

from dataclasses import dataclass
import re
import subprocess
import sys
import threading
import time

from core.module_manager import is_module_enabled
from core.settings import load_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "shell_agent",
    "title": "Shell / Terminal-агент (JARVIS)",
    "description": "Выполнение bash / PowerShell команд по просьбе с жёсткой защитой и подтверждением «да/нет» для опасных действий.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Shell / Terminal-агент",
    "guide_body": (
        "Позволяет Ауре выполнять консольные команды на твоём ПК (Linux bash / Windows PowerShell):\n"
        "• «Проверь свободное место на диске» / «Покажи процессы на порту 8080» — безопасные команды чтения выполняются сразу.\n"
        "• «Убей процесс на порту 8080» / «Почисти кэш docker» — перед выполнением Аура покажет точную команду и спросит «Выполнить? (да / нет)».\n"
        "• Разрушительные команды (форматирование диска, удаление корня и т.п.) заблокированы на уровне кода."
    ),
    "prompt_hint": (
        "Модуль Shell-агента: для выполнения терминальной команды используй [SYS_CMD: shell_run | команда]. "
        "Пиши короткую, точную команду под ОС пользователя (Linux bash или Windows PowerShell)."
    ),
    "settings": [
        {
            "key": "shell_auto_safe",
            "label": "Выполнять безопасные команды чтения без подтверждения",
            "type": "bool",
            "default": True,
            "hint": "df, free, ls, ps, ss, netstat, uptime, ip, ping и т.д. Опасные команды всегда требуют «да/нет».",
        },
        {
            "key": "shell_timeout_sec",
            "label": "Таймаут выполнения команды (сек)",
            "type": "choice",
            "default": 25,
            "options": [(10, "10 сек"), (25, "25 сек (стандарт)"), (45, "45 сек"), (90, "90 сек")],
        },
    ],
}

# Катастрофические паттерны — абсолютный запрет даже с подтверждением
_HARD_BLOCK_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+/(?:\s|$|\*)", re.IGNORECASE),
    re.compile(r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*r[a-zA-Z]*\s+/(?:\s|$|\*)", re.IGNORECASE),
    re.compile(r"\bmkfs(?:\.[a-z0-9]+)?\b", re.IGNORECASE),
    re.compile(r"\bdd\s+if=.*of=/dev/(?:sd|nvme|vd|hd)", re.IGNORECASE),
    re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"),
    re.compile(r"\bformat\s+[a-z]:", re.IGNORECASE),
    re.compile(r"\b(?:rd|rmdir|del)\s+/(?:s|q).*c:\\(?:\s|$|\*)", re.IGNORECASE),
    re.compile(r"\bremove-item\b.*-recurse.*c:\\(?:\s|$|\*)", re.IGNORECASE),
    re.compile(r">\s*/dev/(?:sd|nvme|vd|hd)", re.IGNORECASE),
)

# Безопасные команды только для чтения (первое слово команды)
_SAFE_READ_BINS: set[str] = {
    "ls", "dir", "pwd", "whoami", "id", "uname", "hostname", "uptime", "date", "cal",
    "df", "du", "free", "lsblk", "lscpu", "lspci", "lsusb", "ps", "top", "pgrep",
    "ss", "netstat", "ip", "ifconfig", "ping", "dig", "nslookup", "curl",
    "cat", "head", "tail", "wc", "grep", "rg", "find", "which", "where", "whereis",
    "env", "printenv", "nvidia-smi", "rocm-smi", "sensors", "systemctl",
    "git", "python", "python3", "go", "node", "npm", "docker", "get-process",
    "get-childitem", "get-location", "get-content", "get-date", "systeminfo",
}

# Признаки мутации / опасности — требуют явного подтверждения «да / нет»
_MUTATING_TOKENS: tuple[str, ...] = (
    "rm ", "rm\t", "rmdir", "unlink", "del ", "erase ", "remove-item",
    "mv ", "move ", "cp ", "copy ", "chmod", "chown", "sudo ", "su ",
    "kill", "pkill", "killall", "taskkill", "stop-process", "fuser -k",
    "shutdown", "reboot", "poweroff", "halt", "init ",
    "apt ", "apt-get", "dpkg", "dnf ", "pacman", "winget", "choco", "brew ",
    "pip install", "pip uninstall", "npm install", "npm uninstall",
    "docker rm", "docker rmi", "docker stop", "docker kill", "docker system prune", "docker volume",
    "git push", "git reset", "git checkout", "git clean", "git rebase", "git merge",
    "systemctl start", "systemctl stop", "systemctl restart", "systemctl disable", "systemctl enable",
    ">", ">>", "| sh", "| bash", "| powershell", "curl -x post", "curl -x delete", "curl -x put",
)

_YES_WORDS = {"да", "давай", "выполни", "выполняй", "запусти", "подтверждаю", "ок", "окей", "ага", "yes", "y"}
_NO_WORDS = {"нет", "неа", "отмена", "отмени", "не надо", "стой", "стоп", "no", "n"}


@dataclass
class _PendingShell:
    command: str
    reason: str
    created_at: float


_lock = threading.Lock()
_pending: _PendingShell | None = None


def classify_command(command: str) -> tuple[str, str]:
    """Возвращает (level, reason): 'blocked' | 'confirm' | 'safe'."""
    cmd = (command or "").strip()
    if not cmd:
        return "blocked", "Пустая команда."

    for pat in _HARD_BLOCK_PATTERNS:
        if pat.search(cmd):
            return "blocked", "Команда заблокирована системой безопасности AURA (риск потери данных ОС)."

    low = cmd.lower()
    # Цепочки команд (&&, ;, ||) всегда подтверждаем
    if any(sep in low for sep in ("&&", "||", ";", "`", "$(")):
        return "confirm", "составная команда"

    low_no_devnull = re.sub(r"\b[12]?>\s*/dev/null\b", "", low)
    for tok in _MUTATING_TOKENS:
        if tok in low_no_devnull:
            return "confirm", f"изменяющее/системное действие ({tok.strip()})"

    first = low.split()[0].strip("\"'")
    if first in _SAFE_READ_BINS:
        if first == "git":
            sub = low.split()[1] if len(low.split()) > 1 else ""
            if sub not in ("status", "log", "diff", "branch", "remote", "show", "tag", "--version", "-v", "rev-parse", "ls-files"):
                return "confirm", f"git {sub}"
        if first == "docker":
            sub = low.split()[1] if len(low.split()) > 1 else ""
            if sub not in ("ps", "images", "logs", "stats", "info", "version"):
                return "confirm", f"docker {sub}"
        if first == "systemctl":
            sub = low.split()[1] if len(low.split()) > 1 else ""
            if sub not in ("status", "is-active", "list-units"):
                return "confirm", f"systemctl {sub}"
        if first == "curl" and any(fl in low for fl in (" -o ", " -O", " -d ", " --data", " -f ")):
            return "confirm", "curl с записью/отправкой данных"
        return "safe", "команда чтения"

    return "confirm", "неизвестная консольная команда"


def _execute_now(command: str) -> tuple[bool, str]:
    s = load_settings()
    try:
        timeout = max(5, min(120, int(s.get("shell_timeout_sec", 25))))
    except Exception:
        timeout = 25

    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "check": False,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
        cmd_args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command]
    else:
        cmd_args = ["bash", "-lc", command]

    try:
        res = subprocess.run(cmd_args, **kwargs)
        stdout = (res.stdout or "").strip()
        stderr = (res.stderr or "").strip()
        combined = stdout
        if stderr:
            combined = f"{combined}\n[stderr]\n{stderr}".strip() if combined else f"[stderr]\n{stderr}"
        if len(combined) > 3500:
            combined = combined[:3500] + f"\n...[обрезано, всего {len(combined)} симв.]"
        if not combined:
            combined = "(команда завершилась без вывода)"
        ok = res.returncode == 0
        header = f"$ {command} (код {res.returncode})"
        print(f"[ShellAgent] {header}")
        return ok, f"{header}\n{combined}"
    except subprocess.TimeoutExpired:
        return False, f"Команда «{command}» превысила таймаут ({timeout} сек) и была остановлена."
    except Exception as e:
        return False, f"Ошибка запуска команды «{command}»: {e}"


def has_pending_confirmation() -> bool:
    global _pending
    with _lock:
        if _pending and (time.monotonic() - _pending.created_at) > 90.0:
            _pending = None
        return _pending is not None


def request_shell_command(command: str) -> tuple[bool, str, bool]:
    """Проверяет и выполняет команду или ставит её на подтверждение.
    Возвращает (ok, message, executed_now)."""
    global _pending
    if not is_module_enabled("shell_agent"):
        return False, "Модуль «Shell / Terminal-агент» выключен в Настройках → Модули.", False

    clean = (command or "").strip()
    level, reason = classify_command(clean)
    if level == "blocked":
        return False, reason, False

    auto_safe = bool(load_settings().get("shell_auto_safe", True))
    if level == "safe" and auto_safe:
        ok, out = _execute_now(clean)
        return ok, out, True

    with _lock:
        _pending = _PendingShell(command=clean, reason=reason, created_at=time.monotonic())
    print(f"[ShellAgent] Требуется подтверждение ({reason}): {clean}")
    return (
        True,
        f"Подтверди выполнение команды ({reason}):\n`{clean}`\nОтветь «да» чтобы выполнить, или «нет» для отмены.",
        False,
    )


def handle_shell_confirmation(user_text: str) -> tuple[bool, str] | None:
    """Перехватывает «да / нет» пользователя без LLM, если ждём подтверждение shell-команды."""
    global _pending
    with _lock:
        if _pending is None:
            return None
        if (time.monotonic() - _pending.created_at) > 90.0:
            _pending = None
            return None
        low = " ".join((user_text or "").strip().lower().rstrip("!.?").split())
        if low in _YES_WORDS:
            cmd = _pending.command
            _pending = None
        elif low in _NO_WORDS:
            cmd = _pending.command
            _pending = None
            return True, f"Хорошо, отменила выполнение `{cmd}`."
        else:
            return None

    return _execute_now(cmd)
