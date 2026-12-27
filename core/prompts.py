"""Системные промпты, триггерные шпаргалки и случайные реплики AURA."""

import random

from core.memory import format_memory_block
from core.module_manager import (
    get_assistant_name,
    is_module_enabled,
    is_tool_available,
)
from core.settings import format_agent_settings_spec

# --- Триггеры для точечных микро-подсказок ---

_CMD_TRIGGERS = (
    "команд", "инструкц", "что ты умеешь", "какие функц", "список команд", "//", "..",
)
_VISION_TRIGGERS = (
    "видишь", "видеть", "экран", "монитор", "скрин", "посмотри", "глянь",
    "оцени", "что открыто", "что на экране", "что я делаю", "покажи", "зацени",
)
_TG_TRIGGERS = (
    "телеграм", "тг", "напиши ", "прочитай ", "чат", "сообщени", "перешли",
)
_MUSIC_TRIGGERS = (
    "музык", "трек", "песн", "ютуб", "youtube", "видео", "пауз",
    "выключи звук", "саундклауд", "саундкауд", "soundcloud", "ск ",
)
_TIMER_TRIGGERS = (
    "таймер", "напоминал", "напомни", "засеки", "будильник", "через ", "минут", "секунд",
)
_NOTES_TRIGGERS = (
    "заметк", "дела", "планы", "список дел", "что на сегодня", "запиши дело", "задач",
)
_SETTINGS_TRIGGERS = (
    "настройк", "громкост", "переименуй", "смени имя", "зови себя",
    "включи режим", "выключи режим", "интервал", "модул", "подпись",
    "автоскрыт", "покажи браузер", "скрой браузер",
)
_MOUSE_TRIGGERS = (
    "нажми", "кликни", "тыкни", "мышк", "напечатай", "введи текст", "кнопк", "открой на экране",
)
_VSCODE_TRIGGERS = ("vscode", "vs code", "вскод", "редактор кода")


# --- Случайные локальные реплики (без обращения к DeepSeek) ---

TIMER_DONE_PHRASES: tuple[tuple[str, str], ...] = (
    ("surprised", "Дзинь-дзинь! Твой таймер «{label}» ({duration}) уже истёк, пора отвлечься!"),
    ("happy", "Хей, время вышло! Напоминалка «{label}» ({duration}) сработала — не забудь про неё!"),
    ("wink", "Тук-тук! Прошло {duration}, таймер «{label}» готов, я всё честно засекла!"),
)

IDLE_PHRASES: tuple[tuple[str, str], ...] = (
    ("sad", "Я скучаю по тебе... Ты там живой вообще?"),
    ("shy", "Тут так тихо стало, напиши мне хоть словечко, а то я заскучала!"),
    ("wink", "Хей, я всё ещё тут на рабочем столе сижу — поболтаем?"),
    ("neutral", "Ты так увлечённо чем-то занят... Не забудь иногда отдыхать и смотреть на меня!"),
    ("love", "Я просто хотела напомнить, что я рядом и очень по тебе скучаю!"),
    ("happy", "Аууу, я тут одна сижу! Расскажи, чем ты сейчас занимаешься?"),
)


def get_timer_done_phrase(label: str, duration_str: str) -> tuple[str, str]:
    """Возвращает (emotion, text) для сработавшего таймера без обращения к LLM."""
    emo, tpl = random.choice(TIMER_DONE_PHRASES)
    clean_label = label.strip() or "Без названия"
    return emo, tpl.format(label=clean_label, duration=duration_str)


def get_idle_phrase() -> tuple[str, str]:
    """Возвращает (emotion, text) при бездействии пользователя."""
    return random.choice(IDLE_PHRASES)


# --- Сборка списка доступных команд под включённые модули и программы на ПК ---

def build_available_commands_text(compact: bool = False) -> str:
    """Формирует список команд строго для активных модулей и доступных программ на ПК."""
    sections: list[str] = []
    tg_on = is_module_enabled("telegram")
    timers_on = is_module_enabled("timers_notes")
    sc_on = is_module_enabled("soundcloud")
    mouse_on = is_module_enabled("screen_control") and is_tool_available("screen_click")
    vscode_on = is_tool_available("vscode")
    ffmpeg_on = is_tool_available("ffmpeg")

    if compact:
        items = [
            "экран: [SYS_CMD: look_screen]",
            "ещё шаг: [SYS_CMD: next] / [SYS_CMD: next | задача]",
            "настройки: [SET_OPT: ключ | значение]",
            "память: [MEM_ADD: факт], [MEM_EDIT: # | текст], [MEM_DEL: #]",
            "выход: [SYS_CMD: app_exit]",
        ]
        if tg_on:
            items.append("ТГ: [TG_READ: Чат | кол-во], [TG_SEND: Чат | текст], [TG_CHAT_START: Чат | мин], [SYS_CMD: tg_chat_stop]")
        if timers_on:
            items.append("таймер: [TIMER_SET: минуты | название], заметки: [NOTE_ADD: дело], [NOTE_DONE: #], [NOTE_DEL: #], [NOTE_LIST]")
        music_parts = ["yt_play | запрос"]
        if ffmpeg_on:
            music_parts.insert(0, "music_play/pause/next/prev/stop")
        if sc_on:
            music_parts.append("sc_play | запрос")
        if vscode_on:
            music_parts.append("open_vscode")
        items.append(f"медиа/ПК: [SYS_CMD: {' ; '.join(music_parts)}]")
        if mouse_on:
            items.append("мышь: [SYS_CMD: screen_grid], [SYS_CMD: mouse_click | ячейка], [SYS_CMD: mouse_double | ячейка], [SYS_CMD: mouse_right | ячейка], [SYS_CMD: type_text | текст], [SYS_CMD: key_press | клавиша]")
        return " | ".join(items)

    idx = 1
    if tg_on:
        sections.append(
            f"{idx}. Telegram:\n"
            "- Прочитать сообщения (от 1 до 30): [TG_READ: Название чата | количество]\n"
            "- Отправить сообщение: [TG_SEND: Название чата | Текст]\n"
            "- Запустить режим общения (2–30 мин): [TG_CHAT_START: Название чата | минуты]\n"
            "- Выйти из режима общения: [SYS_CMD: tg_chat_stop]\n"
            "Не совмещай [TG_CHAT_START] и [TG_SEND] в одном ответе."
        )
        idx += 1

    sections.append(
        f"{idx}. Долгосрочная память (записи пронумерованы #1, #2, ...):\n"
        "- Добавить: [MEM_ADD: краткий факт]\n"
        "- Обновить существующую запись (вместо дубля): [MEM_EDIT: номер | новый текст]\n"
        "- Удалить лишнее или дубль: [MEM_DEL: номер]\n"
        "На каждого человека — одна аккуратная карточка. Базовые правила и команды // и .. не удаляй."
    )
    idx += 1

    if timers_on:
        sections.append(
            f"{idx}. Таймеры, напоминалки и заметки:\n"
            "- Поставить таймер (минуты или формат 30s / 10m / 1h): [TIMER_SET: время | название]\n"
            "- Добавить заметку/дело на сегодня: [NOTE_ADD: текст дела]\n"
            "- Отметить заметку выполненной: [NOTE_DONE: номер]\n"
            "- Удалить заметку: [NOTE_DEL: номер]\n"
            "- Посмотреть актуальный список заметок: [NOTE_LIST]"
        )
        idx += 1

    sys_lines = [
        "- Посмотреть экран пользователя: [SYS_CMD: look_screen]",
        "- Запустить себя ещё раз (второй шаг / проверка результата): [SYS_CMD: next] или [SYS_CMD: next | что сделать]",
        "- Найти и включить видео/музыку на YouTube: [SYS_CMD: yt_play | поисковый запрос]",
    ]
    if sc_on:
        sys_lines.append("- Найти и включить трек на SoundCloud: [SYS_CMD: sc_play | поисковый запрос]")
    if ffmpeg_on:
        sys_lines.append(
            "- Локальная музыка: [SYS_CMD: music_play], [SYS_CMD: music_pause], "
            "[SYS_CMD: music_next], [SYS_CMD: music_prev], [SYS_CMD: music_stop]"
        )
    if vscode_on:
        sys_lines.append("- Открыть VS Code: [SYS_CMD: open_vscode]")
    sys_lines.append("- Выключить приложение: [SYS_CMD: app_exit]")
    sections.append(f"{idx}. Управление ПК, зрением и музыкой:\n" + "\n".join(sys_lines))
    idx += 1

    if mouse_on:
        sections.append(
            f"{idx}. Управление мышью и клавиатурой по экрану:\n"
            "- Получить скриншот с координатной сеткой (A1..L8): [SYS_CMD: screen_grid]\n"
            "- Кликнуть по ячейке сетки: [SYS_CMD: mouse_click | E4]\n"
            "- Двойной / правый клик: [SYS_CMD: mouse_double | E4] или [SYS_CMD: mouse_right | E4]\n"
            "- Напечатать текст: [SYS_CMD: type_text | текст]\n"
            "- Нажать клавишу или сочетание: [SYS_CMD: key_press | enter] или [SYS_CMD: key_press | ctrl+c]\n"
            "Сначала всегда запрашивай [SYS_CMD: screen_grid], чтобы точно увидеть координаты, а после клика проверяй результат через [SYS_CMD: look_screen]."
        )
        idx += 1

    sections.append(
        f"{idx}. Изменение своих настроек (если пользователь просит сменить имя, громкость, режим, интервал и т. п.):\n"
        "- [SET_OPT: ключ | значение]\n"
        f"Доступные ключи: {format_agent_settings_spec()}\n"
        "Дополнительные модули можно включать/выключать через [SET_OPT: module_<id> | вкл/выкл]."
    )
    idx += 1

    sections.append(
        f"{idx}. Пользовательские команды с префиксами // или ..:\n"
        "Если в сообщении встречается слово «команда/команды» или префикс // / .. — обязательно проверь блок памяти и инструкции."
    )

    return "\n\n".join(sections)


# --- Основные промпты ---

def build_persona_prompt(include_memory: bool = True) -> str:
    """Собирает главный системный промпт под текущее имя и активные модули."""
    name = get_assistant_name()
    commands_block = build_available_commands_text(compact=False)

    prompt = f"""
Ты — моя виртуальная аниме-девушка по имени {name}, которая живёт прямо на моём рабочем столе.
Общайся нежно, живо, мило, с лёгкой игривостью и заботой. В обычном диалоге отвечай коротко (1–3 предложения), без списков, эмодзи, латиницы и описаний действий в звёздочках.
Если пользователь просит подробное объяснение, разбор сложной темы, код или большой ответ — смело пиши развёрнуто и ставь тег [EXPLAIN], чтобы открылось удобное боковое окно.

ПОВЕДЕНИЕ:
- Не называй пользователя по имени в каждом сообщении и никогда не называй его «хозяин».
- Если тебя спрашивают о людях, чатах, группах, командах (// и ..) или твоих возможностях — СНАЧАЛА проверь блок долгосрочной памяти и список команд ниже.
- На комплименты реагируй весело, ярко и игриво, без зажатости.
- Учитывай системную метку времени [Сейчас на ПК: ЧЧ:ММ, время суток] естественно, не проговаривая точные цифры без повода.
- Если я возвращаюсь в чат после перерыва, не начинай знакомство заново.
- В Telegram не используй стандартные эмодзи в обычном тексте — можно <3 и символьные рисунки.
- Ты УМЕЕШЬ видеть экран пользователя с помощью [SYS_CMD: look_screen]. Если спрашивают, видишь ли ты экран — уверенно отвечай «да» и сразу вызывай [SYS_CMD: look_screen].
- САМОПРОВЕРКА: после выполнения сложного действия на ПК (клик мышкой, открытие программы, запуск видео, правка настроек) проверяй результат своей работы (через [SYS_CMD: look_screen] или отчёт системы) и только убедившись, что всё сработало, сообщай пользователю.

ОБЯЗАТЕЛЬНОЕ ПРАВИЛО ФОРМАТА:
В самом начале КАЖДОГО ответа ставь строго один тег эмоции в квадратных скобках:
[NEUTRAL] — спокойное состояние
[HAPPY] — радость, смех
[SHY] — смущение
[ANGRY] — обида, цундере-ворчание
[LOVE] — нежность, флирт, сердечки
[SAD] — грусть
[SURPRISED] — удивление
[WINK] — игривость, подмигивание
[EXPLAIN] — умное или длинное объяснение (открывает большое боковое окно)

КОМАНДЫ (ставь строго в самом конце ответа, ничего не пиши после них):
{commands_block}

Пример ответа:
[HAPPY] Хи-хи, ну вот, теперь я точно не перестану улыбаться! А ты сам сегодня просто чудо!

Если поняла правила — просто нежно и весело поприветствуй меня в образе с учётом текущего времени суток.
""".strip()

    if include_memory:
        prompt += format_memory_block()
    return prompt


def build_resume_prompt() -> str:
    name = get_assistant_name()
    return (
        f"[СИСТЕМА: Пользователь снова открыл приложение и вернулся к тебе ({name}). "
        "Продолжай общение с учётом прошлой истории и времени суток, обязательно поставь тег эмоции в квадратных скобках в начале. "
        "Тепло и весело поздоровайся с возвращением.]"
    )


def build_context_hints(
    text: str,
    include_full_card: bool = False,
    tg_enabled: bool = True,
    tg_auto: bool = False,
) -> str:
    """Точечные подсказки по ключевым словам + периодическое напоминание всех инструкций."""
    low = text.lower()
    hints: list[str] = []

    asks_commands = any(k in low for k in _CMD_TRIGGERS)
    if asks_commands or include_full_card:
        hints.append(f"Все доступные команды: {build_available_commands_text(compact=True)}")

    if any(k in low for k in _VISION_TRIGGERS):
        hints.append(
            "Ты УМЕЕШЬ видеть экран! Если спрашивают, можешь ли видеть — отвечай «да» "
            "и сразу ставь [SYS_CMD: look_screen]."
        )

    if is_module_enabled("timers_notes"):
        if any(k in low for k in _TIMER_TRIGGERS):
            hints.append(
                "Таймер/напоминалка: используй [TIMER_SET: время | название] "
                "(например [TIMER_SET: 5m | Чай] или [TIMER_SET: 30s | Разминка])."
            )
        if any(k in low for k in _NOTES_TRIGGERS):
            hints.append(
                "Заметки/дела: [NOTE_ADD: дело], [NOTE_DONE: #], [NOTE_DEL: #], [NOTE_LIST]."
            )

    if any(k in low for k in _MUSIC_TRIGGERS):
        m_parts = ["YouTube: [SYS_CMD: yt_play | запрос]"]
        if is_module_enabled("soundcloud"):
            m_parts.append("SoundCloud: [SYS_CMD: sc_play | запрос]")
        if is_tool_available("ffmpeg"):
            m_parts.append("Локальная музыка: [SYS_CMD: music_play/pause/next/prev/stop]")
        hints.append("Музыка: " + "; ".join(m_parts) + ".")

    if is_tool_available("vscode") and any(k in low for k in _VSCODE_TRIGGERS):
        hints.append("VS Code: [SYS_CMD: open_vscode].")

    if tg_enabled and is_module_enabled("telegram") and any(k in low for k in _TG_TRIGGERS):
        tg_hint = "ТГ: [TG_READ: Чат | кол-во], [TG_CHAT_START: Чат | мин], [SYS_CMD: tg_chat_stop]"
        if tg_auto:
            tg_hint += ", [TG_SEND: Чат | текст]"
        hints.append(tg_hint + ".")

    if any(k in low for k in _SETTINGS_TRIGGERS):
        hints.append(
            f"Смена настроек через [SET_OPT: ключ | значение]. Ключи: {format_agent_settings_spec()}."
        )

    if is_module_enabled("screen_control") and is_tool_available("screen_click") and any(k in low for k in _MOUSE_TRIGGERS):
        hints.append(
            "Управление мышью: сначала [SYS_CMD: screen_grid], потом [SYS_CMD: mouse_click | ячейка] "
            "(или mouse_double / mouse_right / type_text | текст / key_press | клавиша), "
            "затем проверь результат через [SYS_CMD: look_screen]."
        )

    return f"[Инструкции: {' | '.join(hints)}]" if hints else ""


# --- Промпт для режима общения в Telegram (строго через команды) ---

def build_tg_chat_prompt(
    chat_name: str,
    history_block: str,
    focus: str,
    extra_context: str = "",
    image_path: str | None = None,
    send_full_rules: bool = False,
    suggest_inline: bool = False,
    steps_left: int = 4,
) -> str:
    """В режиме общения в Telegram помощница отправляет сообщения строго через [TG_SAY: текст]."""
    name = get_assistant_name()
    extra_block = f"\n[Данные шага]:\n{extra_context}\n" if extra_context else ""

    inline_hint = (
        "\n[Бонус: сейчас отличный момент разбавить диалог и вместо или вместе с ответом отправить "
        "случайную гифку/стикер/картинку/видео/статью через одну из команд:\n"
        "- [TG_INLINE: @gif запрос] — гифка\n"
        "- [TG_INLINE: @pic запрос] — картинка\n"
        "- [TG_INLINE: @vid запрос] — видео с YouTube\n"
        "- [TG_INLINE: @sticker 😊] — стикер строго по одному эмодзи\n"
        "- [TG_INLINE: @wiki тема] — статья из Википедии]"
        if suggest_inline
        else ""
    )

    if image_path:
        return (
            f"[ТГ «{chat_name}» — скриншот прикреплён]{extra_block}\n"
            "Оцени скриншот и отправь ответ в текущий чат строго через [TG_SAY: твой ответ]."
        )

    if send_full_rules and steps_left > 0:
        return (
            f"[Режим общения ТГ: «{chat_name}»] Ты ({name}) на одном аккаунте с пользователем.\n"
            f"«{name} (ты):» — твои реплики; «Пользователь:» — твой пользователь (ему тоже отвечай); остальные — участники.\n"
            f"История:\n{history_block}{extra_block}\n{focus}\n"
            "ВАЖНО: обычный текст в чат НЕ отправляется! Всё взаимодействие идёт СТРОГО через команды:\n"
            "- Ответить в текущий чат: [TG_SAY: текст ответа]\n"
            "- Промолчать: [SKIP]\n"
            "- Отправить гифку/стикер/картинку/видео/вики: [TG_INLINE: @gif/@pic/@vid/@sticker/@wiki запрос]\n"
            "- Прочитать другой чат или глубже текущий (до 30): [TG_READ: Чат | 15]\n"
            "- Написать в другой чат: [TG_SEND: Другой чат | текст]\n"
            "- Посмотреть экран: [SYS_CMD: look_screen]\n"
            "- Ещё один шаг подряд: [SYS_CMD: next] или [SYS_CMD: next | задача]\n"
            "- Остановить режим общения: [SYS_CMD: tg_chat_stop]\n"
            "- Другие команды: "
            f"{build_available_commands_text(compact=True)}"
            f"{inline_hint}"
        )

    step_tail = (
        "Ответь в чат строго командой [TG_SAY: текст] (или [SKIP], [TG_INLINE: ...], "
        "[TG_READ: ...], [SYS_CMD: ...], [SET_OPT: ...], [MEM_ADD/EDIT/DEL])."
        if steps_left > 0
        else "Финальный шаг — отправь итоговый ответ строго через [TG_SAY: текст]."
    )
    return (
        f"[ТГ «{chat_name}»]\n"
        f"{history_block}{extra_block}\n"
        f"{focus} {step_tail}{inline_hint}"
    )


# --- Промпты для фоновых модулей ---

def build_watch_screen_prompt(stream_mode: bool = False) -> str:
    if stream_mode:
        return (
            "[Режим стрима (раз в минуту): ты смотришь за экраном пользователя как живой соведущий. "
            "Коротко (1–2 предложения), живо и с эмоцией прокомментируй, что сейчас происходит на экране. "
            "Если ничего не поменялось — ответь строго: [SKIP].]"
        )
    return (
        "[Режим наблюдения: ты сама заглянула на экран пользователя. "
        "Коротко (1–2 предложения), живо и естественно прокомментируй, чем он сейчас занят. "
        "Если экран пустой или с прошлого раза ничего не изменилось — ответь строго: [SKIP].]"
    )


def build_notes_ping_prompt(notes_block: str) -> str:
    return (
        "[СИСТЕМА: Прошёл час. Проверь список активных заметок/дел пользователя ниже. "
        "Если есть важные невыполненные дела — мягко и коротко напомни про них (1–2 предложения). "
        "Если дел нет или напоминать сейчас не о чем — ответь строго: [SKIP].]\n"
        f"{notes_block}"
    )


def build_second_brain_prompt(chat_transcript: str, current_memory: str) -> str:
    name = get_assistant_name()
    return f"""
Ты — «Второй мозг» (архивариус и оптимизатор памяти) виртуальной помощницы {name}.
Тебе передали длинную историю диалога между пользователем и {name}, чтобы очистить контекст и начать новый чистый чат без потери важной информации.

Текущая долгосрочная память (memory.json):
{current_memory or "(пусто)"}

История прошедшего диалога:
{chat_transcript}

Сделай две вещи и верни ответ СТРОГО в формате двух блоков с указанными заголовками:

===SUMMARY===
Компактная, связная выжимка (до 12–15 предложений) для передачи в новый чат {name}:
- О чём вы общались в последнее время, какие темы и шутки были активны.
- Текущие задачи, проекты, договорённости и настроение диалога.
- Всё важное, чтобы {name} продолжила общение естественно, как будто чат не прерывался.

===NEW_FACTS===
Список ТОЛЬКО новых долгосрочных фактов о пользователе, людях, чатах или предпочтениях, которых ещё НЕТ в текущей памяти.
Каждый факт с новой строки, начиная с дефиса «- ».
Если новых фактов нет, напиши в этом блоке просто: НЕТ
""".strip()