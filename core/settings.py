"""Управление настройками AURA 6.0 (settings.json, общий тег, права доступа и [SET_OPT])."""

import json
import re
import threading
from typing import Any, Callable

from config import ACCESS_MODE_DEFAULT, SETTINGS_FILE, TG_PREFIX_TEXT, WEDDING_DEFAULT_PET_NAME

_lock = threading.Lock()
_RE_INT = re.compile(r"-?\d+")
_RE_WIN_SIZE = re.compile(r"^\s*(\d{3,4})\s*[xх×]\s*(\d{3,4})\s*$", flags=re.IGNORECASE)

_BOOL_TRUE = {"true", "1", "yes", "да", "on", "вкл", "включить", "включено"}
_BOOL_FALSE = {"false", "0", "no", "нет", "off", "выкл", "выключить", "выключено"}


def _read_unlocked() -> dict[str, Any]:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"[Settings] Не удалось прочитать settings.json: {e}")
        return {}


def load_settings() -> dict[str, Any]:
    with _lock:
        return _read_unlocked()


def get_setting(key: str, default: Any = None) -> Any:
    return load_settings().get(key, default)


def update_settings(**kwargs: Any) -> dict[str, Any]:
    with _lock:
        data = _read_unlocked()
        data.update(kwargs)
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(SETTINGS_FILE)
        except Exception as e:
            print(f"[Settings] Не удалось сохранить settings.json: {e}")
        return data


# --- Единый тег (над баблом и в Telegram) ---

def get_aura_tag() -> str:
    """Возвращает общий тег AURA (используется одновременно над баблом и как подпись в Telegram)."""
    data = load_settings()
    tag = str(data.get("aura_tag") or data.get("tg_prefix_text") or "").strip()
    return tag or TG_PREFIX_TEXT


def set_aura_tag(raw_tag: str) -> str:
    clean = (raw_tag or "").strip()[:40]
    if not clean:
        clean = TG_PREFIX_TEXT
    update_settings(aura_tag=clean, tg_prefix_text=clean)
    return clean


# --- Права доступа (только хозяин / все собеседники) ---

def get_access_mode() -> str:
    val = str(load_settings().get("access_mode", ACCESS_MODE_DEFAULT)).strip().lower()
    return val if val in ("owner_only", "everyone") else ACCESS_MODE_DEFAULT


def is_owner_only_mode() -> bool:
    return get_access_mode() == "owner_only"


def get_owner_aliases() -> list[str]:
    """Имена/ники хозяина (через запятую), чтобы отличать его в групповых чатах Telegram."""
    raw = str(load_settings().get("owner_tg_name", "")).strip()
    if not raw:
        return []
    return [part.strip().lower() for part in raw.split(",") if part.strip()]


# --- Парсеры для безопасного самоизменения настроек ([SET_OPT: ключ | значение]) ---

def _parse_bool(raw: str) -> bool:
    low = raw.strip().lower()
    if low in _BOOL_TRUE:
        return True
    if low in _BOOL_FALSE:
        return False
    raise ValueError("ожидается вкл/выкл (true/false)")


def _make_int_range(lo: int, hi: int) -> Callable[[str], int]:
    def _parse(raw: str) -> int:
        m = _RE_INT.search(raw)
        if not m:
            raise ValueError(f"ожидается число от {lo} до {hi}")
        return max(lo, min(hi, int(m.group())))

    return _parse


def _make_int_enum(*allowed: int) -> Callable[[str], int]:
    allowed_set = set(allowed)

    def _parse(raw: str) -> int:
        m = _RE_INT.search(raw)
        if not m:
            raise ValueError(f"допустимые значения: {', '.join(map(str, allowed))}")
        val = int(m.group())
        if val not in allowed_set:
            raise ValueError(f"допустимые значения: {', '.join(map(str, allowed))}")
        return val

    return _parse


def _parse_name(raw: str) -> str:
    clean = raw.strip().strip("«»\"'").strip()
    if not (1 <= len(clean) <= 30):
        raise ValueError("имя должно быть от 1 до 30 символов")
    return clean


def _parse_prefix_text(raw: str) -> str:
    clean = raw.strip()
    if not (1 <= len(clean) <= 40):
        raise ValueError("подпись/тег должны быть от 1 до 40 символов")
    return clean


def _parse_sc_player(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("auto", "авто"):
        return "auto"
    if low in ("chromium", "хромиум", "вкладка", "встроенный"):
        return "chromium"
    if low in ("browser", "браузер", "браузерный"):
        return "browser"
    if low in ("mpv", "мпв"):
        return "mpv"
    if low in ("ffplay", "ffmpeg"):
        return "ffplay"
    raise ValueError("auto / mpv / ffplay / chromium / browser")


def _parse_sc_likes_mode(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("auto", "авто"):
        return "auto"
    if low in ("ytdlp", "yt-dlp", "ник", "публичный"):
        return "ytdlp"
    if low in ("chromium", "хромиум", "браузер", "браузерный", "аккаунт"):
        return "chromium"
    raise ValueError("auto / ytdlp / chromium")


def _parse_yt_player(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("browser", "браузер"):
        return "browser"
    if low in ("ffplay", "mpv"):
        return low
    raise ValueError("допустимо: browser, ffplay, mpv")


def _parse_cookies_browser(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("", "off", "none", "нет", "выкл", "выключено"):
        return ""
    if low in ("firefox", "chrome", "edge", "chromium", "opera", "brave"):
        return low
    raise ValueError("допустимо: firefox, chrome, edge, chromium, opera, brave или выкл")


def _parse_win_size(raw: str) -> str:
    m = _RE_WIN_SIZE.match(raw)
    if not m:
        raise ValueError("формат: ШxВ, например 640x360")
    w = max(320, min(1920, int(m.group(1))))
    h = max(180, min(1080, int(m.group(2))))
    return f"{w}x{h}"


def _parse_side(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("left", "слева", "лево"):
        return "left"
    if low in ("right", "справа", "право"):
        return "right"
    raise ValueError("допустимо: left (слева) или right (справа)")


def _parse_stt_mode(raw: str) -> str:
    low = raw.strip().lower()
    if low in ("auto_smart", "smart", "умный", "авто"):
        return "auto_smart"
    if low in ("toggle", "manual", "ручной"):
        return "toggle"
    if low in ("fast", "быстрый"):
        return "fast"
    raise ValueError("допустимо: auto_smart, toggle, fast")


AGENT_SETTING_SPECS: dict[str, dict[str, Any]] = {
    "assistant_name": {"label": "Имя помощницы", "parser": _parse_name, "hint": "текст"},
    "aura_tag": {"label": "Общий тег (бабл + ТГ)", "parser": _parse_prefix_text, "hint": "текст"},
    "wedding_pet_name": {"label": "Ласковое обращение (Свадьба)", "parser": _parse_name, "hint": WEDDING_DEFAULT_PET_NAME},
    "voice_volume": {"label": "Громкость голоса", "parser": _make_int_range(0, 100), "hint": "0..100"},
    "muted": {"label": "Режим без звука", "parser": _parse_bool, "hint": "вкл/выкл"},
    "rvc_pitch": {"label": "Тон RVC", "parser": _make_int_range(-12, 12), "hint": "-12..12"},
    "emotion_fx": {"label": "Аудио-эффекты эмоций", "parser": _parse_bool, "hint": "вкл/выкл"},
    "wake_word_enabled": {"label": "Отклик по имени", "parser": _parse_bool, "hint": "вкл/выкл"},
    "stt_mode": {"label": "Режим микрофона", "parser": _parse_stt_mode, "hint": "auto_smart/toggle/fast"},
    "music_volume": {"label": "Громкость музыки", "parser": _make_int_range(0, 100), "hint": "0..100"},
    "yt_player": {"label": "Плеер YouTube", "parser": _parse_yt_player, "hint": "browser/ffplay/mpv"},
    "sc_player": {"label": "Плеер SoundCloud", "parser": _parse_sc_player, "hint": "auto/mpv/ffplay/chromium/browser"},
    "sc_likes_mode": {"label": "Избранное SoundCloud", "parser": _parse_sc_likes_mode, "hint": "auto/ytdlp/chromium"},
    "sc_username": {"label": "Профиль SoundCloud", "parser": _parse_prefix_text, "hint": "ник или URL"},
    "memory_slot": {"label": "Ячейка памяти", "parser": _make_int_range(1, 3), "hint": "1..3"},
    "yt_audio_only": {"label": "YouTube только звук", "parser": _parse_bool, "hint": "вкл/выкл"},
    "yt_window_size": {"label": "Размер окна YouTube", "parser": _parse_win_size, "hint": "640x360"},
    "yt_cookies_browser": {"label": "Куки yt-dlp", "parser": _parse_cookies_browser, "hint": "firefox/chrome/выкл"},
    "tg_enabled": {"label": "Доступ к Telegram", "parser": _parse_bool, "hint": "вкл/выкл"},
    "tg_auto": {"label": "Автономная отправка в ТГ", "parser": _parse_bool, "hint": "вкл/выкл"},
    "tg_prefix": {"label": "Подпись в ТГ", "parser": _parse_bool, "hint": "вкл/выкл"},
    "tg_prefix_text": {"label": "Общий тег (бабл + ТГ)", "parser": _parse_prefix_text, "target_key": "aura_tag", "hint": "текст"},
    "tg_mute_audio": {"label": "Тихий Telegram в Chromium", "parser": _parse_bool, "hint": "вкл/выкл"},
    "tg_history_limit": {"label": "Лимит истории ТГ", "parser": _make_int_range(5, 30), "hint": "5..30"},
    "chat_duration_min": {"label": "Длительность чата ТГ (мин)", "parser": _make_int_range(2, 30), "hint": "2..30"},
    "memory_enabled": {"label": "Долгосрочная память", "parser": _parse_bool, "hint": "вкл/выкл"},
    "remind_every": {"label": "Интервал напоминаний (сообщ.)", "parser": _make_int_range(2, 10), "hint": "2..10"},
    "second_brain_every": {"label": "Интервал второго мозга", "parser": _make_int_enum(50, 75, 100), "hint": "50/75/100"},
    "delayed_screen_sec": {"label": "Задержка красного глазика (сек)", "parser": _make_int_range(1, 10), "hint": "1..10"},
    "watch_mode": {"label": "Режим наблюдения", "parser": _parse_bool, "hint": "вкл/выкл"},
    "watch_interval_min": {"label": "Интервал наблюдения (мин)", "parser": _make_int_range(1, 60), "hint": "1..60"},
    "idle_timeout_min": {"label": "Таймаут бездействия (мин)", "parser": _make_int_range(1, 120), "hint": "1..120"},
    "notes_ping_minutes": {"label": "Пинг заметок (мин)", "parser": _make_int_range(5, 180), "hint": "5..180"},
    "long_text_side": {"label": "Сторона бокового окна", "parser": _parse_side, "hint": "left/right"},
    "show_browser": {"label": "Показывать браузер", "parser": _parse_bool, "hint": "вкл/выкл"},
    "custom_llm_native_tools": {"label": "Native Tool Calling (API/Local)", "parser": _parse_bool, "hint": "вкл/выкл"},
    "bubble_autohide_sec": {
        "label": "Автоскрытие баббла (сек)",
        "parser": _make_int_range(0, 300),
        "target_key": "bubble_autohide_ms",
        "transform": lambda sec: sec * 1000,
        "hint": "0..300",
    },
}

_KEY_ALIASES: dict[str, str] = {
    "имя": "assistant_name",
    "name": "assistant_name",
    "тег": "aura_tag",
    "подпись": "aura_tag",
    "обращение": "wedding_pet_name",
    "громкость_голоса": "voice_volume",
    "без_звука": "muted",
    "тон": "rvc_pitch",
    "громкость": "music_volume",
    "громкость_музыки": "music_volume",
    "плеер": "yt_player",
    "вид_ск": "sc_player",
    "режим_ск": "sc_player",
    "плеер_ск": "sc_player",
    "избранное_ск": "sc_likes_mode",
    "только_звук": "yt_audio_only",
    "наблюдение": "watch_mode",
    "задержка_скрина": "delayed_screen_sec",
    "память": "memory_enabled",
    "напоминание_каждые": "remind_every",
    "второй_мозг": "second_brain_every",
    "браузер": "show_browser",
    "сторона_окна": "long_text_side",
    "автоскрытие": "bubble_autohide_sec",
    "отклик_по_имени": "wake_word_enabled",
    "микрофон": "stt_mode",
    "native_tools": "custom_llm_native_tools",
    "tool_calling": "custom_llm_native_tools",
    "инструменты_api": "custom_llm_native_tools",
}


def apply_agent_setting(raw_key: str, raw_value: str) -> tuple[bool, str, str | None, Any]:
    """Безопасно применяет настройку по команде модели. Возвращает (ok, текст, ключ, значение)."""
    norm = raw_key.strip().lower().replace("-", "_").replace(" ", "_")
    norm = _KEY_ALIASES.get(norm, norm)

    if norm.startswith("module_"):
        mod_id = norm.removeprefix("module_")
        from core.module_manager import get_module_by_id, set_module_enabled

        spec = get_module_by_id(mod_id)
        if not spec or spec.category not in ("extra", "custom"):
            return False, f"Неизвестный или системный модуль: {mod_id}.", None, None
        try:
            enabled = _parse_bool(raw_value)
        except ValueError as e:
            return False, f"Неверное значение для {mod_id}: {e}.", None, None
        set_module_enabled(mod_id, enabled)
        state = "включён" if enabled else "выключен"
        return True, f"Модуль «{spec.title}» {state}.", norm, enabled

    spec = AGENT_SETTING_SPECS.get(norm)
    if not spec:
        return False, f"Неизвестная настройка: {raw_key}.", None, None

    try:
        parsed = spec["parser"](raw_value)
    except ValueError as e:
        return False, f"Ошибка значения для {norm}: {e}.", None, None

    target_key = spec.get("target_key", norm)
    final_val = spec["transform"](parsed) if "transform" in spec else parsed
    if target_key == "aura_tag":
        update_settings(aura_tag=final_val, tg_prefix_text=final_val)
    else:
        update_settings(**{target_key: final_val})

    shown = f"{parsed} сек" if norm == "bubble_autohide_sec" else (
        ("вкл" if parsed else "выкл") if isinstance(parsed, bool) else str(parsed)
    )
    print(f"[Settings] Агент изменил {target_key} -> {final_val!r}")
    return True, f"{spec['label']}: {shown}.", target_key, final_val


def format_agent_settings_spec() -> str:
    """Компактная шпаргалка доступных ключей и текущих значений для промпта."""
    data = load_settings()
    parts: list[str] = []
    for key, spec in AGENT_SETTING_SPECS.items():
        target = spec.get("target_key", key)
        if target in data:
            val = data[target]
            if key == "bubble_autohide_sec" and isinstance(val, int):
                val = val // 1000
            parts.append(f"{key}={val}({spec['hint']})")
        else:
            parts.append(f"{key}({spec['hint']})")
    return ", ".join(parts)
