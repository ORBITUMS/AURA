"""[Модуль] Глобальный хоткей вызова и скрытия оверлея (Windows / Linux)."""

import ctypes
from ctypes import wintypes
import sys
import threading
import time
from typing import Callable

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "global_hotkey",
    "title": "Глобальный хоткей скрытия",
    "description": "Быстро прячет и возвращает оверлей одной комбинацией клавиш (по умолчанию Alt+A).",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Глобальный хоткей (Alt+A)",
    "guide_body": (
        "Нажми выбранную комбинацию клавиш (по умолчанию Alt+A) из любого окна или игры — "
        "помощница и все её диалоговые окна мгновенно спрячутся, а при повторном нажатии вернутся.\n"
        "Комбинацию можно поменять в Настройки → Глобальный хоткей. "
        "На Windows работает без лишних библиотек (через WinAPI), на Linux — через пакет pynput (pip install pynput)."
    ),
    "settings": [
        {
            "key": "global_hotkey_combo",
            "label": "Комбинация клавиш",
            "type": "choice",
            "default": "alt+a",
            "options": [
                ("alt+a", "Alt + A"),
                ("ctrl+alt+a", "Ctrl + Alt + A"),
                ("alt+q", "Alt + Q"),
                ("ctrl+shift+a", "Ctrl + Shift + A"),
                ("f9", "F9"),
            ],
        }
    ],
}

IS_WINDOWS = sys.platform == "win32"

_DEFAULT_COMBO = "alt+a"
_WIN_MOD_MAP = {
    "alt": 0x0001,
    "ctrl": 0x0002,
    "control": 0x0002,
    "shift": 0x0004,
    "win": 0x0008,
    "super": 0x0008,
}
_WIN_VK_MAP = {
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    "space": 0x20,
    "tab": 0x09,
}


def get_hotkey_combo() -> str:
    raw = str(load_settings().get("global_hotkey_combo", _DEFAULT_COMBO) or _DEFAULT_COMBO).strip().lower()
    return raw or _DEFAULT_COMBO


def set_hotkey_combo(combo: str) -> str:
    clean = "+".join(p.strip().lower() for p in combo.split("+") if p.strip()) or _DEFAULT_COMBO
    update_settings(global_hotkey_combo=clean)
    return clean


def _to_pynput_combo(combo: str) -> str:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    mapped: list[str] = []
    for p in parts:
        if p in ("ctrl", "control"):
            mapped.append("<ctrl>")
        elif p == "alt":
            mapped.append("<alt>")
        elif p == "shift":
            mapped.append("<shift>")
        elif p in ("win", "super", "cmd"):
            mapped.append("<cmd>")
        elif p.startswith("f") and p[1:].isdigit():
            mapped.append(f"<{p}>")
        elif len(p) == 1:
            mapped.append(p)
        else:
            mapped.append(f"<{p}>")
    return "+".join(mapped) if mapped else "<alt>+a"


class GlobalHotkeyController:
    """Кроссплатформенный слушатель глобального хоткея (WinAPI на Windows, pynput на Linux/macOS)."""

    def __init__(self, on_trigger: Callable[[], None]):
        self._on_trigger = on_trigger
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._pynput_listener = None
        self._win_thread_id: int | None = None
        self._active_combo: str = ""
        self._last_fire: float = 0.0

    def _fire_debounced(self) -> None:
        now = time.monotonic()
        if (now - self._last_fire) < 0.35:
            return
        self._last_fire = now
        try:
            self._on_trigger()
        except Exception as e:
            print(f"[Hotkey] Ошибка обработчика: {e}")

    def start(self, combo: str | None = None) -> bool:
        self.stop()
        if not is_module_enabled("global_hotkey"):
            return False

        target = (combo or get_hotkey_combo()).strip().lower()
        self._active_combo = target
        self._stop_event.clear()

        if IS_WINDOWS:
            return self._start_windows(target)
        return self._start_pynput(target)

    def _start_windows(self, combo: str) -> bool:
        parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
        mods = 0x4000  # MOD_NOREPEAT
        vk = 0
        for p in parts:
            if p in _WIN_MOD_MAP:
                mods |= _WIN_MOD_MAP[p]
            else:
                vk = _WIN_VK_MAP.get(p.upper(), _WIN_VK_MAP.get(p, 0))
        if not vk:
            print(f"[Hotkey] Не удалось разобрать клавишу «{combo}» для Windows.")
            return False

        def win_loop() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._win_thread_id = kernel32.GetCurrentThreadId()
            hotkey_id = 1
            if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
                print(f"[Hotkey] Не удалось зарегистрировать {combo.upper()} (возможно, занят другой программой).")
                return
            print(f"[Hotkey] Глобальный хоткей активен (WinAPI): {combo.upper()}")
            msg = wintypes.MSG()
            try:
                while not self._stop_event.is_set():
                    ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if ret <= 0:
                        break
                    if msg.message == 0x0312 and msg.wParam == hotkey_id:
                        self._fire_debounced()
            finally:
                user32.UnregisterHotKey(None, hotkey_id)
                self._win_thread_id = None
                print("[Hotkey] Остановлен (WinAPI).")

        self._thread = threading.Thread(target=win_loop, daemon=True)
        self._thread.start()
        return True

    def _start_pynput(self, combo: str) -> bool:
        try:
            from pynput import keyboard as pynput_kb
        except ImportError:
            print("[Hotkey] Для глобального хоткея на Linux установи pynput: pip install pynput")
            return False

        pynput_str = _to_pynput_combo(combo)
        try:
            listener = pynput_kb.GlobalHotKeys({pynput_str: self._fire_debounced})
            listener.daemon = True
            listener.start()
            self._pynput_listener = listener
            print(f"[Hotkey] Глобальный хоткей активен: {combo.upper()} ({pynput_str})")
            return True
        except Exception as e:
            print(f"[Hotkey] Не удалось запустить слушатель {combo.upper()}: {e}")
            return False

    def stop(self) -> None:
        self._stop_event.set()
        if self._pynput_listener is not None:
            try:
                self._pynput_listener.stop()
            except Exception:
                pass
            self._pynput_listener = None
        if IS_WINDOWS and self._win_thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._win_thread_id, 0x0012, 0, 0)
            except Exception:
                pass
