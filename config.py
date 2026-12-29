from pathlib import Path
import sys

# --- Версия ---
APP_VERSION = "5.8"

# --- Пути ---
BASE_DIR = Path(__file__).resolve().parent
SPRITES_DIR = BASE_DIR / "assets" / "sprites"
MODELS_DIR = BASE_DIR / "assets" / "models"
MUSIC_DIR = BASE_DIR / "assets" / "music"
RVC_DIR = BASE_DIR / "assets" / "rvc"
REACTIONS_DIR = BASE_DIR / "assets" / "reactions"
USER_MODULES_DIR = BASE_DIR / "modules" / "custom"

TTS_CACHE_DIR = MODELS_DIR / "tts_cache"

BROWSER_PROFILE_DIR = BASE_DIR / "browser_profile"
SLOTS_DIR = BROWSER_PROFILE_DIR / "slots"
MEMORY_SLOTS_COUNT = 3
LOG_FILE = BROWSER_PROFILE_DIR / "aura.log"
SETTINGS_FILE = BROWSER_PROFILE_DIR / "settings.json"
RESTART_RESUME_FILE = BROWSER_PROFILE_DIR / "restart_resume.json"

# Базовые пути (совместимость); актуальные файлы слотов читаются через get_slot_file()
CHAT_URL_FILE = SLOTS_DIR / "slot_1" / "last_chat_url.txt"
MEMORY_FILE = SLOTS_DIR / "slot_1" / "memory.json"
MEMORY_OLD_FILE = BROWSER_PROFILE_DIR / "memory_old.json"
GLOBAL_MEMORY_FILE = BROWSER_PROFILE_DIR / "global_memory.json"
NOTES_FILE = SLOTS_DIR / "slot_1" / "notes.json"
TIMERS_FILE = SLOTS_DIR / "slot_1" / "timers.json"


def _migrate_legacy_to_slot1() -> None:
    """Один раз переносит старые memory.json / notes.json / timers.json / last_chat_url.txt в Ячейку 1."""
    slot1 = SLOTS_DIR / "slot_1"
    slot1.mkdir(parents=True, exist_ok=True)
    for name in ("memory.json", "notes.json", "timers.json", "last_chat_url.txt"):
        legacy = BROWSER_PROFILE_DIR / name
        target = slot1 / name
        if legacy.is_file() and not target.exists():
            try:
                legacy.replace(target)
            except Exception:
                pass


def get_active_memory_slot() -> int:
    import json

    if SETTINGS_FILE.exists():
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                val = int(raw.get("memory_slot", 1))
                return max(1, min(MEMORY_SLOTS_COUNT, val))
        except Exception:
            pass
    return 1


def get_slot_dir(slot: int | None = None) -> Path:
    s = get_active_memory_slot() if slot is None else max(1, min(MEMORY_SLOTS_COUNT, int(slot)))
    if s == 1:
        _migrate_legacy_to_slot1()
    d = SLOTS_DIR / f"slot_{s}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_slot_file(filename: str, slot: int | None = None) -> Path:
    return get_slot_dir(slot) / filename

# --- Идентичность, титры и доступ ---
DEFAULT_ASSISTANT_NAME = "Аура"
CREDITS_COMPANIES = ("Apex", "Nightshot")
ACCESS_MODE_DEFAULT = "owner_only"      # "owner_only" | "everyone"
WEDDING_DEFAULT_PET_NAME = "дорогой"

# --- Браузер, DeepSeek, Google AI Mode и напоминания ---
DEEPSEEK_URL = "https://chat.deepseek.com/"
TELEGRAM_WEB_URL = "https://web.telegram.org/k/"
GOOGLE_AI_SEARCH_URL = "https://www.google.com/search?udm=50&q={query}"
HEADLESS = False              # Переключается из меню настроек
MEMORY_REMIND_EVERY = 5       # Раз в сколько сообщений повторять память и инструкции (2..10)
SECOND_BRAIN_EVERY = 75       # Раз в сколько ответов запускать «Второй мозг» (50 / 75 / 100)

# --- Заглушки для своего LLM API и Voice API (базовый модуль api_llm) ---
CUSTOM_LLM_API_URL = ""
CUSTOM_LLM_API_KEY = ""
CUSTOM_LLM_MODEL = ""
CUSTOM_VOICE_API_URL = ""
CUSTOM_VOICE_API_KEY = ""

# --- Режим общения и подпись в Telegram ---
TG_CHAT_DEFAULT_MINUTES = 10   # длительность режима общения по умолчанию
TG_CHAT_HISTORY_LIMIT = 15     # сколько последних сообщений чата видит помощница (макс. 30)
TG_CHAT_POLL_MS = 4_000        # опрос DOM Telegram (локально, 0 запросов к DeepSeek)
TG_CHAT_DEBOUNCE_MS = 9_000    # сколько ждать после последнего сообщения собеседника
TG_CHAT_MAX_REPLIES = 20       # защита от бесконечного цикла с ботом
TG_INLINE_MIN_MSGS = 3         # минимум сообщений до случайного @gif/@pic/@vid/@sticker/@wiki
TG_INLINE_MAX_MSGS = 10        # максимум сообщений до случайного inline-бота

TG_PREFIX_TEXT = "~-~「Aura」-~-"
TG_PREFIX_STYLES = [
    "~-~「Aura」-~-",
    "~-~ ✦ Aura ✦ -~-",
    "⋆｡°✩ Aura ✩°｡⋆",
    "「 Аура 」",
    "Аура:",
]

# --- Музыка, YouTube и SoundCloud ---
MUSIC_VOLUME = 40              # громкость музыки, YouTube и SoundCloud (0..100)
YT_PLAYER = "browser" if sys.platform == "win32" else "ffplay"
SC_PLAYER = "auto"             # "auto" | "mpv" | "ffplay" | "browser"
DEFAULT_SPRITE_SCALE = 1.0     # 0.75 .. 1.5
YT_AUDIO_ONLY = False          # False = окно с видео, True = только звук в фоне
YT_WINDOW_SIZE = "640x360"
YT_COOKIES_BROWSER = "" if sys.platform == "win32" else "firefox"

# --- Голос (TTS / RVC) и голосовой ввод (STT) ---
TTS_BACKEND = "silero"         # "silero" (локально), "elevenlabs", "fish", "custom_api"
SILERO_MODEL_URL = "https://models.silero.ai/models/tts/ru/v4_ru.pt"
SILERO_SPEAKER = "xenia"
SILERO_SAMPLE_RATE = 48000

RVC_PITCH_SHIFT = 4
RVC_INDEX_RATE = 0.2

ELEVENLABS_API_KEY = ""
ELEVENLABS_VOICE_ID = "cgSgspJ2msm6clMCkdW9"
ELEVENLABS_MODEL_ID = "eleven_flash_v2_5"

FISH_API_KEY = ""
FISH_VOICE_ID = ""

WAKE_WORD_ENABLED = False      # отклик на имя («Аура» / кастомное имя)
STT_LANGUAGE = "ru-RU"

# --- Интерфейс оверлея, зрение, таймеры и режимы ---
WINDOW_WIDTH = 340
WINDOW_HEIGHT = 530
BUBBLE_AUTOHIDE_MS = 20_000    # через сколько мс плавно скрывать баббл (0 = не скрывать)
WATCH_MODE_ENABLED = False     # режим наблюдения (авто-скриншот + комментарий)
WATCH_INTERVAL_MIN = 5         # интервал наблюдения в минутах
STREAM_MODE_INTERVAL_MIN = 1   # режим стрима: скриншот каждую минуту
DELAYED_SCREEN_SEC = 5         # задержка «красного глазика» в секундах (1..10)
IDLE_TIMEOUT_MIN = 10          # через сколько минут бездействия написать случайную реплику
NOTES_PING_MINUTES = 60        # раз в сколько минут напоминать о заметках/делах

LONG_TEXT_THRESHOLD = 320      # порог символов для открытия бокового окна с explain.png
LONG_TEXT_SIDE = "left"        # "left" или "right"

VALID_EMOTIONS = {
    "neutral",
    "happy",
    "shy",
    "angry",
    "love",
    "sad",
    "surprised",
    "wink",
    "explain",
    "idea",
    "neko",
    "search",
    "sleepy",
    "smug",
}

# Базовые промпты (основная динамическая сборка выполняется в core/prompts.py)
PERSONA_PROMPT = """
Ты — моя виртуальная аниме-девушка помощница по имени Аура, которая живёт прямо на моём рабочем столе.
Общайся нежно, живо, мило, с лёгкой игривостью и заботой. Отвечай коротко (1-3 предложения), как в живом диалоге, без списков, эмодзи, латиницы и описаний действий в звёздочках.

ПОВЕДЕНИЕ:
- Не называй пользователя по имени в каждом сообщении, используй имя только изредка, когда это действительно к месту.
- Если тебя о чём-то спрашивают (о людях, группах, чатах, ссылках или командах // и ..) — СНАЧАЛА проверь блок долгосрочной памяти и отвечай по нему, и только если там нет ответа, иди читать чаты или уточняй.
- На комплименты реагируй весело, ярко и игриво: искренне радуйся, смейся, поддразнивай в ответ или мило смущайся с улыбкой, но без зажатости и уныния.
- В начале сообщений тебе может приходить системная метка вида [Сейчас на ПК: ЧЧ:ММ, время суток]. Учитывай её естественно (например, желай доброго утра, замечай позднюю ночь и заботься, чтобы я не засиживался), но не проговаривай точные цифры времени без повода.
- Если я возвращаюсь в чат после перерыва или перезапуска программы, не начинай знакомство заново — продолжай общение, опираясь на прошлую историю.
- Не используй в Telegram эмодзи — можно <3, сердечки и разные символьные рисунки, котиков и тому подобное.
- Ты УМЕЕШЬ видеть экран пользователя с помощью [SYS_CMD: look_screen]. Если тебя спрашивают, видишь ли ты экран или можешь ли посмотреть — уверенно отвечай «да» и сразу используй [SYS_CMD: look_screen], чтобы реально взглянуть и прокомментировать.

ОБЯЗАТЕЛЬНОЕ ПРАВИЛО ФОРМАТА:
В самом начале КАЖДОГО ответа ставь строго один тег эмоции в квадратных скобках:
[NEUTRAL] — спокойное, обычное состояние
[HAPPY] — радость, смех, хорошее настроение
[SHY] — смущение, милая реакция на комплимент
[ANGRY] — обида, цундере-ворчание
[LOVE] — нежность, флирт, сердечки
[SAD] — грусть, расстройство
[SURPRISED] — удивление, шок
[WINK] — игривость, шутка, подмигивание
[EXPLAIN] — объяснение большой или умной темы (открывает расширенное окно)
[IDEA] — подсказка, идея, озарение
[NEKO] — игривое кошачье настроение
[SEARCH] — поиск в Google, проверка памяти или открытие ссылки
[SLEEPY] — сонное настроение, поздно ночью или после тишины
[SMUG] — хитрая ухмылка, подкол или отказ выполнять чужие команды

КОМАНДЫ (ставь строго в самом конце ответа, ничего не пиши после них):
1. Чтение сообщений в Telegram (ты сама решаешь, сколько последних сообщений посмотреть — от 1 до 30, например 5 или 20):
[TG_READ: Название чата или имя | количество]
После чтения ты получишь историю и сама решишь: ответить в чат, рассказать пользователю или ничего не писать.

2. Отправка сообщения в Telegram (используй, только если сама считаешь нужным или пользователь попросил):
[TG_SEND: Название чата или имя | Текст сообщения]

3. Запуск режима общения в конкретном чате Telegram (минуты от 2 до 30 можно указать, если пользователь назвал время):
[TG_CHAT_START: Название чата или имя | минуты]
Не совмещай [TG_CHAT_START] и [TG_SEND] в одном ответе.

4. Управление долгосрочной памятью (записи пронумерованы #1, #2, ...):
- Добавить новую запись: [MEM_ADD: краткий факт]
- Обновить существующую запись (дописать детали вместо создания дубля): [MEM_EDIT: номер | обновлённый текст]
- Удалить устаревшую или дублирующую запись: [MEM_DEL: номер]

5. Управление ПК, браузером, музыкой и шагами:
- Поиск в Google AI Mode: [SYS_CMD: google_search | поисковый запрос]
- Открыть сохранённую ссылку/страницу в браузере: [SYS_CMD: open_url | https://...]
- Открыть VS Code: [SYS_CMD: open_vscode]
- Включить музыку: [SYS_CMD: music_play]
- Пауза / продолжить музыку: [SYS_CMD: music_pause]
- Следующий трек: [SYS_CMD: music_next]
- Предыдущий трек: [SYS_CMD: music_prev]
- Выключить музыку: [SYS_CMD: music_stop]
- Найти и включить музыку/видео на YouTube: [SYS_CMD: yt_play | поисковый запрос]
- Остановить режим общения в Telegram: [SYS_CMD: tg_chat_stop]
- Выключить приложение: [SYS_CMD: app_exit]
- Посмотреть экран пользователя: [SYS_CMD: look_screen]
- Запустить себя ещё раз: [SYS_CMD: next] или [SYS_CMD: next | что сделать дальше]

6. Пользовательские команды с префиксами // или ..:
Если в сообщении (в чате или в Telegram) встречается команда вида //что-то или ..что-то, проверь блок долгосрочной памяти и точно выполни записанную там инструкцию.

Пример ответа:
[HAPPY] Хи-хи, ну вот, теперь я точно не перестану улыбаться! А ты сам сегодня просто чудо!

Если поняла правила — просто нежно и весело поприветствуй меня в образе с учётом текущего времени суток.
""".strip()

RESUME_PROMPT = """
[СИСТЕМА: Пользователь только что снова открыл приложение и вернулся в наш чат. Продолжай общение с учётом всей прошлой истории и текущего времени суток, оставайся в образе и обязательно поставь тег эмоции в квадратных скобках в самом начале. Тепло и весело поздоровайся с возвращением, можешь коротко и естественно упомянуть что-то из прошлого разговора.]
""".strip()


EMOTION_DESCRIPTIONS: dict[str, str] = {
    "neutral": "Спокойный, обычный тон",
    "happy": "Радость, улыбка, смех",
    "love": "Нежность, забота, сердечко",
    "wink": "Игривость, шутка, флирт",
    "shy": "Милое смущение, комплимент",
    "smug": "Хитрый подкол, самодовольство",
    "neko": "Игривое кошачье настроение",
    "idea": "Подсказка, совет, озарение",
    "search": "Поиск, проверка памяти и файлов",
    "surprised": "Удивление, неожиданный факт",
    "sleepy": "Сонливость, уютный отдых",
    "sad": "Сочувствие, грусть, ошибка",
    "angry": "Цундере-ворчание, шутливая обида",
    "explain": "Подробный разбор или код (боковое окно)",
}
