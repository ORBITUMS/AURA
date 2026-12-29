"""[Модуль] Window Watcher: контекстная реакция на активное окно и авто-тихий режим в IDE и играх."""

import shutil
import subprocess
import sys
import time

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "window_watcher",
    "title": "Контекст активного окна (Тихий режим)",
    "description": "Определяет активное приложение: в IDE или полноэкранных играх включает тихий режим, а при смене окна даёт контекст Ауре.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Контекст активного окна (Window Watcher)",
    "guide_body": (
        "Автоматически определяет активное окно (Windows / Linux):\n"
        "• В IDE (VS Code, PyCharm, Cursor, Rider) и играх включает «Тихий режим» — не отвлекает болтовнёй при бездействии.\n"
        "• Не спамит запросами к ИИ по таймеру: передаёт название активного окна Ауре аккуратно вместе с твоим следующим сообщением "
        "(и только если окно сменилось)."
    ),
}

IS_WINDOWS = sys.platform == "win32"

_QUIET_KEYWORDS = (
    "visual studio code", "vscode", "code -", "pycharm", "intellij", "rider", "webstorm",
    "cursor", "android studio", "godot", "blender", "unity", "unreal",
    "counter-strike", "cs2", "dota", "minecraft", "valorant", "cyberpunk", "elden ring",
    "steam", "terraria", "the last of us", "grand theft auto", "gta",
)


def get_active_window_info() -> tuple[str, bool]:
    """Возвращает (заголовок_активного_окна, is_fullscreen)."""
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return "", False
            length = user32.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
            rect = wintypes.RECT()
            is_fs = False
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                sw = user32.GetSystemMetrics(0)
                sh = user32.GetSystemMetrics(1)
                is_fs = (rect.left <= 0 and rect.top <= 0 and rect.right >= sw and rect.bottom >= sh)
            return title, is_fs
        except Exception:
            return "", False

    # Linux (xdotool)
    xdotool = shutil.which("xdotool")
    if xdotool:
        try:
            res = subprocess.run(
                [xdotool, "getactivewindow", "getwindowname"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            title = res.stdout.strip() if res.returncode == 0 else ""
            return title, False
        except Exception:
            pass
    return "", False


def is_quiet_mode_enabled() -> bool:
    return bool(load_settings().get("ww_auto_quiet", True))


def is_context_hint_enabled() -> bool:
    return bool(load_settings().get("ww_send_context", True))


class WindowWatcher:
    """Отслеживает активное окно без спама LLM (ленивая передача контекста при смене окна)."""

    def __init__(self):
        self._last_reported_title: str = ""
        self._last_report_ts: float = 0.0

    def is_user_busy_in_quiet_app(self) -> bool:
        if not is_module_enabled("window_watcher") or not is_quiet_mode_enabled():
            return False
        title, is_fs = get_active_window_info()
        if not title:
            return False
        low = title.lower()
        if "aura" in low:
            return False
        if is_fs:
            return True
        return any(kw in low for kw in _QUIET_KEYWORDS)

    def get_lazy_context_note(self, cooldown_sec: float = 180.0) -> str:
        """
        Возвращает короткую метку [Активное окно: ...] ТОЛЬКО если окно сменилось
        или прошёл cooldown (по умолчанию 3 мин), чтобы не засорять промпт.
        """
        if not is_module_enabled("window_watcher") or not is_context_hint_enabled():
            return ""
        title, _is_fs = get_active_window_info()
        clean = " ".join(title.split())[:70]
        if not clean or "aura" in clean.lower():
            return ""
        now = time.monotonic()
        if clean == self._last_reported_title and (now - self._last_report_ts) < cooldown_sec:
            return ""
        self._last_reported_title = clean
        self._last_report_ts = now
        return f"[Активное окно пользователя: {clean}]"


window_watcher = WindowWatcher()
