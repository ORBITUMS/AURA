"""Реестр модулей AURA (базовые взаимоисключающие, дополнительные, платные) и автопроверка ПК."""

from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import shutil
import sys

from config import DEFAULT_ASSISTANT_NAME
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class ModuleSpec:
    id: str
    title: str
    description: str
    category: str          # "base" | "extra" | "paid"
    default_enabled: bool
    is_stub: bool = False


MODULES: tuple[ModuleSpec, ...] = (
    # --- Базовые (взаимоисключающие: активен ровно один) ---
    ModuleSpec(
        id="deepseek_web",
        title="DeepSeek Web (Chromium)",
        description="Бесплатный веб-клиент DeepSeek через профиль Chromium (по умолчанию).",
        category="base",
        default_enabled=True,
    ),
    ModuleSpec(
        id="api_llm",
        title="Своя LLM + свой API голоса (заглушка)",
        description="Подключение собственного LLM API и кастомного голосового API (скоро).",
        category="base",
        default_enabled=False,
        is_stub=True,
    ),
    # --- Дополнительные модули ---
    ModuleSpec(
        id="telegram",
        title="Telegram Web",
        description="Чтение, отправка, режим общения через команды и случайные @gif/@pic/@vid/@sticker/@wiki.",
        category="extra",
        default_enabled=True,
    ),
    ModuleSpec(
        id="tg_voice",
        title="Голосовые в Telegram (MP3)",
        description="Синтезирует речь текущим голосом (Silero / RVC) в MP3 и отправляет в чаты Telegram.",
        category="extra",
        default_enabled=True,
    ),
    ModuleSpec(
        id="stream_mode",
        title="Режим стрима (1 мин)",
        description="Скриншот экрана каждую минуту с живым комментарием происходящего.",
        category="extra",
        default_enabled=False,
    ),
    ModuleSpec(
        id="second_brain",
        title="Второй мозг",
        description="Раз в 50/75/100 ответов сжимает историю чата, открывает чистый диалог и переносит факты в память.",
        category="extra",
        default_enabled=False,
    ),
    ModuleSpec(
        id="voice_input",
        title="Голосовой ввод (микрофон)",
        description="Кнопка микрофона рядом с полем ввода — надиктовка сообщений голосом без клавиатуры.",
        category="extra",
        default_enabled=False,
    ),
    ModuleSpec(
        id="wake_word",
        title="Отклик по имени",
        description="Фоновое прослушивание микрофона: помощница отзывается, когда ты зовёшь её по имени.",
        category="extra",
        default_enabled=False,
    ),
    ModuleSpec(
        id="timers_notes",
        title="Таймеры, напоминалки и заметки",
        description="Локальные таймеры без DeepSeek, список дел на день и напоминания раз в час.",
        category="extra",
        default_enabled=True,
    ),
    ModuleSpec(
        id="idle_chat",
        title="Реакция на бездействие",
        description="Через 10 минут тишины сама пишет случайную милую реплику.",
        category="extra",
        default_enabled=True,
    ),
    ModuleSpec(
        id="soundcloud",
        title="SoundCloud",
        description="Поиск и воспроизведение треков с SoundCloud.",
        category="extra",
        default_enabled=True,
    ),
    ModuleSpec(
        id="screen_control",
        title="Управление мышью по экрану",
        description="Координатная сетка поверх экрана, клики мышкой, ввод текста и самопроверка результата.",
        category="extra",
        default_enabled=False,
    ),
    ModuleSpec(
        id="resource_monitor",
        title="Мониторинг ресурсов ПК",
        description="Отображение потребления CPU, RAM и GPU процессом приложения в меню настроек.",
        category="extra",
        default_enabled=True,
    ),
    # --- Платные модули (заглушка) ---
    ModuleSpec(
        id="uno_pro",
        title="UNO (скоро)",
        description="Заглушка платного модуля.",
        category="paid",
        default_enabled=False,
        is_stub=True,
    ),
)

MODULES_BY_ID: dict[str, ModuleSpec] = {m.id: m for m in MODULES}
BASE_MODULE_IDS: tuple[str, ...] = tuple(m.id for m in MODULES if m.category == "base")

PC_TOOL_LABELS: dict[str, str] = {
    "vscode": "Visual Studio Code (команда открытия редактора)",
    "ffmpeg": "FFmpeg / ffplay (локальная музыка и аудио-эффекты)",
    "mpv": "MPV (лёгкий видеоплеер для YouTube)",
    "yt_dlp": "yt-dlp (потоковое воспроизведение YouTube / SoundCloud)",
    "microphone": "Микрофон (библиотека SpeechRecognition для голоса)",
    "screen_click": "Управление мышью и клавиатурой (pyautogui)",
}


def _has_module(py_mod: str) -> bool:
    try:
        return importlib.util.find_spec(py_mod) is not None
    except Exception:
        return False


def _has_vscode() -> bool:
    if IS_WINDOWS:
        if shutil.which("code.cmd") or shutil.which("code"):
            return True
        local_app = os.environ.get("LOCALAPPDATA", "")
        return (Path(local_app) / "Programs" / "Microsoft VS Code" / "Code.exe").is_file()
    return shutil.which("code") is not None


def detect_pc_capabilities() -> dict[str, bool]:
    """Автоматически проверяет, какие инструменты и библиотеки установлены на текущем ПК."""
    return {
        "vscode": _has_vscode(),
        "ffmpeg": shutil.which("ffmpeg") is not None or shutil.which("ffplay") is not None,
        "mpv": shutil.which("mpv") is not None,
        "yt_dlp": _has_module("yt_dlp"),
        "microphone": _has_module("speech_recognition") or _has_module("sounddevice"),
        "screen_click": _has_module("pyautogui"),
    }


def get_pc_tools() -> dict[str, bool]:
    saved = load_settings().get("pc_tools")
    detected = detect_pc_capabilities()
    if isinstance(saved, dict):
        merged = dict(detected)
        for k in detected:
            if k in saved:
                merged[k] = bool(saved[k])
        return merged
    return detected


def set_pc_tools(tools: dict[str, bool]) -> None:
    clean = {k: bool(v) for k, v in tools.items() if k in PC_TOOL_LABELS}
    update_settings(pc_tools=clean)


def is_tool_available(tool_id: str) -> bool:
    return bool(get_pc_tools().get(tool_id, False))


# --- Управление модулями ---

def get_modules_by_category(category: str) -> list[ModuleSpec]:
    return [m for m in MODULES if m.category == category]


def get_base_module() -> str:
    saved = str(load_settings().get("base_module", "deepseek_web")).strip()
    return saved if saved in BASE_MODULE_IDS else "deepseek_web"


def set_base_module(module_id: str) -> bool:
    if module_id not in BASE_MODULE_IDS:
        return False
    update_settings(base_module=module_id)
    print(f"[Modules] Базовый модуль: {module_id}")
    return True


def get_enabled_modules_map() -> dict[str, bool]:
    settings = load_settings()
    saved_map = settings.get("modules")
    base = get_base_module()

    result: dict[str, bool] = {}
    for spec in MODULES:
        if spec.category == "base":
            result[spec.id] = (spec.id == base)
        elif spec.category == "paid":
            result[spec.id] = False
        elif isinstance(saved_map, dict) and spec.id in saved_map:
            result[spec.id] = bool(saved_map[spec.id])
        else:
            result[spec.id] = spec.default_enabled
    return result


def is_module_enabled(module_id: str) -> bool:
    spec = MODULES_BY_ID.get(module_id)
    if not spec:
        return False
    if spec.category == "base":
        return get_base_module() == module_id
    if spec.category == "paid":
        return False
    return get_enabled_modules_map().get(module_id, spec.default_enabled)


def set_module_enabled(module_id: str, enabled: bool) -> bool:
    spec = MODULES_BY_ID.get(module_id)
    if not spec or spec.category == "paid":
        return False
    if spec.category == "base":
        if enabled:
            return set_base_module(module_id)
        return False

    settings = load_settings()
    current = dict(settings.get("modules") or {})
    current[module_id] = bool(enabled)
    update_settings(modules=current)
    print(f"[Modules] {module_id} -> {'вкл' if enabled else 'выкл'}")
    return True


# --- Имя помощницы и статус первого запуска ---

def get_assistant_name() -> str:
    name = str(load_settings().get("assistant_name", DEFAULT_ASSISTANT_NAME)).strip()
    return name or DEFAULT_ASSISTANT_NAME


def set_assistant_name(name: str) -> str:
    clean = name.strip() or DEFAULT_ASSISTANT_NAME
    update_settings(assistant_name=clean)
    print(f"[Settings] Имя помощницы: {clean}")
    return clean


def is_setup_completed() -> bool:
    return bool(load_settings().get("setup_completed", False))


def mark_setup_completed() -> None:
    update_settings(setup_completed=True)
