"""[Модуль] Глобальные горячие клавиши AURA (скрытие, микрофон, окно чата, скриншот, скрин по таймеру)."""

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
    "title": "Глобальные горячие клавиши",
    "description": "Хоткеи для скрытия оверлея, микрофона, фокуса поля ввода, снимка экрана и снимка по таймеру.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Глобальные горячие клавиши",
    "guide_body": (
        "Работают из любого окна или игры (все комбинации меняются в Настройки → Горячие клавиши):\n"
        "• Alt+A — спрятать / вернуть оверлей\n"
        "• Alt+C — открыть и сфокусировать окно чата, чтобы сразу писать\n"
        "• Alt+M — включить голосовой ввод (микрофон)\n"
        "• Alt+S — мгновенный снимок экрана\n"
        "• Alt+D — снимок экрана по таймеру\n\n"
        "На Windows работает нативно через WinAPI, на Linux — через пакет pynput (pip install pynput)."
    ),
}

IS_WINDOWS = sys.platform == "win32"

HOTKEY_DEFAULTS: dict[str, tuple[str, str]] = {
    "toggle_overlay": ("global_hotkey_combo", "alt+a"),
    "focus_chat": ("hotkey_chat", "alt+c"),
    "mic": ("hotkey_mic", "alt+m"),
    "screen": ("hotkey_screen", "alt+s"),
    "delayed_screen": ("hotkey_delayed_screen", "alt+d"),
}

HOTKEY_LABELS: dict[str, str] = {
    "toggle_overlay": "Скрыть / показать оверлей",
    "focus_chat": "Открыть окно чата (писать ей)",
    "mic": "Включить микрофон",
    "screen": "Мгновенный снимок экрана",
    "delayed_screen": "Снимок экрана по таймеру",
}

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


def is_hotkey_enabled(action: str) -> bool:
    if action not in HOTKEY_DEFAULTS:
        return False
    return bool(load_settings().get(f"hotkey_enabled_{action}", True))


def set_hotkey_enabled(action: str, enabled: bool) -> None:
    if action in HOTKEY_DEFAULTS:
        update_settings(**{f"hotkey_enabled_{action}": bool(enabled)})


def get_hotkey_combo(action: str = "toggle_overlay") -> str:
    key, default = HOTKEY_DEFAULTS.get(action, ("global_hotkey_combo", "alt+a"))
    raw = str(load_settings().get(key, default) or default).strip().lower()
    return raw or default


def set_hotkey_combo(combo: str, action: str = "toggle_overlay") -> str:
    key, default = HOTKEY_DEFAULTS.get(action, ("global_hotkey_combo", "alt+a"))
    clean = "+".join(p.strip().lower() for p in combo.split("+") if p.strip())
    if not clean:
        set_hotkey_enabled(action, False)
        return get_hotkey_combo(action)
    update_settings(**{key: clean})
    return clean


def get_all_hotkeys() -> dict[str, str]:
    return {action: get_hotkey_combo(action) for action in HOTKEY_DEFAULTS}


def get_active_hotkeys() -> dict[str, str]:
    """Возвращает только включённые хоткеи с непустой комбинацией."""
    active: dict[str, str] = {}
    for action in HOTKEY_DEFAULTS:
        if not is_hotkey_enabled(action):
            continue
        combo = get_hotkey_combo(action)
        if combo:
            active[action] = combo
    return active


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
    """Кроссплатформенный слушатель набора глобальных хоткеев (WinAPI на Windows, pynput на Linux/macOS)."""

    def __init__(self, on_action: Callable[[str], None]):
        self._on_action = on_action
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._pynput_listener = None
        self._win_thread_id: int | None = None
        self._last_fire: dict[str, float] = {}

    def _fire_debounced(self, action: str) -> None:
        now = time.monotonic()
        if (now - self._last_fire.get(action, 0.0)) < 0.35:
            return
        self._last_fire[action] = now
        try:
            self._on_action(action)
        except Exception as e:
            print(f"[Hotkey] Ошибка обработчика ({action}): {e}")

    def start(self) -> bool:
        self.stop()
        if not is_module_enabled("global_hotkey"):
            return False

        combos = get_active_hotkeys()
        if not combos:
            print("[Hotkey] Все отдельные хоткеи выключены.")
            return False
        self._stop_event.clear()

        if IS_WINDOWS:
            return self._start_windows(combos)
        return self._start_pynput(combos)

    def _start_windows(self, combos: dict[str, str]) -> bool:
        parsed: list[tuple[int, str, str, int, int]] = []
        for idx, (action, combo) in enumerate(combos.items(), start=1):
            parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
            mods = 0x4000  # MOD_NOREPEAT
            vk = 0
            for p in parts:
                if p in _WIN_MOD_MAP:
                    mods |= _WIN_MOD_MAP[p]
                else:
                    vk = _WIN_VK_MAP.get(p.upper(), _WIN_VK_MAP.get(p, 0))
            if vk:
                parsed.append((idx, action, combo, mods, vk))

        if not parsed:
            return False

        def win_loop() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._win_thread_id = kernel32.GetCurrentThreadId()
            id_to_action: dict[int, str] = {}
            registered_labels: list[str] = []

            for hid, action, combo, mods, vk in parsed:
                if user32.RegisterHotKey(None, hid, mods, vk):
                    id_to_action[hid] = action
                    registered_labels.append(f"{action}={combo.upper()}")
                else:
                    print(f"[Hotkey] Не удалось зарегистрировать {combo.upper()} ({action}).")

            if not id_to_action:
                self._win_thread_id = None
                return

            print(f"[Hotkey] Активны (WinAPI): {', '.join(registered_labels)}")
            msg = wintypes.MSG()
            try:
                while not self._stop_event.is_set():
                    ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if ret <= 0:
                        break
                    if msg.message == 0x0312 and msg.wParam in id_to_action:
                        self._fire_debounced(id_to_action[msg.wParam])
            finally:
                for hid in id_to_action:
                    user32.UnregisterHotKey(None, hid)
                self._win_thread_id = None
                print("[Hotkey] Остановлены (WinAPI).")

        self._thread = threading.Thread(target=win_loop, daemon=True)
        self._thread.start()
        return True

    def _start_pynput(self, combos: dict[str, str]) -> bool:
        try:
            from pynput import keyboard as pynput_kb
        except ImportError:
            print("[Hotkey] Для глобальных хоткеев на Linux установи pynput: pip install pynput")
            return False

        mapping: dict[str, Callable[[], None]] = {}
        labels: list[str] = []
        for action, combo in combos.items():
            pynput_str = _to_pynput_combo(combo)
            if pynput_str not in mapping:
                mapping[pynput_str] = lambda a=action: self._fire_debounced(a)
                labels.append(f"{action}={combo.upper()}")

        if not mapping:
            return False
        try:
            listener = pynput_kb.GlobalHotKeys(mapping)
            listener.daemon = True
            listener.start()
            self._pynput_listener = listener
            print(f"[Hotkey] Активны: {', '.join(labels)}")
            return True
        except Exception as e:
            print(f"[Hotkey] Не удалось запустить слушатель: {e}")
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
