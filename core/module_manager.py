"""Реестр модулей AURA (базовые, дополнительные, пользовательские, платные),
автоподключение в инструкции и автопроверка ПК."""

import ast
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import re
import shutil
import sys

from config import BASE_DIR, DEFAULT_ASSISTANT_NAME, USER_MODULES_DIR
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_RE_SAFE_ID = re.compile(r"[^a-z0-9_]+")


@dataclass(frozen=True)
class ModuleSpec:
    id: str
    title: str
    description: str
    category: str          # "base" | "extra" | "custom" | "paid"
    default_enabled: bool
    is_stub: bool = False
    guide_title: str = ""
    guide_body: str = ""
    prompt_hint: str = ""
    source_path: str = ""
    settings_schema: tuple[dict, ...] = ()


MODULES: tuple[ModuleSpec, ...] = (
    # --- Базовые (взаимоисключающие: активен ровно один) ---
    ModuleSpec(
        id="deepseek_web",
        title="DeepSeek Web (Chromium)",
        description="Бесплатный веб-клиент DeepSeek через профиль Chromium (по умолчанию).",
        category="base",
        default_enabled=True,
        guide_title="DeepSeek Web (ядро)",
        guide_body=(
            "При первом запуске откроется Chromium — войди в свой аккаунт DeepSeek один раз. "
            "Сессия сохраняется в browser_profile/, поэтому при следующих стартах вход не требуется. "
            "Новые сообщения, отправленные пока помощница думает, автоматически встают в очередь."
        ),
    ),
    ModuleSpec(
        id="local_llm",
        title="Локальная LLM (Ollama / LM Studio)",
        description="Полностью локальная модель на твоём ПК через OpenAI-совместимый сервер (Ollama / LM Studio).",
        category="base",
        default_enabled=False,
        is_stub=False,
        guide_title="Локальная LLM (Ollama / LM Studio)",
        guide_body=(
            "Установи Ollama или LM Studio, запусти локальный сервер (по умолчанию http://localhost:11434/v1) "
            "и укажи название модели в Настройки → Модули. Работает полностью офлайн."
        ),
    ),
    ModuleSpec(
        id="api_llm",
        title="LLM по API (OpenAI-совместимый)",
        description="Подключение любого OpenAI-совместимого API (OpenAI, OpenRouter, Groq, DeepSeek API и др.).",
        category="base",
        default_enabled=False,
        is_stub=False,
        guide_title="LLM по API",
        guide_body=(
            "Укажи URL сервера (например https://api.openai.com/v1), свой API-ключ и название модели в Настройки → Модули."
        ),
    ),
    # --- Дополнительные модули ---
    ModuleSpec(
        id="google_search",
        title="Поиск в Google (AI Mode)",
        description="По запросу «загугли ...» сразу открывает поиск Google AI Mode в браузере.",
        category="extra",
        default_enabled=True,
        guide_title="Поиск в Google (AI Mode)",
        guide_body=(
            "Скажи или напиши «загугли погоду в Минске» или «найди в гугле как работает PyQt6» — "
            "помощница мгновенно откроет вкладку Google AI Mode с готовым запросом. "
            "Также можно сохранять ссылки в память («запомни ссылку на мой TikTok ...») и потом просить открыть их."
        ),
    ),
    ModuleSpec(
        id="wedding",
        title="Свадьба ♡",
        description="Добавляет одноразовую кнопку «Сделать предложение» в ПКМ-меню. После неё включает нежный режим.",
        category="extra",
        default_enabled=False,
        guide_title="Модуль «Свадьба ♡»",
        guide_body=(
            "При включении модуля помощница сначала ведёт себя как обычно, но в ПКМ-меню рядом с "
            "«Показать сердечко» появляется одноразовая кнопка «Сделать предложение 💍». "
            "После предложения она радостно согласится и перейдёт в нежный режим («дорогой» или свой вариант в настройках)."
        ),
    ),
    ModuleSpec(
        id="telegram",
        title="Telegram Web",
        description="Чтение, отправка, режим общения через команды и случайные @gif/@pic/@vid/@sticker/@wiki.",
        category="extra",
        default_enabled=True,
        guide_title="Telegram Web и права доступа",
        guide_body=(
            "Попроси «прочитай чат с ...», «напиши ...» или «пообщайся в чате ... 10 минут». "
            "Если в настройках выбран режим «Только хозяин», помощница игнорирует системные команды "
            "(//выкл, //статистика, //стоп и просьбы выдать пароли) от других собеседников."
        ),
    ),
    ModuleSpec(
        id="tg_voice",
        title="Голосовые в Telegram (MP3)",
        description="Синтезирует речь текущим голосом (Silero / RVC) в MP3 и отправляет в чаты Telegram.",
        category="extra",
        default_enabled=True,
        guide_title="Голосовые в Telegram (MP3)",
        guide_body=(
            "Напиши «отправь голосовое в чат ...» — помощница озвучит текст твоим текущим голосом (Silero или RVC) "
            "и отправит готовый MP3 прямо в выбранный диалог."
        ),
    ),
    ModuleSpec(
        id="tg_files",
        title="Отправка файлов в Telegram",
        description="Ищет нужный файл на ПК по примерному описанию и отправляет его в указанный чат Telegram.",
        category="extra",
        default_enabled=True,
        guide_title="Отправка файлов в Telegram",
        guide_body=(
            "Попроси отправить файл в любой чат — можно примерно, без точного пути "
            "(например: «отправь Даше конспект по охране труда» или «скинь фото кота в чат ...»). "
            "Помощница сама поищет подходящие файлы на ПК, выберет нужный и отправит в Telegram."
        ),
    ),
    ModuleSpec(
        id="tg_full_history",
        title="Анализ всей переписки Telegram",
        description="Выгружает выбранное число сообщений (или всю переписку) из чата Telegram — только текст, без файлов — для анализа.",
        category="extra",
        default_enabled=True,
        guide_title="Анализ всей переписки Telegram",
        guide_body=(
            "Выгружает текстовую переписку из выбранного чата Telegram (без медиа и файлов) и отправляет на анализ: "
            "«просмотри весь чат с ... и расскажи об этом человеке» или через Настройки → Анализ переписки ТГ."
        ),
    ),
    ModuleSpec(
        id="stream_mode",
        title="Режим стрима (1 мин)",
        description="Скриншот экрана каждую минуту с живым комментарием происходящего.",
        category="extra",
        default_enabled=False,
        guide_title="Режим стрима (1 мин)",
        guide_body=(
            "Каждую минуту помощница делает скриншот экрана и живо комментирует игру, код или видео — "
            "как соведущая на стриме. Выключается одним тумблером в настройках."
        ),
    ),
    ModuleSpec(
        id="second_brain",
        title="Второй мозг",
        description="Раз в 50/75/100 ответов сжимает историю чата, открывает чистый диалог и переносит факты в память.",
        category="extra",
        default_enabled=True,
        guide_title="Второй мозг",
        guide_body=(
            "Чтобы длинный диалог не тормозил, «Второй мозг» периодически делает краткую выжимку во второй вкладке, "
            "переносит важные факты в memory.json и начинает свежую переписку без потери контекста."
        ),
    ),
    ModuleSpec(
        id="voice_input",
        title="Голосовой ввод (микрофон)",
        description="Кнопка микрофона рядом с полем ввода — надиктовка сообщений голосом без клавиатуры.",
        category="extra",
        default_enabled=False,
        guide_title="Голосовой ввод (микрофон)",
        guide_body=(
            "Нажми кнопку микрофона под строкой ввода — она загорится красным. Продиктуй фразу (до 45 секунд), "
            "и после короткой паузы текст автоматически отправится помощнице."
        ),
    ),
    ModuleSpec(
        id="wake_word",
        title="Отклик по имени",
        description="Фоновое прослушивание микрофона: помощница отзывается, когда ты зовёшь её по имени.",
        category="extra",
        default_enabled=False,
        guide_title="Отклик по имени",
        guide_body=(
            "В фоновом режиме микрофон ждёт текущее имя помощницы (например, «Аура»). "
            "Позови её вслух и сразу продиктуй запрос — не нужно нажимать кнопки."
        ),
    ),
    ModuleSpec(
        id="timers_notes",
        title="Таймеры, напоминалки и заметки",
        description="Автономные локальные таймеры, список дел на день и напоминания раз в час.",
        category="extra",
        default_enabled=True,
        guide_title="Таймеры и заметки",
        guide_body=(
            "Примеры: «поставь таймер на 5 минут пельмени», «запиши дело сдать лабу», «покажи мои дела». "
            "Таймеры тикают локально автономно, а о невыполненных делах она мягко напомнит раз в час."
        ),
    ),
    ModuleSpec(
        id="idle_chat",
        title="Реакция на бездействие",
        description="Через 10 минут тишины сама пишет случайную милую реплику.",
        category="extra",
        default_enabled=True,
        guide_title="Реакция на бездействие",
        guide_body=(
            "Если ты долго ничего не пишешь (по умолчанию 10 минут), помощница сама подаст голос короткой милой репликой, "
            "чтобы рабочий стол оставался живым."
        ),
    ),
    ModuleSpec(
        id="soundcloud",
        title="SoundCloud",
        description="Поиск и воспроизведение треков с SoundCloud.",
        category="extra",
        default_enabled=True,
        guide_title="Музыка: SoundCloud и YouTube",
        guide_body=(
            "Попроси «включи на саундклауд ...» или «включи на ютубе ...». "
            "Громкость регулируется на лету голосом или фразой «сделай звук 25»."
        ),
    ),
    ModuleSpec(
        id="screen_control",
        title="Управление мышью по экрану",
        description="Координатная сетка поверх экрана, клики мышкой, ввод текста и самопроверка результата.",
        category="extra",
        default_enabled=False,
        guide_title="Управление мышью по экрану",
        guide_body=(
            "Помощница может наложить координатную сетку A1..L8 на экран, кликнуть по нужной кнопке, "
            "ввести текст или нажать горячую клавишу. На Wayland используется ydotool, на X11 и Windows — pyautogui."
        ),
    ),
    ModuleSpec(
        id="resource_monitor",
        title="Мониторинг ресурсов ПК",
        description="Отображение потребления CPU, RAM и GPU процессом приложения в меню настроек.",
        category="extra",
        default_enabled=True,
        guide_title="Мониторинг ресурсов ПК",
        guide_body=(
            "В окне настроек на вкладке мониторинга в реальном времени показывается нагрузка AURA на CPU, RAM и GPU."
        ),
    ),
    ModuleSpec(
        id="global_hotkey",
        title="Глобальный хоткей скрытия",
        description="Быстро прячет и возвращает оверлей одной комбинацией клавиш (по умолчанию Alt+A).",
        category="extra",
        default_enabled=True,
        guide_title="Глобальный хоткей (Alt+A)",
        guide_body=(
            "Нажми выбранную комбинацию клавиш (по умолчанию Alt+A) из любого окна или игры — "
            "помощница мгновенно спрячется, а при повторном нажатии вернётся. Комбинацию можно сменить в Настройках."
        ),
    ),
    ModuleSpec(
        id="auto_updater",
        title="Автообновление (GitHub)",
        description="Проверяет свежие коммиты ORBITUMS/AURA и обновляет проект из ZIP-архива в один клик.",
        category="extra",
        default_enabled=True,
        guide_title="Автообновление (GitHub)",
        guide_body=(
            "В Настройки → Автообновление можно проверить обновления и скачать свежий ZIP ветки main "
            "из ORBITUMS/AURA, не затрагивая browser_profile/, голоса RVC, музыку и свои модули."
        ),
    ),
    ModuleSpec(
        id="eye_care",
        title="Забота о глазах (20-20-20)",
        description="Раз в 20 минут мягко напоминает оторваться от экрана на 20 секунд.",
        category="extra",
        default_enabled=False,
        guide_title="Таймер 20-20-20 и активное окно",
        guide_body=(
            "Раз в 20 минут помощница локально (со спрайтом sleepy.png или idea.png) напоминает посмотреть "
            "вдаль на 20 секунд, чтобы глаза отдохнули."
        ),
    ),
    ModuleSpec(
        id="scenarios",
        title="Сценарии (ответы без ИИ)",
        description="При совпадении фразы мгновенно отвечает заданной репликой без обращения к ИИ.",
        category="extra",
        default_enabled=True,
        guide_title="Сценарии (ответы без ИИ)",
        guide_body=(
            "В Настройки → Сценарии можно задать пары «фраза-триггер → ответ и эмоция». "
            "Срабатывает мгновенно (0.05 сек) без отправки запроса в ИИ."
        ),
    ),
    ModuleSpec(
        id="window_control",
        title="Закрытие окон и программ",
        description="Позволяет закрывать указанные окна или приложения фразами «закрой браузер», «выключи блокнот» и т.п.",
        category="extra",
        default_enabled=True,
        guide_title="Закрытие окон и программ",
        guide_body=(
            "Скажи или напиши «закрой VS Code» или «выключи телеграм» — помощница аккуратно закроет окно. "
            "Сама AURA и системные процессы защищены."
        ),
    ),
    ModuleSpec(
        id="tg_watcher",
        title="Наблюдатель входящих в Telegram",
        description="Следит за новыми входящими в Telegram без участия ИИ, уведомляет и предлагает посмотреть или ответить.",
        category="extra",
        default_enabled=False,
        guide_title="Наблюдатель входящих в Telegram",
        guide_body=(
            "Проверяет непрочитанные чаты без запросов к ИИ и спрашивает: «Тебе/вам написали в Telegram, посмотреть?» "
            "Ответь «да» или «нет» (текстом или голосом)."
        ),
    ),
    ModuleSpec(
        id="file_manager",
        title="Управление файлами и путями",
        description="Поиск файлов, замена текста, перенос, отдельный реестр путей (file_paths.json) и подтверждение «да/нет» без ИИ.",
        category="extra",
        default_enabled=True,
        guide_title="Управление файлами и путями",
        guide_body=(
            "Ищет файлы, заменяет текст, переносит файлы и запоминает пути в свой file_paths.json и в память. "
            "Перед изменением спрашивает «Это тот файл?» — можно ответить «да»/«нет» голосом или текстом без ИИ."
        ),
    ),
    ModuleSpec(
        id="obsidian_sync",
        title="Интеграция с Obsidian",
        description="Чтение, создание и дополнение заметок Obsidian (папка Vault, obsidian:// URI или Local REST API).",
        category="extra",
        default_enabled=False,
        guide_title="Интеграция с Obsidian",
        guide_body=(
            "Подключи свой Obsidian Vault в Настройки → Obsidian (3 режима на выбор: папка .md, URI или Local REST API)."
        ),
    ),
    ModuleSpec(
        id="letter_swap",
        title="Замена букв (я→ч, ю→б)",
        description="Забавный модуль: меняет в ответах букву «я» на «ч» и «ю» на «б».",
        category="extra",
        default_enabled=False,
        guide_title="Замена букв (я→ч, ю→б)",
        guide_body="Заменяет в выводимых ответах «я»→«ч» и «ю»→«б» с сохранением регистра.",
    ),
    ModuleSpec(
        id="memology",
        title="Мемология (20 мемов TikTok)",
        description="Иногда вставляет 20 трендовых мемов из TikTok (сикс севен, шкибиди и др.) или отвечает «не скажу».",
        category="extra",
        default_enabled=False,
        guide_title="Мемология (TikTok)",
        guide_body="Добавляет 20 популярных мемов TikTok и редкий шутливый ответ «не скажу».",
    ),
    ModuleSpec(
        id="window_watcher",
        title="Контекст активного окна (Тихий режим)",
        description="В IDE и играх автоматически включает тихий режим, а при смене окна даёт контекст Ауре.",
        category="extra",
        default_enabled=False,
        guide_title="Контекст активного окна (Window Watcher)",
        guide_body="Автоматически включает тихий режим в IDE (VS Code, PyCharm) и играх, а при смене окна лениво передаёт контекст.",
    ),
    # --- Расширенные / Платные модули ---
    ModuleSpec(
        id="game_pingpong",
        title="Пинг-Понг с Аурой (90-е)",
        description="Ретро Пинг-Понг прямо поверх рабочего стола против Ауры (разблокируется бесплатно!).",
        category="paid",
        default_enabled=False,
        is_stub=False,
        guide_title="Пинг-Понг с Аурой",
        guide_body="Играй в классический Пинг-Понг 90-х поверх всех окон (мышь или W/S).",
    ),
    ModuleSpec(
        id="game_blackjack",
        title="Двадцать одно (21) с Аурой",
        description="Карточная игра «21» против Ауры в стиле приветственного окна (разблокируется бесплатно!).",
        category="paid",
        default_enabled=False,
        is_stub=False,
        guide_title="Двадцать одно (21)",
        guide_body="Набирай карты ближе к 21, но без перебора! Запускается из ПКМ-меню или Настроек.",
    ),
    ModuleSpec(
        id="tiktok_pro",
        title="Вести TikTok (скоро)",
        description="Заглушка платного модуля автоматического ведения TikTok-аккаунта.",
        category="paid",
        default_enabled=False,
        is_stub=True,
    ),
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
TELEGRAM_MODULE_IDS: tuple[str, ...] = ("telegram", "tg_voice", "tg_files", "tg_full_history", "tg_watcher")

_CUSTOM_MODULES_CACHE: list[ModuleSpec] = []
_BROKEN_CUSTOM_MODULES: list[dict[str, str]] = []

PC_TOOL_LABELS: dict[str, str] = {
    "vscode": "Visual Studio Code (команда открытия редактора)",
    "ffmpeg": "FFmpeg / ffplay (локальная музыка и аудио-эффекты)",
    "mpv": "MPV (лёгкий видеоплеер для YouTube)",
    "yt_dlp": "yt-dlp (потоковое воспроизведение YouTube / SoundCloud)",
    "microphone": "Микрофон (библиотека SpeechRecognition для голоса)",
    "screen_click": "Управление мышью и клавиатурой (pyautogui)",
}


def _slugify_id(raw: str) -> str:
    translit = {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
        "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
        "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
        "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    }
    lowered = "".join(translit.get(ch, ch) for ch in raw.strip().lower())
    slug = _RE_SAFE_ID.sub("_", lowered).strip("_")
    return slug or "custom_module"




def _validate_custom_meta(raw_meta: object, filename: str) -> tuple[bool, str]:
    """Строгая валидация типов MODULE_META (без сторонних зависимостей)."""
    if not isinstance(raw_meta, dict):
        return False, f"MODULE_META в {filename} должен быть словарём (dict), а получено: {type(raw_meta).__name__}."
    for str_key in ("id", "title", "description", "guide_title", "guide_body", "prompt_hint"):
        if str_key in raw_meta and raw_meta[str_key] is not None and not isinstance(raw_meta[str_key], str):
            return False, f"Поле MODULE_META['{str_key}'] должно быть строкой (str), а получено {type(raw_meta[str_key]).__name__}."
    if "settings" in raw_meta and raw_meta["settings"] is not None:
        if not isinstance(raw_meta["settings"], (list, tuple)):
            return False, f"Поле MODULE_META['settings'] должно быть списком (list), а получено {type(raw_meta['settings']).__name__}."
        for idx, item in enumerate(raw_meta["settings"]):
            if not isinstance(item, dict) or not isinstance(item.get("key"), str) or not isinstance(item.get("label"), str):
                return False, f"Элемент settings[{idx}] должен быть dict со строковыми полями 'key' и 'label'."
    return True, ""


def get_broken_custom_modules() -> list[dict[str, str]]:
    """Возвращает список пользовательских модулей с ошибками валидации/синтаксиса для отображения в Настройках."""
    return list(_BROKEN_CUSTOM_MODULES)


def _parse_custom_module_file(py_file: Path) -> ModuleSpec | None:
    """Безопасно извлекает и валидирует MODULE_META из пользовательского .py файла через AST."""
    try:
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))
    except Exception as e:
        err = f"Синтаксическая ошибка: {e}"
        _BROKEN_CUSTOM_MODULES.append({"file": py_file.name, "path": str(py_file), "error": err})
        print(f"[Modules] Пропущен пользовательский модуль {py_file.name}: {err}")
        return None

    raw_meta: dict = {}
    found_meta = False
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "MODULE_META":
                    found_meta = True
                    try:
                        val = ast.literal_eval(node.value)
                    except Exception as e:
                        err = f"MODULE_META содержит недопустимое выражение: {e}"
                        _BROKEN_CUSTOM_MODULES.append({"file": py_file.name, "path": str(py_file), "error": err})
                        return None
                    ok_v, err_v = _validate_custom_meta(val, py_file.name)
                    if not ok_v:
                        _BROKEN_CUSTOM_MODULES.append({"file": py_file.name, "path": str(py_file), "error": err_v})
                        print(f"[Modules] Ошибка валидации {py_file.name}: {err_v}")
                        return None
                    raw_meta = val
    if not found_meta:
        raw_meta = {}

    def _mstr(key: str) -> str:
        v = raw_meta.get(key)
        return str(v).strip() if v is not None else ""

    raw_settings = raw_meta.get("settings")
    settings_schema: list[dict] = []
    if isinstance(raw_settings, (list, tuple)):
        for item in raw_settings:
            if isinstance(item, dict) and item.get("key") and item.get("label"):
                settings_schema.append(dict(item))

    stem = _slugify_id(_mstr("id") or py_file.stem)
    if stem in MODULES_BY_ID:
        stem = f"custom_{stem}"

    doc = (ast.get_docstring(tree) or "").strip()
    title = _mstr("title") or py_file.stem.replace("_", " ").title()
    description = _mstr("description") or doc or "Самостоятельный модуль."
    guide_title = _mstr("guide_title") or title
    guide_body = _mstr("guide_body") or description
    prompt_hint = _mstr("prompt_hint")

    return ModuleSpec(
        id=stem,
        title=title,
        description=description,
        category="custom",
        default_enabled=True,
        is_stub=False,
        guide_title=guide_title,
        guide_body=guide_body,
        prompt_hint=prompt_hint,
        source_path=str(py_file),
        settings_schema=tuple(settings_schema),
    )


def _parse_builtin_module_file(py_file: Path) -> ModuleSpec | None:
    """Читает MODULE_META из встроенного файла modules/*.py, делая модуль полностью самостоятельным."""
    try:
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))
    except Exception:
        return None

    raw_meta: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "MODULE_META":
                    try:
                        val = ast.literal_eval(node.value)
                        if isinstance(val, dict):
                            raw_meta = val
                    except Exception:
                        pass
    if not raw_meta:
        return None

    def _mstr(key: str) -> str:
        v = raw_meta.get(key)
        return str(v).strip() if v is not None else ""

    mod_id = _slugify_id(_mstr("id") or py_file.stem)
    category = _mstr("category") or "extra"
    if category not in ("base", "extra", "paid"):
        category = "extra"

    raw_settings = raw_meta.get("settings")
    settings_schema: list[dict] = []
    if isinstance(raw_settings, (list, tuple)):
        for item in raw_settings:
            if isinstance(item, dict) and item.get("key") and item.get("label"):
                settings_schema.append(dict(item))

    title = _mstr("title") or py_file.stem.replace("_", " ").title()
    description = _mstr("description") or (ast.get_docstring(tree) or "").strip()
    guide_title = _mstr("guide_title") or title
    guide_body = _mstr("guide_body") or description
    prompt_hint = _mstr("prompt_hint")

    return ModuleSpec(
        id=mod_id,
        title=title,
        description=description,
        category=category,
        default_enabled=bool(raw_meta.get("default_enabled", False)),
        is_stub=bool(raw_meta.get("is_stub", False)),
        guide_title=guide_title,
        guide_body=guide_body,
        prompt_hint=prompt_hint,
        source_path=str(py_file),
        settings_schema=tuple(settings_schema),
    )


def _merge_builtin_module_metas() -> None:
    """Обновляет встроенный реестр MODULES данными MODULE_META прямо из файлов modules/*.py."""
    global MODULES, MODULES_BY_ID, BASE_MODULE_IDS
    modules_dir = BASE_DIR / "modules"
    if not modules_dir.is_dir():
        return

    overrides: dict[str, ModuleSpec] = {}
    for py_file in sorted(modules_dir.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        spec = _parse_builtin_module_file(py_file)
        if spec:
            overrides[spec.id] = spec

    if not overrides:
        return

    merged: list[ModuleSpec] = []
    seen: set[str] = set()
    for base_spec in MODULES:
        if base_spec.id in overrides:
            merged.append(overrides[base_spec.id])
        else:
            merged.append(base_spec)
        seen.add(base_spec.id)

    for mod_id, spec in overrides.items():
        if mod_id not in seen:
            merged.append(spec)

    MODULES = tuple(merged)
    MODULES_BY_ID = {m.id: m for m in MODULES}
    BASE_MODULE_IDS = tuple(m.id for m in MODULES if m.category == "base")


def _find_folder_entry_py(folder: Path) -> Path | None:
    for cand in ("module.py", "__init__.py", f"{folder.name}.py"):
        p = folder / cand
        if p.is_file():
            return p
    for p in sorted(folder.glob("*.py")):
        if not p.name.startswith("_"):
            return p
    return None


def reload_custom_modules() -> list[ModuleSpec]:
    """Сканирует modules/custom/*.py и папки modules/custom/<mod_dir>/ (с собственным JSON рядом)."""
    global _CUSTOM_MODULES_CACHE, _BROKEN_CUSTOM_MODULES
    _BROKEN_CUSTOM_MODULES = []
    USER_MODULES_DIR.mkdir(parents=True, exist_ok=True)
    found: list[ModuleSpec] = []
    seen: set[str] = set()
    for py_file in sorted(USER_MODULES_DIR.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        spec = _parse_custom_module_file(py_file)
        if spec and spec.id not in seen:
            seen.add(spec.id)
            found.append(spec)
    for sub in sorted(USER_MODULES_DIR.iterdir()):
        if not sub.is_dir() or sub.name.startswith(("_", ".")):
            continue
        entry = _find_folder_entry_py(sub)
        if not entry:
            continue
        spec = _parse_custom_module_file(entry)
        if spec and spec.id not in seen:
            seen.add(spec.id)
            found.append(spec)
    _CUSTOM_MODULES_CACHE = found
    return list(found)


def install_custom_module_folder(src_dir: str | Path) -> tuple[bool, str, ModuleSpec | None]:
    """Подключает папку с модулем (вместе с соседними .json / ресурсами) в modules/custom/<папка>/."""
    src = Path(src_dir)
    if not src.is_dir():
        return False, "Выберите папку с модулем.", None
    entry = _find_folder_entry_py(src)
    if not entry:
        return False, f"В папке «{src.name}» не найден Python-файл (.py).", None
    try:
        compile(entry.read_text(encoding="utf-8"), str(entry), "exec")
    except Exception as e:
        return False, f"Ошибка синтаксиса в {entry.name}: {e}", None

    USER_MODULES_DIR.mkdir(parents=True, exist_ok=True)
    dst_dir = USER_MODULES_DIR / _slugify_id(src.name)
    try:
        if dst_dir.exists():
            shutil.rmtree(dst_dir)
        shutil.copytree(src, dst_dir)
    except Exception as e:
        return False, f"Не удалось скопировать папку модуля: {e}", None

    reload_custom_modules()
    dst_entry = _find_folder_entry_py(dst_dir)
    spec = _parse_custom_module_file(dst_entry) if dst_entry else None
    if not spec:
        return False, "Папка скопирована, но не удалось прочитать MODULE_META.", None
    set_module_enabled(spec.id, True)
    print(f"[Modules] Подключена папка модуля: {spec.title} ({dst_dir.name}/)")
    return True, f"Папка модуля «{spec.title}» подключена вместе со всеми JSON-файлами!", spec


def get_custom_modules() -> list[ModuleSpec]:
    if not _CUSTOM_MODULES_CACHE and USER_MODULES_DIR.exists():
        return reload_custom_modules()
    return list(_CUSTOM_MODULES_CACHE)


def get_all_modules() -> list[ModuleSpec]:
    return list(MODULES) + reload_custom_modules()


def get_module_by_id(module_id: str) -> ModuleSpec | None:
    if module_id in MODULES_BY_ID:
        return MODULES_BY_ID[module_id]
    for spec in get_custom_modules():
        if spec.id == module_id:
            return spec
    for spec in reload_custom_modules():
        if spec.id == module_id:
            return spec
    return None


def install_custom_module_file(src_path: str | Path) -> tuple[bool, str, ModuleSpec | None]:
    """Копирует пользовательский .py файл в modules/custom/, проверяет синтаксис и подключает его."""
    src = Path(src_path)
    if not src.is_file() or src.suffix.lower() != ".py":
        return False, "Выберите корректный Python-файл (.py).", None

    try:
        code = src.read_text(encoding="utf-8")
        compile(code, str(src), "exec")
    except Exception as e:
        return False, f"Ошибка синтаксиса в файле {src.name}: {e}", None

    USER_MODULES_DIR.mkdir(parents=True, exist_ok=True)
    dst_name = _slugify_id(src.stem) + ".py"
    dst = USER_MODULES_DIR / dst_name
    try:
        shutil.copy2(src, dst)
    except Exception as e:
        return False, f"Не удалось скопировать файл: {e}", None

    reload_custom_modules()
    spec = _parse_custom_module_file(dst)
    if not spec:
        return False, "Файл скопирован, но не удалось прочитать его метаданные.", None

    set_module_enabled(spec.id, True)
    print(f"[Modules] Подключён пользовательский модуль: {spec.title} ({dst.name})")
    return True, f"Модуль «{spec.title}» добавлен и включён!", spec


def create_custom_module_template(
    title: str,
    description: str,
    guide_body: str = "",
    prompt_hint: str = "",
) -> tuple[bool, str, ModuleSpec | None]:
    """Создаёт готовый .py шаблон пользовательского модуля в modules/custom/ и сразу включает его."""
    clean_title = title.strip()
    if not clean_title:
        return False, "Укажите название модуля.", None

    mod_id = _slugify_id(clean_title)
    if mod_id in MODULES_BY_ID:
        mod_id = f"custom_{mod_id}"

    USER_MODULES_DIR.mkdir(parents=True, exist_ok=True)
    dst = USER_MODULES_DIR / f"{mod_id}.py"
    suffix = 2
    while dst.exists():
        dst = USER_MODULES_DIR / f"{mod_id}_{suffix}.py"
        suffix += 1
    final_id = dst.stem

    clean_desc = description.strip() or f"Пользовательский модуль «{clean_title}»."
    clean_guide = guide_body.strip() or clean_desc
    clean_prompt = prompt_hint.strip()

    content = (
        f'"""Пользовательский модуль AURA: {clean_title}."""\n\n'
        "MODULE_META = {\n"
        f"    'id': {final_id!r},\n"
        f"    'title': {clean_title!r},\n"
        f"    'description': {clean_desc!r},\n"
        f"    'guide_title': {clean_title!r},\n"
        f"    'guide_body': {clean_guide!r},\n"
        f"    'prompt_hint': {clean_prompt!r},\n"
        "}\n"
    )
    try:
        dst.write_text(content, encoding="utf-8")
    except Exception as e:
        return False, f"Не удалось создать файл модуля: {e}", None

    reload_custom_modules()
    spec = _parse_custom_module_file(dst)
    if spec:
        set_module_enabled(spec.id, True)
    return True, f"Модуль «{clean_title}» создан ({dst.name}) и подключён в инструкции!", spec


def remove_custom_module(module_id: str) -> tuple[bool, str]:
    """Удаляет пользовательский модуль из modules/custom/."""
    spec = get_module_by_id(module_id)
    if not spec or spec.category != "custom" or not spec.source_path:
        return False, "Можно удалять только пользовательские модули."
    try:
        sp = Path(spec.source_path)
        if sp.parent != USER_MODULES_DIR and USER_MODULES_DIR.resolve() in sp.resolve().parents:
            shutil.rmtree(sp.parent, ignore_errors=True)
        else:
            sp.unlink(missing_ok=True)
    except Exception as e:
        return False, f"Не удалось удалить модуль: {e}"
    reload_custom_modules()
    return True, f"Модуль «{spec.title}» удалён."


def get_custom_module_prompts() -> list[str]:
    """Возвращает промпт-инструкции от всех включённых пользовательских модулей."""
    hints: list[str] = []
    for spec in reload_custom_modules():
        if is_module_enabled(spec.id) and spec.prompt_hint:
            hints.append(f"[{spec.title}] {spec.prompt_hint}")
    return hints


def get_enabled_module_guides() -> list[dict[str, str]]:
    """Автоматически собирает разделы инструкций для всех включённых модулей."""
    guides: list[dict[str, str]] = []
    for spec in get_all_modules():
        if not spec.guide_body:
            continue
        if not is_module_enabled(spec.id):
            continue
        guides.append({
            "id": spec.id,
            "title": spec.guide_title or spec.title,
            "body": spec.guide_body,
            "category": spec.category,
        })
    return guides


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
    if category == "custom":
        return reload_custom_modules()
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
    for spec in get_all_modules():
        if spec.category == "base":
            result[spec.id] = (spec.id == base)
        elif spec.category == "paid":
            result[spec.id] = False
        elif isinstance(saved_map, dict) and spec.id in saved_map:
            result[spec.id] = bool(saved_map[spec.id])
        else:
            result[spec.id] = spec.default_enabled
    return result


def is_paid_unlocked(module_id: str) -> bool:
    unlocked = load_settings().get("unlocked_paid_modules")
    return isinstance(unlocked, list) and module_id in unlocked


def unlock_paid_module(module_id: str) -> bool:
    spec = get_module_by_id(module_id)
    if not spec or spec.category != "paid" or spec.is_stub:
        return False
    settings = load_settings()
    unlocked = list(settings.get("unlocked_paid_modules") or [])
    if module_id not in unlocked:
        unlocked.append(module_id)
    mods = dict(settings.get("modules") or {})
    mods[module_id] = True
    update_settings(unlocked_paid_modules=unlocked, modules=mods)
    print(f"[Modules] Разблокирован расширенный модуль: {spec.title}")
    return True


def is_module_enabled(module_id: str) -> bool:
    spec = get_module_by_id(module_id)
    if not spec:
        return False
    if spec.category == "base":
        return get_base_module() == module_id
    if spec.category == "paid":
        if spec.is_stub or not is_paid_unlocked(module_id):
            return False
        saved_map = load_settings().get("modules")
        return bool(saved_map.get(module_id, True)) if isinstance(saved_map, dict) else True
    return get_enabled_modules_map().get(module_id, spec.default_enabled)


def set_module_enabled(module_id: str, enabled: bool) -> bool:
    spec = get_module_by_id(module_id)
    if not spec:
        return False
    if spec.category == "paid" and (spec.is_stub or not is_paid_unlocked(module_id)):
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


_merge_builtin_module_metas()
