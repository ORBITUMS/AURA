"""[Модуль] Закрытие окон и программ на ПК по команде (Windows / Linux)."""

import shutil
import subprocess
import sys

from core.module_manager import is_module_enabled

MODULE_META = {
    "id": "window_control",
    "title": "Закрытие окон и программ",
    "description": "Позволяет закрывать указанные окна или приложения фразами «закрой браузер», «выключи спотифай» и т.п.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Закрытие окон и программ",
    "guide_body": (
        "Скажи или напиши «закрой VS Code», «закрой телеграм», «выключи блокнот» — "
        "помощница аккуратно закроет нужное окно или приложение (на Windows через WinAPI/taskkill, "
        "на Linux через wmctrl/pkill). Системные процессы и сама AURA защищены от случайного закрытия."
    ),
}

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

_PROTECTED_NAMES = {
    "aura", "python", "python3", "pythonw", "explorer", "systemd", "gnome-shell",
    "plasmashell", "xorg", "wayland", "dbus", "init", "csrss", "lsass", "svchost",
}

_APP_ALIASES: dict[str, tuple[str, str]] = {
    # alias: (linux_proc, win_exe)
    "браузер": ("firefox", "chrome.exe"),
    "хром": ("chrome", "chrome.exe"),
    "chrome": ("chrome", "chrome.exe"),
    "фаерфокс": ("firefox", "firefox.exe"),
    "firefox": ("firefox", "firefox.exe"),
    "телеграм": ("telegram-desktop", "Telegram.exe"),
    "тг": ("telegram-desktop", "Telegram.exe"),
    "telegram": ("telegram-desktop", "Telegram.exe"),
    "дискорд": ("discord", "Discord.exe"),
    "discord": ("discord", "Discord.exe"),
    "вскод": ("code", "Code.exe"),
    "vscode": ("code", "Code.exe"),
    "vs code": ("code", "Code.exe"),
    "стим": ("steam", "steam.exe"),
    "steam": ("steam", "steam.exe"),
    "спотифай": ("spotify", "Spotify.exe"),
    "spotify": ("spotify", "Spotify.exe"),
    "блокнот": ("gedit", "notepad.exe"),
    "notepad": ("gedit", "notepad.exe"),
    "калькулятор": ("gnome-calculator", "CalculatorApp.exe"),
    "плеер": ("mpv", "mpv.exe"),
    "mpv": ("mpv", "mpv.exe"),
}


def close_window_or_app(target: str) -> tuple[bool, str]:
    """Аккуратно закрывает окно по заголовку или приложение по имени."""
    if not is_module_enabled("window_control"):
        return False, "Модуль «Закрытие окон и программ» выключен в настройках."

    clean = (target or "").strip().strip("«»\"'.,!?")
    if not clean:
        return False, "Не указано, какое окно или программу закрыть."

    low = clean.lower()
    if any(p == low or p in low.split() for p in _PROTECTED_NAMES):
        return False, f"Не буду закрывать защищённый процесс «{clean}»!"

    alias = _APP_ALIASES.get(low)

    if IS_WINDOWS:
        # 1. Сначала пробуем мягко закрыть окно по заголовку через WinAPI (WM_CLOSE)
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            closed_titles: list[str] = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def _enum_cb(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if title and low in title.lower() and "aura" not in title.lower():
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                    closed_titles.append(title)
                return True

            user32.EnumWindows(_enum_cb, 0)
            if closed_titles:
                print(f"[WindowControl] WM_CLOSE -> {closed_titles[0]}")
                return True, f"Закрыла окно «{closed_titles[0][:40]}»."
        except Exception as e:
            print(f"[WindowControl] WinAPI предупреждение: {e}")

        # 2. Если по заголовку не нашлось — пробуем taskkill по известному exe
        exe = alias[1] if alias else (clean if low.endswith(".exe") else f"{clean}.exe")
        res = subprocess.run(
            ["taskkill", "/IM", exe, "/T"],
            capture_output=True,
            text=True,
            creationflags=_CREATE_NO_WINDOW,
            check=False,
        )
        if res.returncode == 0:
            print(f"[WindowControl] taskkill -> {exe}")
            return True, f"Закрыла программу «{clean}»."
        return False, f"Не нашла открытое окно или процесс «{clean}»."

    # Linux: сначала wmctrl -c (мягкое закрытие окна по заголовку)
    wmctrl = shutil.which("wmctrl")
    if wmctrl:
        res = subprocess.run([wmctrl, "-c", clean], capture_output=True, text=True, check=False)
        if res.returncode == 0:
            print(f"[WindowControl] wmctrl -c -> {clean}")
            return True, f"Закрыла окно «{clean}»."

    proc_name = alias[0] if alias else clean
    pkill = shutil.which("pkill")
    if pkill:
        res = subprocess.run([pkill, "-i", "-f", proc_name], capture_output=True, text=True, check=False)
        if res.returncode == 0:
            print(f"[WindowControl] pkill -> {proc_name}")
            return True, f"Закрыла «{clean}»."

    return False, f"Не нашла открытое окно или программу «{clean}»."
