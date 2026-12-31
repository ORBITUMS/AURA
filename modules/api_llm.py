"""[Модуль] Внешний LLM API / Локальная LLM (Ollama, LM Studio), отдельная Vision-модель для фото/скриншотов,
опциональный Native OpenAI Tool Calling (AURA 6.0) и конвейер озвучки по API (VOXRA / OpenAI TTS):
- Поддерживает разделение на дешёвую текстовую модель и отдельную Vision-модель для скриншотов/фото.
- В историю диалога (history) сохраняется только текстовый запрос и текстовый ответ (без base64-картинки).
- Опциональный режим Native Tool Calling (`custom_llm_native_tools`): передаёт JSON-схемы `tools`,
  валидирует аргументы вызовов, транслирует `tool_calls` в теги единого CommandExecutor и при HTTP 400/422
  о неподдержке `tools` автоматически откатывается на классический текстовый режим.
- CustomVoiceApiEngine: разбиение длинных ответов на предложения с фоновой предзагрузкой (prefetch),
  мгновенным встраиванием локальных звуков реакций (0 мс) и передачей поля "emotion" в JSON-запрос."""

import base64
from dataclasses import dataclass
import json
import mimetypes
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any, Callable
import urllib.error
import urllib.request

from config import (
    CUSTOM_LLM_API_KEY,
    CUSTOM_LLM_API_URL,
    CUSTOM_LLM_MODEL,
    CUSTOM_VOICE_API_KEY,
    CUSTOM_VOICE_API_URL,
    get_slot_file,
)
from core.logger import log_info, log_warn
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

_RE_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
_RE_ABBREV_END = re.compile(
    r"(?:^|[\s(])(?:т\.д|т\.п|т\.е|т\.к|и т\.д|и т\.п|г|ул|д|кв|стр|рис|см|др|пр|млн|тыс|руб|коп)\.$",
    re.IGNORECASE,
)
_RE_CLAUSE_SPLIT = re.compile(r"(?<=[,;:—–-])\s+")


# ==============================================================================
# JSON-схемы Native OpenAI Function Calling для инструментов AURA 6.0
# ==============================================================================

AURA_OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "sys_cmd",
            "description": (
                "Выполнить системную команду AURA: экран (look_screen, screen_grid, screen_zoom, click_text), "
                "мышь (mouse_click, type_text, key_press), браузер (browser_open, browser_search, browser_tab, browser_read), "
                "музыка/СК/YouTube (sc_play, sc_likes, sc_play_likes, yt_play, yt_stop, music_pause, music_next, music_stop), "
                "ПК/обои/Workspaces (pc_brightness, pc_audio_switch, pc_power, pc_wallpaper, workspace, sort_downloads, open_app, open_file, close_window), "
                "Dev Co-Pilot (dev_git_diff, dev_git_push, dev_code_search, dev_ports, dev_tunnel_start, shell_run), "
                "день и прочее (briefing, timeline_query, summarize_url, semantic_search, open_settings, start_game, app_exit)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Имя команды (например sc_play, browser_open, pc_wallpaper, look_screen)."},
                    "arg": {"type": "string", "description": "Аргумент команды (если нужен)."},
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_send",
            "description": "Отправить текстовое сообщение в указанный чат Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {"type": "string", "description": "Реальное название чата или имя контакта."},
                    "text": {"type": "string", "description": "Текст сообщения."},
                    "raw": {"type": "boolean", "description": "True — отправить без подписи/тега от имени пользователя."},
                },
                "required": ["chat_name", "text"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_say",
            "description": "Ответить в текущий открытый чат Telegram (используется в режиме общения Telegram Web).",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Текст ответа в текущий чат."},
                    "raw": {"type": "boolean", "description": "True — отправить без тега."},
                },
                "required": ["text"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_read",
            "description": "Прочитать последние сообщения из указанного чата Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {"type": "string", "description": "Название чата Telegram."},
                    "limit": {"type": "integer", "description": "Количество сообщений (1..500)."},
                },
                "required": ["chat_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_file",
            "description": "Отправить существующий файл с ПК в чат Telegram (не выдумывай путь, если не уверен — сначала вызови tg_file_find).",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {"type": "string", "description": "Название чата Telegram."},
                    "file_query": {"type": "string", "description": "Точный путь или имя файла."},
                },
                "required": ["chat_name", "file_query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_file_find",
            "description": "Найти подходящие файлы на ПК перед отправкой в Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос или часть имени файла."},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_screen",
            "description": "Сделать свежий скриншот экрана встроенным механизмом AURA и сразу отправить в Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {"type": "string", "description": "Имя чата (пусто = текущий открытый чат в режиме общения)."},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tg_chat_start",
            "description": "Запустить или продлить автономный режим общения в чате Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {"type": "string", "description": "Название чата Telegram."},
                    "minutes": {"type": "integer", "description": "Длительность в минутах (2..30)."},
                },
                "required": ["chat_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_write",
            "description": "Создать или записать текстовый файл на ПК.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Путь или имя файла."},
                    "content": {"type": "string", "description": "Содержимое файла."},
                },
                "required": ["path", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_read",
            "description": "Прочитать текстовый файл с ПК для анализа.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path_or_query": {"type": "string", "description": "Путь или имя файла."},
                },
                "required": ["path_or_query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dir_create",
            "description": "Создать папку на ПК.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Путь создаваемой папки."},
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_op",
            "description": "Работа с долгосрочной памятью (add, edit, delete, global_add).",
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": ["add", "edit", "delete", "global_add"]},
                    "text": {"type": "string", "description": "Текст факта (для add / edit / global_add)."},
                    "index": {"type": "integer", "description": "Номер записи (для edit / delete)."},
                },
                "required": ["op"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "timer_set",
            "description": "Поставить локальный таймер/напоминалку.",
            "parameters": {
                "type": "object",
                "properties": {
                    "duration": {"type": "string", "description": "Длительность (например 5m, 30s, 1h)."},
                    "label": {"type": "string", "description": "Название таймера."},
                },
                "required": ["duration"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "note_op",
            "description": "Управление заметками и списком дел (add, done, delete, list).",
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": ["add", "done", "delete", "list"]},
                    "text": {"type": "string", "description": "Текст дела (для add)."},
                    "index": {"type": "integer", "description": "Номер заметки (для done / delete)."},
                },
                "required": ["op"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_option",
            "description": "Изменить настройку AURA (assistant_name, music_volume, voice_volume, sc_player, watch_mode и др.).",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Ключ настройки."},
                    "value": {"type": "string", "description": "Новое значение."},
                },
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_op",
            "description": "Работа с заметками Obsidian (add, read, open).",
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": ["add", "read", "open"]},
                    "title": {"type": "string", "description": "Название заметки."},
                    "content": {"type": "string", "description": "Текст для добавления (для add)."},
                },
                "required": ["op", "title"],
                "additionalProperties": False,
            },
        },
    },
]

_TOOL_SCHEMAS_BY_NAME: dict[str, dict[str, Any]] = {
    t["function"]["name"]: t["function"]["parameters"]
    for t in AURA_OPENAI_TOOLS
}


def validate_tool_call(name: str, raw_args: Any) -> tuple[bool, dict[str, Any], str]:
    """Валидирует аргументы вызова инструмента по JSON-схеме AURA_OPENAI_TOOLS."""
    schema = _TOOL_SCHEMAS_BY_NAME.get(name)
    if not schema:
        return False, {}, f"Неизвестный инструмент: {name}"

    if isinstance(raw_args, str):
        try:
            args = json.loads(raw_args) if raw_args.strip() else {}
        except Exception as e:
            return False, {}, f"Некорректный JSON аргументов для {name}: {e}"
    elif isinstance(raw_args, dict):
        args = dict(raw_args)
    else:
        return False, {}, f"Ожидается JSON-объект аргументов для {name}."

    if not isinstance(args, dict):
        return False, {}, f"Аргументы {name} должны быть объектом (dict)."

    props: dict[str, dict[str, Any]] = schema.get("properties", {})
    required: list[str] = schema.get("required", [])
    for req_k in required:
        if req_k not in args or args[req_k] is None or (isinstance(args[req_k], str) and not args[req_k].strip()):
            return False, {}, f"Инструмент {name}: отсутствует обязательное поле «{req_k}»."

    clean: dict[str, Any] = {}
    for k, v in args.items():
        if k not in props:
            continue
        p_spec = props[k]
        p_type = p_spec.get("type")
        if v is None:
            continue
        if p_type == "string":
            val: Any = str(v)
        elif p_type == "integer":
            if isinstance(v, bool):
                return False, {}, f"Инструмент {name}: поле «{k}» должно быть целым числом."
            try:
                val = int(v)
            except Exception:
                return False, {}, f"Инструмент {name}: поле «{k}» должно быть целым числом."
        elif p_type == "boolean":
            if isinstance(v, bool):
                val = v
            elif isinstance(v, str):
                val = v.strip().lower() in ("true", "1", "yes", "да")
            else:
                val = bool(v)
        else:
            val = v

        allowed_enum = p_spec.get("enum")
        if allowed_enum and val not in allowed_enum:
            return False, {}, f"Инструмент {name}: недопустимое значение «{val}» для «{k}» (разрешено: {allowed_enum})."
        clean[k] = val

    return True, clean, ""


def _tool_to_aura_tag(name: str, args: dict[str, Any]) -> str:
    """Преобразует валидированный вызов OpenAI-инструмента в канонический тег AURA."""
    if name == "sys_cmd":
        act = str(args["action"]).strip()
        arg = str(args.get("arg") or "").strip()
        return f"[SYS_CMD: {act} | {arg}]" if arg else f"[SYS_CMD: {act}]"
    if name == "tg_send":
        tag = "TG_SEND_RAW" if args.get("raw") else "TG_SEND"
        return f"[{tag}: {args['chat_name'].strip()} | {args['text'].strip()}]"
    if name == "tg_say":
        tag = "TG_SAY_RAW" if args.get("raw") else "TG_SAY"
        return f"[{tag}: {args['text'].strip()}]"
    if name == "tg_read":
        lim = int(args.get("limit") or 10)
        return f"[TG_READ: {args['chat_name'].strip()} | {lim}]"
    if name == "tg_file":
        return f"[TG_FILE: {args['chat_name'].strip()} | {args['file_query'].strip()}]"
    if name == "tg_file_find":
        return f"[TG_FILE_FIND: {args['query'].strip()}]"
    if name == "tg_screen":
        ch = str(args.get("chat_name") or "").strip()
        return f"[TG_SCREEN: {ch}]" if ch else "[TG_SCREEN_SAY]"
    if name == "tg_chat_start":
        mins = args.get("minutes")
        ch = args["chat_name"].strip()
        return f"[TG_CHAT_START: {ch} | {int(mins)}]" if mins is not None else f"[TG_CHAT_START: {ch}]"
    if name == "file_write":
        return f"[FILE_WRITE: {args['path'].strip()} | {args['content']}]"
    if name == "file_read":
        return f"[FILE_READ: {args['path_or_query'].strip()}]"
    if name == "dir_create":
        return f"[DIR_CREATE: {args['path'].strip()}]"
    if name == "memory_op":
        op = args["op"]
        if op == "add" and args.get("text"):
            return f"[MEM_ADD: {args['text'].strip()}]"
        if op == "global_add" and args.get("text"):
            return f"[MEM_GLOBAL_ADD: {args['text'].strip()}]"
        if op == "edit" and args.get("index") is not None and args.get("text"):
            return f"[MEM_EDIT: {int(args['index'])} | {args['text'].strip()}]"
        if op == "delete" and args.get("index") is not None:
            return f"[MEM_DEL: {int(args['index'])}]"
        return ""
    if name == "timer_set":
        lbl = str(args.get("label") or "").strip()
        dur = args["duration"].strip()
        return f"[TIMER_SET: {dur} | {lbl}]" if lbl else f"[TIMER_SET: {dur}]"
    if name == "note_op":
        op = args["op"]
        if op == "add" and args.get("text"):
            return f"[NOTE_ADD: {args['text'].strip()}]"
        if op == "done" and args.get("index") is not None:
            return f"[NOTE_DONE: {int(args['index'])}]"
        if op == "delete" and args.get("index") is not None:
            return f"[NOTE_DEL: {int(args['index'])}]"
        if op == "list":
            return "[NOTE_LIST]"
        return ""
    if name == "set_option":
        return f"[SET_OPT: {args['key'].strip()} | {args['value'].strip()}]"
    if name == "obsidian_op":
        op = args["op"]
        title = args["title"].strip()
        if op == "add":
            return f"[OBS_ADD: {title} | {str(args.get('content') or '').strip()}]"
        if op == "read":
            return f"[OBS_READ: {title}]"
        if op == "open":
            return f"[OBS_OPEN: {title}]"
    return ""


def tool_calls_to_aura_tags(tool_calls: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Валидирует список OpenAI `tool_calls` и возвращает (tags, errors)."""
    tags: list[str] = []
    errors: list[str] = []
    for tc in tool_calls or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "").strip()
        raw_args = fn.get("arguments", "{}")
        ok, clean_args, err = validate_tool_call(name, raw_args)
        if not ok:
            errors.append(err)
            log_warn("ToolCall", err)
            continue
        tag = _tool_to_aura_tag(name, clean_args)
        if tag:
            tags.append(tag)
        else:
            errors.append(f"Инструмент {name}: недостаточно параметров для выполнения.")
    return tags, errors


# ==============================================================================
# Конфигурация API / Local LLM и голоса
# ==============================================================================

@dataclass
class CustomApiConfig:
    local_llm_url: str = "http://localhost:11434/v1"
    local_llm_model: str = "llama3.2"
    llm_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    # Опциональный Native OpenAI Function Calling (tools)
    llm_native_tools: bool = False
    # Быстрый выбор из 3 API-моделей по ПКМ
    llm_rmb_switcher: bool = False
    llm_model_slot_1: str = ""
    llm_model_slot_2: str = ""
    llm_model_slot_3: str = ""
    llm_active_slot: int = 1
    llm_always_start_slot_1: bool = True
    # Отдельная Vision-модель для скриншотов и прикреплённых изображений
    vision_enabled: bool = False
    vision_url: str = ""
    vision_model: str = ""
    vision_api_key: str = ""
    # Голос по API / VOXRA
    voice_mode: str = "local"  # "local" | "voxra" | "api"
    voice_url: str = "http://127.0.0.1:8080/v1/audio/speech"
    voice_api_key: str = ""
    voice_model: str = "aura-studio-v1"
    voice_name: str = "nova"


def load_custom_api_config() -> CustomApiConfig:
    s = load_settings()
    raw_vm = str(s.get("voice_engine_mode", "local") or "local").strip().lower()
    if raw_vm not in ("local", "voxra", "api"):
        raw_vm = "local"
    return CustomApiConfig(
        local_llm_url=str(s.get("local_llm_url", "http://localhost:11434/v1") or "http://localhost:11434/v1").strip(),
        local_llm_model=str(s.get("local_llm_model", "llama3.2") or "llama3.2").strip(),
        llm_url=str(s.get("custom_llm_url", CUSTOM_LLM_API_URL or "https://api.openai.com/v1") or "https://api.openai.com/v1").strip(),
        llm_model=str(s.get("custom_llm_model", CUSTOM_LLM_MODEL or "gpt-4o-mini") or "gpt-4o-mini").strip(),
        llm_api_key=str(s.get("custom_llm_api_key", CUSTOM_LLM_API_KEY) or "").strip(),
        llm_native_tools=bool(s.get("custom_llm_native_tools", False)),
        llm_rmb_switcher=bool(s.get("custom_llm_rmb_switcher", False)),
        llm_model_slot_1=str(s.get("custom_llm_slot_1", "") or "").strip(),
        llm_model_slot_2=str(s.get("custom_llm_slot_2", "") or "").strip(),
        llm_model_slot_3=str(s.get("custom_llm_slot_3", "") or "").strip(),
        llm_active_slot=max(1, min(3, int(s.get("custom_llm_active_slot", 1) or 1))),
        llm_always_start_slot_1=bool(s.get("custom_llm_always_start_slot_1", True)),
        vision_enabled=bool(s.get("vision_model_enabled", False)),
        vision_url=str(s.get("vision_llm_url", "") or "").strip(),
        vision_model=str(s.get("vision_llm_model", "") or "").strip(),
        vision_api_key=str(s.get("vision_llm_api_key", "") or "").strip(),
        voice_mode=raw_vm,
        voice_url=str(s.get("custom_voice_url", CUSTOM_VOICE_API_URL or "http://127.0.0.1:8080/v1/audio/speech") or "").strip(),
        voice_api_key=str(s.get("custom_voice_api_key", CUSTOM_VOICE_API_KEY) or "").strip(),
        voice_model=str(s.get("custom_voice_model", "aura-studio-v1") or "aura-studio-v1").strip(),
        voice_name=str(s.get("custom_voice_name", "nova") or "nova").strip(),
    )


def save_custom_api_config(cfg: CustomApiConfig) -> None:
    vm = cfg.voice_mode.strip().lower()
    if vm not in ("local", "voxra", "api"):
        vm = "local"
    update_settings(
        local_llm_url=cfg.local_llm_url.strip(),
        local_llm_model=cfg.local_llm_model.strip(),
        custom_llm_url=cfg.llm_url.strip(),
        custom_llm_model=cfg.llm_model.strip(),
        custom_llm_api_key=cfg.llm_api_key.strip(),
        custom_llm_native_tools=bool(cfg.llm_native_tools),
        custom_llm_rmb_switcher=bool(cfg.llm_rmb_switcher),
        custom_llm_slot_1=cfg.llm_model_slot_1.strip(),
        custom_llm_slot_2=cfg.llm_model_slot_2.strip(),
        custom_llm_slot_3=cfg.llm_model_slot_3.strip(),
        custom_llm_active_slot=max(1, min(3, int(cfg.llm_active_slot))),
        custom_llm_always_start_slot_1=bool(cfg.llm_always_start_slot_1),
        vision_model_enabled=bool(cfg.vision_enabled),
        vision_llm_url=cfg.vision_url.strip(),
        vision_llm_model=cfg.vision_model.strip(),
        vision_llm_api_key=cfg.vision_api_key.strip(),
        voice_engine_mode=vm,
        custom_voice_url=cfg.voice_url.strip(),
        custom_voice_api_key=cfg.voice_api_key.strip(),
        custom_voice_model=cfg.voice_model.strip() or "tts-1",
        custom_voice_name=cfg.voice_name.strip() or "nova",
    )


def get_api_model_slots() -> list[tuple[int, str]]:
    """Возвращает настроенные API-модели [(slot_num, model_name)] для меню ПКМ (1..3)."""
    cfg = load_custom_api_config()
    s1 = cfg.llm_model_slot_1 or cfg.llm_model
    raw = [(1, s1), (2, cfg.llm_model_slot_2), (3, cfg.llm_model_slot_3)]
    return [(num, name.strip()) for num, name in raw if name and name.strip()]


def set_active_api_model_slot(slot: int) -> str:
    """Переключает активную API-модель на выбранный слот (1..3) без перезапуска."""
    cfg = load_custom_api_config()
    target = max(1, min(3, int(slot)))
    slot_map = {
        1: cfg.llm_model_slot_1 or cfg.llm_model,
        2: cfg.llm_model_slot_2,
        3: cfg.llm_model_slot_3,
    }
    chosen = (slot_map.get(target) or "").strip()
    if not chosen:
        return ""
    update_settings(custom_llm_active_slot=target, custom_llm_model=chosen)
    log_info("API LLM", f"Активная модель переключена (слот #{target}): {chosen}")
    return chosen


def apply_startup_api_model_slot() -> str:
    """При запуске приложения: если включено «всегда слот 1», активирует модель из слота 1."""
    cfg = load_custom_api_config()
    if not cfg.llm_rmb_switcher:
        return cfg.llm_model
    if cfg.llm_always_start_slot_1:
        s1 = (cfg.llm_model_slot_1 or cfg.llm_model).strip()
        if s1:
            update_settings(custom_llm_active_slot=1, custom_llm_model=s1)
            return s1
    return cfg.llm_model


def split_into_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Разбивает текст на удобные для быстрой API-озвучки предложения."""
    clean = re.sub(r"[ \t]+", " ", (text or "").strip())
    if not clean:
        return []

    raw_parts = [p.strip() for p in _RE_SENTENCE_SPLIT.split(clean) if p.strip()]
    if not raw_parts:
        return [clean]

    merged: list[str] = []
    for part in raw_parts:
        if merged and _RE_ABBREV_END.search(merged[-1]):
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)

    bounded: list[str] = []
    for sent in merged:
        if len(sent) <= max_chars:
            bounded.append(sent)
            continue
        clauses = [c.strip() for c in _RE_CLAUSE_SPLIT.split(sent) if c.strip()]
        buf = ""
        for cl in clauses:
            if not buf:
                buf = cl
            elif len(buf) + 1 + len(cl) <= max_chars:
                buf = f"{buf} {cl}"
            else:
                bounded.append(buf)
                buf = cl
        if buf:
            bounded.append(buf)

    result: list[str] = []
    for item in bounded:
        if result and len(item) < 14 and len(result[-1]) + 1 + len(item) <= max_chars:
            result[-1] = f"{result[-1]} {item}"
        else:
            result.append(item)
    return result


class OpenAICompatibleLLMClient:
    """Клиент для локальной LLM (Ollama / LM Studio) и внешних OpenAI-совместимых API
    с поддержкой отдельной Vision-модели и опционального Native Tool Calling (`tools`)."""

    def __init__(self, mode: str = "api_llm"):
        self.mode = mode if mode in ("local_llm", "api_llm") else "api_llm"
        self._system_prompt = ""
        self._history: list[dict] = []

    @staticmethod
    def _history_file(slot: int | None = None) -> Path:
        return get_slot_file("api_history.json", slot=slot)

    def save_slot_history(self, slot: int | None = None) -> None:
        try:
            fp = self._history_file(slot)
            fp.parent.mkdir(parents=True, exist_ok=True)
            tmp = fp.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._history[-30:], ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(fp)
        except Exception as e:
            log_warn("API LLM", f"Не удалось сохранить api_history.json: {e}")

    def load_slot_history(self, system_prompt: str = "", slot: int | None = None) -> bool:
        """Загружает сохранённую историю текущей ячейки. Возвращает True, если в ячейке уже есть прошлые реплики."""
        if system_prompt:
            self._system_prompt = system_prompt
        self._history = []
        fp = self._history_file(slot)
        if fp.is_file():
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    self._history = [
                        {"role": str(m["role"]), "content": str(m["content"])}
                        for m in raw[-30:]
                        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content")
                    ]
            except Exception as e:
                log_warn("API LLM", f"Не удалось прочитать api_history.json: {e}")
        return len(self._history) > 0

    def get_last_user_message(self) -> str:
        for m in reversed(self._history):
            if m.get("role") == "user":
                txt = str(m.get("content") or "").strip()
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[")]
                return (lines[-1] if lines else txt)[:200]
        return ""

    def reset_history(self, system_prompt: str = "", clear_file: bool = False) -> None:
        self._system_prompt = system_prompt or ""
        self._history = []
        if clear_file:
            try:
                self._history_file().unlink(missing_ok=True)
            except Exception:
                pass

    def note_last_action(self, action_note: str) -> None:
        clean = (action_note or "").strip()
        if not clean or not self._history:
            return
        if self._history[-1].get("role") == "assistant":
            prev = str(self._history[-1].get("content") or "")
            if clean not in prev:
                self._history[-1]["content"] = f"{prev}\n[Выполнено: {clean[:350]}]"
                self.save_slot_history()

    def apply_second_brain_summary(self, summary: str) -> None:
        clean = (summary or "").strip()
        if not clean:
            self._history = self._history[-10:]
        else:
            self._history = [
                {
                    "role": "user",
                    "content": f"[СИСТЕМА — Выжимка прошлого диалога от Второго мозга]:\n{clean}",
                },
                {
                    "role": "assistant",
                    "content": "[HAPPY] Всё запомнила и держу в голове, продолжаем! ♡",
                },
            ]
        self.save_slot_history()

    def complete_stateless(self, prompt: str, timeout: float = 90.0) -> str:
        """Одиночный запрос к LLM без изменения self._history (для Второго мозга и фоновых анализов)."""
        url, model, headers, tag = self._endpoint_and_headers(for_vision=False)
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.35,
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            choices = data.get("choices") or []
            if choices:
                return str((choices[0].get("message") or {}).get("content") or "").strip()
        except Exception as e:
            log_warn(f"API LLM/{tag}", f"Ошибка stateless-запроса: {e}")
        return ""

    def _endpoint_and_headers(self, for_vision: bool = False) -> tuple[str, str, dict[str, str], str]:
        cfg = load_custom_api_config()
        if for_vision and cfg.vision_enabled and (cfg.vision_model or cfg.vision_url):
            base = (cfg.vision_url or cfg.llm_url or cfg.local_llm_url or "https://api.openai.com/v1").rstrip("/")
            model = cfg.vision_model or cfg.llm_model or "gpt-4o-mini"
            api_key = cfg.vision_api_key or cfg.llm_api_key
            tag = f"vision:{model}"
        elif self.mode == "local_llm":
            base = (cfg.local_llm_url or "http://localhost:11434/v1").rstrip("/")
            model = cfg.local_llm_model or "llama3.2"
            api_key = ""
            tag = f"local:{model}"
        else:
            base = (cfg.llm_url or "https://api.openai.com/v1").rstrip("/")
            model = cfg.llm_model or "gpt-4o-mini"
            api_key = cfg.llm_api_key
            tag = f"api:{model}"

        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return url, model, headers, tag

    def _post_chat_completions(
        self,
        url: str,
        headers: dict[str, str],
        payload_dict: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any]:
        body = json.dumps(payload_dict, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        image_path: str | None = None,
        timeout: float = 90.0,
        use_tools: bool | None = None,
    ) -> str:
        if system_prompt:
            self._system_prompt = system_prompt

        cfg = load_custom_api_config()
        has_image = bool(image_path and Path(image_path).is_file())
        url, model, headers, tag = self._endpoint_and_headers(for_vision=has_image)

        if has_image and image_path:
            mime, _ = mimetypes.guess_type(image_path)
            mime = mime or "image/jpeg"
            b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
            user_content: object = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ]
            log_info("API LLM", f"Маршрут изображения -> {tag} ({url})")
        else:
            user_content = prompt

        messages: list[dict[str, Any]] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        messages.extend(self._history[-24:])
        messages.append({"role": "user", "content": user_content})

        native_tools_on = bool(cfg.llm_native_tools) if use_tools is None else bool(use_tools)
        payload_dict: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.75,
        }
        if native_tools_on and not has_image:
            payload_dict["tools"] = AURA_OPENAI_TOOLS
            payload_dict["tool_choice"] = "auto"

        try:
            data = self._post_chat_completions(url, headers, payload_dict, timeout=timeout)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            low_err = err_body.lower()

            # Мягкий фоллбэк: если модель/эндпоинт не поддерживает OpenAI tools -> повторяем без tools
            is_tools_err = native_tools_on and e.code in (400, 404, 422) and any(
                k in low_err for k in ("tool", "function", "unsupported", "not support", "invalid_request")
            )
            if is_tools_err:
                log_warn(f"API LLM/{tag}", "Модель не поддерживает Native Tool Calling — откат на текстовый режим.")
                payload_dict.pop("tools", None)
                payload_dict.pop("tool_choice", None)
                try:
                    data = self._post_chat_completions(url, headers, payload_dict, timeout=timeout)
                except Exception as e2:
                    log_warn(f"API LLM/{tag}", f"Ошибка фоллбэк-запроса: {e2}")
                    return f"[SAD] Ошибка LLM API ({tag}): {e2}"
            else:
                log_warn(f"API LLM/{tag}", f"HTTP {e.code}: {err_body}")
                is_vision_err = has_image and (
                    e.code in (400, 404, 422)
                    or any(k in low_err for k in ("vision", "image", "multimodal", "content must be a string", "unsupported", "invalid_request"))
                )
                if is_vision_err:
                    return (
                        f"[SAD] Ошибка модели: текущая модель ({model}) не умеет смотреть скриншоты и фото. "
                        "Включи «Отдельную Vision-модель» в Настройки → Модули (например gemini-2.5-flash или gpt-4o-mini) "
                        "или отключи кнопки скриншота («глазик») в Настройки → Экран и Интерфейс."
                    )
                return f"[SAD] Ошибка LLM API ({tag}, HTTP {e.code}). Проверь ключ, URL и модель в Настройках."
        except Exception as e:
            log_warn(f"API LLM/{tag}", f"Ошибка запроса к {url}: {e}")
            return f"[SAD] Не удалось подключиться к LLM API ({tag}): {e}"

        choices = data.get("choices") or []
        usage = data.get("usage") or {}
        if usage:
            log_info(
                f"API LLM/{tag}",
                f"usage: prompt={usage.get('prompt_tokens')}, completion={usage.get('completion_tokens')}, total={usage.get('total_tokens')}",
            )

        reply = ""
        if choices:
            msg = choices[0].get("message") or {}
            content_text = str(msg.get("content") or "").strip()
            tool_calls = msg.get("tool_calls") or []
            if tool_calls:
                tags, val_errors = tool_calls_to_aura_tags(tool_calls)
                log_info(f"API LLM/{tag}", f"Native tool_calls -> {tags} (ошибок валидации: {len(val_errors)})")
                if tags:
                    tags_joined = " ".join(tags)
                    if content_text:
                        reply = f"{content_text} {tags_joined}"
                    else:
                        reply = f"[WINK] {tags_joined}"
                elif content_text:
                    reply = content_text
                elif val_errors:
                    reply = f"[SAD] Некорректный вызов инструмента: {val_errors[0]}"
            else:
                reply = content_text

        if reply:
            hist_user = f"[Изображение/скриншот] {prompt}" if has_image else prompt
            self._history.append({"role": "user", "content": hist_user})
            self._history.append({"role": "assistant", "content": reply})
            if len(self._history) > 30:
                self._history = self._history[-30:]
            self.save_slot_history()
            return reply
        return "[SAD] API вернул пустой ответ."


class CustomVoiceApiEngine:
    """Конвейер озвучки через OpenAI-совместимый TTS API (VOXRA / OpenAI / локальный сервер)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._gen_id = 0
        self._stop_event = threading.Event()
        self._active_proc: subprocess.Popen | None = None

    def is_configured(self) -> bool:
        cfg = load_custom_api_config()
        return bool(cfg.voice_url.strip())

    def stop(self) -> None:
        with self._lock:
            self._gen_id += 1
            self._stop_event.set()
            proc = self._active_proc
            self._active_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.35)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _begin_session(self) -> tuple[int, threading.Event]:
        self.stop()
        with self._lock:
            self._gen_id += 1
            self._stop_event = threading.Event()
            return self._gen_id, self._stop_event

    def _is_cancelled(self, gen_id: int, stop_ev: threading.Event) -> bool:
        return stop_ev.is_set() or (gen_id != self._gen_id)

    def synthesize_to_file(
        self,
        text: str,
        emotion: str = "neutral",
        timeout: float = 45.0,
    ) -> Path | None:
        clean = (text or "").strip()
        if not clean:
            return None
        cfg = load_custom_api_config()
        url = cfg.voice_url.strip()
        if not url:
            return None

        headers = {"Content-Type": "application/json"}
        if cfg.voice_api_key:
            headers["Authorization"] = f"Bearer {cfg.voice_api_key}"

        payload = {
            "model": cfg.voice_model or "aura-studio-v1",
            "voice": cfg.voice_name or "nova",
            "input": clean,
            "emotion": (emotion or "neutral").strip().lower(),
            "response_format": "mp3",
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                audio_bytes = resp.read()
                ctype = str(resp.headers.get("Content-Type", "")).lower()
            if not audio_bytes:
                return None

            if audio_bytes[:4] == b"RIFF" or "wav" in ctype:
                suffix = ".wav"
            elif audio_bytes[:4] == b"OggS" or "ogg" in ctype:
                suffix = ".ogg"
            else:
                suffix = ".mp3"

            fd, tmp_name = tempfile.mkstemp(prefix="aura_api_tts_", suffix=suffix)
            tmp_path = Path(tmp_name)
            with open(fd, "wb") as f:
                f.write(audio_bytes)
            return tmp_path
        except Exception as e:
            log_warn("VoiceAPI", f"Ошибка синтеза ({url}): {e}")
            return None

    def _play_temp_file(self, path: Path, volume: int, gen_id: int, stop_ev: threading.Event) -> None:
        vol = max(0, min(100, int(volume)))
        ffplay = shutil.which("ffplay")
        mpv = shutil.which("mpv")
        cmd: list[str] | None = None
        if ffplay:
            cmd = [
                ffplay,
                "-nodisp",
                "-autoexit",
                "-loglevel",
                "quiet",
                "-volume",
                str(vol),
                str(path),
            ]
        elif mpv:
            cmd = [
                mpv,
                "--no-video",
                "--really-quiet",
                f"--volume={vol}",
                str(path),
            ]

        try:
            if not cmd or self._is_cancelled(gen_id, stop_ev):
                return
            kwargs: dict[str, Any] = {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True
            proc = subprocess.Popen(cmd, **kwargs)
            with self._lock:
                if self._is_cancelled(gen_id, stop_ev):
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    return
                self._active_proc = proc

            while proc.poll() is None:
                if self._is_cancelled(gen_id, stop_ev):
                    try:
                        proc.terminate()
                        proc.wait(timeout=0.35)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    break
                stop_ev.wait(0.04)
        except Exception as e:
            log_warn("VoiceAPI", f"Ошибка воспроизведения: {e}")
        finally:
            with self._lock:
                if self._active_proc is not None and self._active_proc.poll() is not None:
                    self._active_proc = None
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass

    def speak_pipeline(
        self,
        segments: list[tuple[str, str]],
        volume: int = 100,
        on_speaking: Callable[[bool], None] | None = None,
        emotion: str = "neutral",
        play_reaction_fn: Callable[..., bool] | None = None,
    ) -> None:
        plan: list[tuple[str, str]] = []
        for seg_type, payload in segments:
            if seg_type == "sound":
                plan.append(("sound", payload))
            else:
                for sent in split_into_sentences(payload):
                    plan.append(("text", sent))

        if not plan:
            return

        gen_id, stop_ev = self._begin_session()
        ready_q: queue.Queue[tuple[str, object] | None] = queue.Queue(maxsize=2)

        def _producer() -> None:
            try:
                for kind, payload in plan:
                    if self._is_cancelled(gen_id, stop_ev):
                        break
                    if kind == "sound":
                        ready_q.put(("sound", payload))
                    else:
                        audio_path = self.synthesize_to_file(payload, emotion=emotion)
                        if self._is_cancelled(gen_id, stop_ev):
                            if audio_path:
                                audio_path.unlink(missing_ok=True)
                            break
                        if audio_path:
                            ready_q.put(("audio", audio_path))
            finally:
                ready_q.put(None)

        prod_thread = threading.Thread(target=_producer, daemon=True)
        prod_thread.start()

        speaking_started = False
        try:
            while True:
                item = ready_q.get()
                if item is None:
                    break
                kind, obj = item
                if self._is_cancelled(gen_id, stop_ev):
                    if kind == "audio" and isinstance(obj, Path):
                        obj.unlink(missing_ok=True)
                    continue

                if not speaking_started and on_speaking is not None:
                    speaking_started = True
                    try:
                        on_speaking(True)
                    except Exception:
                        pass

                if kind == "sound" and play_reaction_fn is not None:
                    try:
                        play_reaction_fn(str(obj), volume=volume, stop_event=stop_ev)
                    except TypeError:
                        play_reaction_fn(str(obj), volume=volume)
                elif kind == "audio" and isinstance(obj, Path):
                    self._play_temp_file(obj, volume=volume, gen_id=gen_id, stop_ev=stop_ev)
        finally:
            while not ready_q.empty():
                try:
                    rem = ready_q.get_nowait()
                    if rem and rem[0] == "audio" and isinstance(rem[1], Path):
                        rem[1].unlink(missing_ok=True)
                except Exception:
                    break
            if speaking_started and on_speaking is not None:
                try:
                    on_speaking(False)
                except Exception:
                    pass

    def speak(
        self,
        text: str,
        volume: int = 100,
        on_speaking: Callable[[bool], None] | None = None,
        emotion: str = "neutral",
    ) -> None:
        self.speak_pipeline(
            [("text", text)],
            volume=volume,
            on_speaking=on_speaking,
            emotion=emotion,
        )
