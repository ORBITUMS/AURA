"""Единый шинный логгер AURA 6.0: дублирование stdout/stderr в browser_profile/aura.log
с ротацией (до 2 МБ), мгновенным flush() и категориями (INFO, WARN, ERROR, TG, CMD, QUICK, SYS)."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading

from config import LOG_FILE

_lock = threading.Lock()
_installed = False
_orig_stdout = None
_orig_stderr = None
_aura_logger: logging.Logger | None = None

_LEVEL_MAP: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class _FlushingRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler с принудительным flush() после каждой записи, чтобы логи не терялись при краше."""

    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        try:
            self.flush()
        except Exception:
            pass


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
                if "\n" in data:
                    self._orig.flush()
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
    """Подключает _FlushingRotatingFileHandler (2 МБ, 2 бэкапа) и перехватывает stdout/stderr."""
    global _installed, _orig_stdout, _orig_stderr, _aura_logger
    target = Path(log_path or LOG_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    if _installed:
        return target

    logger = logging.getLogger("aura")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    handler = _FlushingRotatingFileHandler(
        str(target),
        maxBytes=2 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)

    _orig_stdout = sys.stdout
    _orig_stderr = sys.stderr
    _aura_logger = logger

    sys.stdout = _TeeStream(_orig_stdout, logger, logging.INFO)
    sys.stderr = _TeeStream(_orig_stderr, logger, logging.ERROR)
    _installed = True
    return target


def log(category: str, message: str, level: str = "INFO") -> None:
    """Структурированная запись в лог с мгновенным flush() без двойного дублирования."""
    cat = (category or "INFO").strip().upper()
    lvl_name = (level or "INFO").strip().upper()
    lvl_num = _LEVEL_MAP.get(lvl_name, logging.INFO)
    formatted = f"[{cat}] {message}"

    if _installed and _aura_logger is not None:
        stream = _orig_stderr if lvl_num >= logging.ERROR else _orig_stdout
        if stream is not None:
            try:
                stream.write(formatted + "\n")
                stream.flush()
            except Exception:
                pass
        try:
            _aura_logger.log(lvl_num, formatted)
        except Exception:
            pass
        return

    print(formatted, flush=True)


def log_info(category: str, message: str) -> None:
    log(category, message, level="INFO")


def log_warn(category: str, message: str) -> None:
    log(category, message, level="WARN")


def log_error(category: str, message: str) -> None:
    log(category, message, level="ERROR")


def log_tg(message: str) -> None:
    log("TG", message, level="INFO")


def log_cmd(message: str) -> None:
    log("CMD", message, level="INFO")


def log_quick(message: str) -> None:
    log("QUICK", message, level="INFO")


def get_recent_logs(max_lines: int = 120) -> str:
    """Возвращает последние N строк из browser_profile/aura.log для копирования в буфер обмена."""
    if not LOG_FILE.exists():
        return "Файл логов aura.log пока пуст."
    try:
        lines = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-max(10, int(max_lines)):])
    except Exception as e:
        return f"Не удалось прочитать aura.log: {e}"
