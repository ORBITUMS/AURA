"""Единый логгер AURA 5.7: дублирование stdout/stderr в browser_profile/aura.log с ротацией (до 2 МБ)."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading

from config import LOG_FILE

_lock = threading.Lock()
_installed = False


class _TeeStream:
    def __init__(self, orig_stream, logger: logging.Logger, level: int):
        self._orig = orig_stream
        self._logger = logger
        self._level = level
        self._buf = ""

    def write(self, data: str) -> int:
        if not data:
            return 0
        if self._orig is not None:
            try:
                self._orig.write(data)
            except Exception:
                pass
        with _lock:
            self._buf += data
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                clean = line.rstrip("\r")
                if clean:
                    try:
                        self._logger.log(self._level, clean)
                    except Exception:
                        pass
        return len(data)

    def flush(self) -> None:
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass
        with _lock:
            if self._buf.strip():
                try:
                    self._logger.log(self._level, self._buf.rstrip("\r\n"))
                except Exception:
                    pass
                self._buf = ""

    def isatty(self) -> bool:
        try:
            return bool(self._orig and self._orig.isatty())
        except Exception:
            return False

    def __getattr__(self, name):
        return getattr(self._orig, name)


def setup_logging(log_path: Path | None = None) -> Path:
    """Подключает RotatingFileHandler (2 МБ, 2 бэкапа) и перехватывает stdout/stderr."""
    global _installed
    target = Path(log_path or LOG_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    if _installed:
        return target

    logger = logging.getLogger("aura")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    handler = RotatingFileHandler(
        str(target),
        maxBytes=2 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)

    sys.stdout = _TeeStream(sys.stdout, logger, logging.INFO)
    sys.stderr = _TeeStream(sys.stderr, logger, logging.ERROR)
    _installed = True
    return target


def get_recent_logs(max_lines: int = 120) -> str:
    """Возвращает последние N строк из browser_profile/aura.log для копирования в буфер обмена."""
    if not LOG_FILE.exists():
        return "Файл логов aura.log пока пуст."
    try:
        lines = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-max(10, int(max_lines)):])
    except Exception as e:
        return f"Не удалось прочитать aura.log: {e}"
