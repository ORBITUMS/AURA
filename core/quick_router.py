# AURA 5.9
"""Локальный роутер быстрых команд AURA 5.9 (Zero-Latency Command Router):
перехватывает типовые команды (музыка/СК, настройки, инструкции, игры, таймеры, Google, окна) за ~0.05 сек без LLM."""

from dataclasses import dataclass
import re
import time

from core.module_manager import is_module_enabled, is_paid_unlocked
from core.settings import update_settings
from modules.scenarios import match_scenario
from modules.timers_notes import add_timer
from modules.file_manager import handle_confirmation_reply
from modules.tg_watcher import tg_watcher
from modules.window_control import close_window_or_app

_RE_VOL_SET = re.compile(
    r"^(?:сделай|поставь|установи|выстави)?\s*(?:громкость|звук)\s*(?:на\s*)?(\d{1,3})\s*%?$",
    flags=re.IGNORECASE,
)
_RE_GOOGLE = re.compile(r"^(?:загугл\w*|погугл\w*|найди\s+в\s+гугл\w*)\s+(.+)$", flags=re.IGNORECASE)
_RE_TIMER = re.compile(
    r"^(?:поставь\s+)?(?:таймер|напоминал\w*|засеки)\s+(?:на\s+)?(\d+(?:[.,]\d+)?\s*(?:ч|час\w*|м|мин\w*|с|сек\w*|h|m|s)?)(?:\s+(.+))?$",
    flags=re.IGNORECASE,
)
_RE_CLOSE_WIN = re.compile(r"^(?:закрой|выключи|заверши)\s+(.+)$", flags=re.IGNORECASE)
_RE_YT_STOP = re.compile(r"^(?:закрой|выключи|останови|убери)\s+(?:окно\s+|мини[\s-]?окно\s+)?(?:ютуб\w*|youtube|видео|ролик)$", flags=re.IGNORECASE)
_RE_OPEN_APP = re.compile(r"^(?:открой|запусти)\s+(?:приложение\s+|программу\s+)?(.+)$", flags=re.IGNORECASE)
_RE_SLASH_SCREEN = re.compile(r"^//(?:скрин|screen)(2)?(?:\s+(.+))?$", flags=re.IGNORECASE)
_RE_SITE_SEARCH = re.compile(r"^(?:найди|поищи)\s+(?:на|в)\s+(ютуб\w*|youtube|гитхаб\w*|github|википеди\w*|вики|wiki|яндекс\w*|yandex|гугл\w*|google|озон\w*|ozon|вб|wb|wildberries|кинопоиск\w*|kinopoisk|реддит\w*|reddit|твич\w*|twitch|хабр\w*|habr|пинтерест\w*|pinterest)\s+(.+)$", flags=re.IGNORECASE)
_RE_OPEN_SITE = re.compile(r"^(?:открой|зайди\s+на)\s+(?:сайт\s+)?(.+)$", flags=re.IGNORECASE)
_RE_WALLPAPER = re.compile(r"^(?:поставь|установи|смени|поменяй|обнови)\s+(?:мне\s+)?(?:другие\s+|новые\s+)?обои(?:\s+на\s+рабочий\s+стол)?(?:\s+(?:на|с|про|из)\s+)?(.*)$", flags=re.IGNORECASE)
_RE_BRIGHTNESS = re.compile(r"^(?:сделай\s+|поставь\s+|выстави\s+)?яркость\s+(?:экрана\s+)?(?:на\s+)?([+-]?\d{1,3})\s*%?$", flags=re.IGNORECASE)
_RE_WORKSPACE = re.compile(r"^(?:включи\s+|запусти\s+|активируй\s+)?режим\s+(кода|код|разработки|игры|игра|фокуса|фокус|уч[её]бы)$", flags=re.IGNORECASE)
_RE_SORT_DL = re.compile(r"^(?:разбери|отсортируй|прибери)\s+(?:папку\s+)?загрузк\w*(.*)$", flags=re.IGNORECASE)
_RE_POWER_SHUT = re.compile(r"^выключи\s+(?:пк|комп|компьютер)\s+через\s+(\d{1,4})\s*(?:м|мин\w*|ч|час\w*)?$", flags=re.IGNORECASE)
_RE_TUNNEL_START = re.compile(r"^(?:подними|запусти|открой)\s+(?:ssh[\s-]?)?туннель\s+(?:на\s+)?(?:порт\s+)?(\d{2,5})(?:\s+(pinggy|localhost\.run))?$", flags=re.IGNORECASE)
_RE_TRANSLATE_DIRECT = re.compile(r"^переведи\s+(.+)$", flags=re.IGNORECASE)
_RE_MUSIC_BARE = re.compile(r"^(?:включи|поставь|запусти)\s+музык\w*$", flags=re.IGNORECASE)
_RE_MUSIC_SRC = re.compile(
    r"^(?:включи|поставь|запусти)?\s*(?:музык\w*|трек\w*|песн\w*)?\s*(?:в|на|из|через)\s+"
    r"(ск|sc|саундклауд\w*|soundcloud|ютуб\w*|youtube|файл\w*|папк\w*|локальн\w*)(?:\s+(.+))?$",
    flags=re.IGNORECASE,
)
# Ловит фразы вида «включи намёки в ск», «поставь фонк на ск», «включи лофи на ютубе» (тема ПЕРЕД источником!)
_RE_MUSIC_TOPIC_FIRST = re.compile(
    r"^(?:включи|поставь|запусти|найди)\s+(.+?)\s+(?:в|на|через)\s+"
    r"(ск|sc|саундклауд\w*|soundcloud|ютуб\w*|youtube)$",
    flags=re.IGNORECASE,
)
_RE_OPEN_SETTINGS = re.compile(
    r"^(?:открой|покажи|запусти)\s+(?:мне\s+)?(?:свои\s+|твои\s+)?настройк\w*$",
    flags=re.IGNORECASE,
)
_RE_OPEN_GUIDE = re.compile(
    r"^(?:открой|покажи|запусти)\s+(?:мне\s+)?(?:свою\s+|твою\s+)?(?:инструкц\w*|гайд|справк\w*)$",
    flags=re.IGNORECASE,
)
_RE_GAME_PINGPONG = re.compile(
    r"^(?:запусти|открой|включи|давай\s+(?:поиграем|сыграем)\s+в|поиграем\s+в|сыграем\s+в)\s+(?:игру\s+)?(?:пинг[\s-]?понг|ping[\s-]?pong)$",
    flags=re.IGNORECASE,
)
_RE_GAME_BLACKJACK = re.compile(
    r"^(?:запусти|открой|включи|давай\s+(?:поиграем|сыграем)\s+в|поиграем\s+в|сыграем\s+в)\s+(?:игру\s+)?(?:21|двадцать\s+одно|бл[эе]кджек|blackjack)$",
    flags=re.IGNORECASE,
)


@dataclass
class QuickRouteResult:
    handled: bool = False
    emotion: str = "happy"
    reply: str = ""
    use_tts_cache: bool = True
    llm_prompt: str | None = None
    # Мгновенное UI-действие для WaifuOverlay ("open_settings" | "open_guide" | "start_game:game_pingpong" | ...)
    ui_action: str | None = None


class QuickCommandRouter:
    """Мгновенный локальный роутер команд (0.05 сек без LLM)."""

    def __init__(self, sys_ctrl):
        self._sys = sys_ctrl
        self._awaiting_music_source = False
        self._awaiting_rasskazhem_egg = False
        self._awaiting_update_confirm = False

    def arm_rasskazhem_egg(self) -> None:
        self._awaiting_rasskazhem_egg = True

    def arm_startup_update(self) -> None:
        self._awaiting_update_confirm = True

    def route(self, raw_text: str) -> QuickRouteResult:
        text = " ".join((raw_text or "").strip().split())
        if not text:
            return QuickRouteResult(handled=False)
        low = text.lower().rstrip("!.?")

        # -2. Мгновенное подтверждение «да / нет» для модуля файлов (без ИИ)
        fm_ans = handle_confirmation_reply(text)
        if fm_ans is not None:
            ok_fm, msg_fm = fm_ans
            return QuickRouteResult(handled=True, emotion="happy" if ok_fm else "sad", reply=msg_fm, use_tts_cache=False)

        # -1.8 Подтверждение «да/нет» для Shell-агента:
        # отмену отвечаем мгновенно без ИИ, а результат выполненной команды отдаём в LLM, чтобы Аура сама красиво ответила и продолжила задачу!
        try:
            from modules.shell_agent import handle_shell_confirmation
            sh_ans = handle_shell_confirmation(text)
            if sh_ans is not None:
                ok_sh, msg_sh = sh_ans
                if msg_sh.startswith("Хорошо, отменила"):
                    return QuickRouteResult(handled=True, emotion="wink", reply=msg_sh, use_tts_cache=True)
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        f"[СИСТЕМА — Пользователь подтвердил выполнение команды в терминале. Вот результат]:\n{msg_sh}\n"
                        "НЕ копируй сырой вывод консоли пользователю — коротко и по-человечески на русском расскажи, что нашла/сделала, "
                        "и если нужно сразу выполнить следующее действие (например открыть найденный файл через [SYS_CMD: open_file | путь]), сделай это!"
                    ),
                )
        except Exception:
            pass

        # -1.7 Подтверждение «да/нет» для Clipboard Sense (без ИИ)
        try:
            from modules.clipboard_sense import clipboard_sense
            cs_ans = clipboard_sense.handle_user_reply(text)
            if cs_ans is not None:
                kind_cs, payload_cs = cs_ans
                if kind_cs == "cancel":
                    return QuickRouteResult(handled=True, emotion="wink", reply=payload_cs, use_tts_cache=True)
                if kind_cs == "llm_prompt":
                    return QuickRouteResult(handled=False, llm_prompt=payload_cs)
                if kind_cs == "sys_cmd":
                    return QuickRouteResult(handled=False, llm_prompt=f"[СИСТЕМА: Выполни сразу [SYS_CMD: {payload_cs}].]")
        except Exception:
            pass

        # -1.6 Быстрое закрытие перегруженного процесса из Монитора аномалий
        if low in ("убей процесс", "убей его", "закрой процесс", "закрой его"):
            try:
                from modules.anomaly_monitor import anomaly_monitor
                ok_am, msg_am = anomaly_monitor.kill_last_culprit()
                if ok_am or "недавнего" not in msg_am:
                    return QuickRouteResult(handled=True, emotion="wink" if ok_am else "sad", reply=msg_am, use_tts_cache=False)
            except Exception:
                pass

        # -1. Мгновенное подтверждение «да / нет» для наблюдателя входящих Telegram (без ИИ)
        tgw_ans = tg_watcher.handle_user_answer(text) if len(low.split()) <= 3 else None
        if tgw_ans is not None:
            act, chat_t, extra = tgw_ans
            if act == "cancel":
                return QuickRouteResult(handled=True, emotion="wink", reply=extra, use_tts_cache=True)
            if act == "read":
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        f"[СИСТЕМА: Пользователь согласился посмотреть новые сообщения в Telegram (чат «{chat_t}»). "
                        f"Сразу прочитай чат через [TG_READ: {chat_t} | 10], коротко перескажи, что там написали, "
                        "и в конце спроси пользователя: «Ответить?»]"
                    ),
                )
            if act == "reply_prompt":
                detail = f" Пожелание пользователя: «{extra}»." if extra else " Напиши уместный короткий ответ."
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        f"[СИСТЕМА: Пользователь подтвердил, что нужно ответить в чат «{chat_t}».{detail} "
                        f"Сразу отправь ответ через [TG_SEND: {chat_t} | текст] и коротко подтверди.]"
                    ),
                )

        # -0.6 Подтверждение «да/нет» на автообновление из GitHub при старте (без ИИ)
        if self._awaiting_update_confirm:
            yes_u = {"да", "давай", "обнови", "обновляй", "обновить", "ага", "конечно", "ок", "окей", "yes"}
            no_u = {"нет", "неа", "не надо", "потом", "позже", "отмена", "отмени", "не сейчас", "no"}
            if low in yes_u or any(low.startswith(w + " ") for w in ("да", "давай", "обнови")):
                self._awaiting_update_confirm = False
                update_settings(update_prompt_snooze_until=0.0)
                return QuickRouteResult(
                    handled=True,
                    emotion="happy",
                    reply="Скачиваю и устанавливаю свежее обновление из GitHub — подожди пару секунд…",
                    use_tts_cache=False,
                    ui_action="apply_github_update",
                )
            if low in no_u or any(low.startswith(w + " ") for w in ("нет", "не надо", "позже", "потом")):
                self._awaiting_update_confirm = False
                update_settings(update_prompt_snooze_until=time.time() + 3 * 86400)
                return QuickRouteResult(
                    handled=True,
                    emotion="wink",
                    reply="Хорошо, напомню про обновление через 3 дня — если передумаешь, оно всегда в Настройках → Автообновление ♡",
                    use_tts_cache=False,
                )
            self._awaiting_update_confirm = False

        # -0.5 Пасхалка: ответ «да/нет» на предложение послушать «Расскажем» в SoundCloud
        if self._awaiting_rasskazhem_egg:
            self._awaiting_rasskazhem_egg = False
            yes_w = {"да", "давай", "го", "включай", "включи", "ага", "конечно", "ок", "окей", "yes"}
            no_w = {"нет", "неа", "не надо", "потом", "не хочу", "no"}
            if low in yes_w or any(low.startswith(w + " ") for w in ("да", "давай", "включай", "включи")):
                ok_egg, msg_egg = self._sys.execute("sc_play | расскажем")
                return QuickRouteResult(
                    handled=True,
                    emotion="love" if ok_egg else "sad",
                    reply=f"Ура, включаю «Расскажем» в SoundCloud! ♡ ({msg_egg})" if ok_egg else msg_egg,
                    use_tts_cache=False,
                )
            if low in no_w:
                return QuickRouteResult(handled=True, emotion="wink", reply="Ладно-ладно, в другой раз послушаем ♡", use_tts_cache=True)

        # -0.3 Команды //скрин [ИмяЧата] (без Ауры/HUD) и //скрин2 [ИмяЧата] (с Аурой и HUD) без LLM
        m_scr = _RE_SLASH_SCREEN.match(text)
        if m_scr:
            with_aura = bool(m_scr.group(1))
            target_chat = (m_scr.group(2) or "").strip().strip("«»\"'")
            act_name = "quick_tg_screen2" if with_aura else "quick_tg_screen"
            label_s = "скриншот экрана вместе со мной" if with_aura else "скриншот всего экрана"
            return QuickRouteResult(
                handled=True,
                emotion="wink",
                reply=f"Делаю {label_s} и отправляю в «{target_chat}»…" if target_chat else f"Делаю {label_s}…",
                use_tts_cache=False,
                ui_action=f"{act_name}:{target_chat}",
            )

        # -0.2 Команда //хелп — выводит вообще все команды мгновенно БЕЗ участия LLM
        if low in ("//хелп", "//помощь", "//команды", "//help"):
            from modules.tg_remote_bot import build_all_commands_help_text
            return QuickRouteResult(
                handled=True,
                emotion="explain",
                reply=build_all_commands_help_text(),
                use_tts_cache=False,
            )

        # 0. Пользовательские сценарии
        scen = match_scenario(text)
        if scen:
            mode, emo, rep = scen
            if mode == "prompt":
                print(f"[QuickRouter] Сценарий (задание Ауре) -> {rep[:60]}")
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=f"[СИСТЕМА — Выполни пользовательский сценарий]: {rep}",
                )
            print(f"[QuickRouter] Сценарий (мгновенно) -> [{emo.upper()}] {rep[:60]}")
            return QuickRouteResult(handled=True, emotion=emo, reply=rep, use_tts_cache=True)

        # 0.5 Открытие настроек, инструкции и встроенных игр (без ИИ!)
        if _RE_OPEN_SETTINGS.match(low):
            return QuickRouteResult(
                handled=True,
                emotion="wink",
                reply="Открываю настройки!",
                ui_action="open_settings",
            )
        if _RE_OPEN_GUIDE.match(low):
            return QuickRouteResult(
                handled=True,
                emotion="idea",
                reply="Открываю инструкцию!",
                ui_action="open_guide",
            )
        if _RE_GAME_PINGPONG.match(low):
            if is_paid_unlocked("game_pingpong"):
                return QuickRouteResult(
                    handled=True,
                    emotion="happy",
                    reply="Запускаю Пинг-Понг 90-х! Готовься, я не поддаюсь ♡",
                    ui_action="start_game:game_pingpong",
                )
            return QuickRouteResult(
                handled=True,
                emotion="shy",
                reply="Пинг-Понг пока закрыт — разблокируй его бесплатно в Настройках → Модули → Расширенные модули!",
                ui_action="open_settings",
            )
        if _RE_GAME_BLACKJACK.match(low):
            if is_paid_unlocked("game_blackjack"):
                return QuickRouteResult(
                    handled=True,
                    emotion="smug",
                    reply="Раскладываю карты — играем в 21! Посмотрим, кому повезёт ♡",
                    ui_action="start_game:game_blackjack",
                )
            return QuickRouteResult(
                handled=True,
                emotion="shy",
                reply="Игра «21» пока закрыта — разблокируй её бесплатно в Настройках → Модули → Расширенные модули!",
                ui_action="open_settings",
            )

        # 1. Если на прошлом шаге спросили «где включить музыку?»
        if self._awaiting_music_source:
            self._awaiting_music_source = False
            m_src = self._parse_music_source_reply(low, text)
            if m_src is not None:
                return m_src

        # 2. Базовые команды музыки без ИИ (включая «включи намёки в ск» — тема до источника!)
        if _RE_MUSIC_BARE.match(low):
            self._awaiting_music_source = True
            return QuickRouteResult(
                handled=True,
                emotion="wink",
                reply="Где включить музыку — в SoundCloud (ск), на YouTube или из локальных файлов? Можешь сразу дописать название трека!",
                use_tts_cache=True,
            )

        m_tf = _RE_MUSIC_TOPIC_FIRST.match(low)
        if m_tf:
            topic = (m_tf.group(1) or "").strip()
            src_raw = (m_tf.group(2) or "").lower()
            # Если просят избранное/лайки — отдаём в LLM с точной командой sc_play_likes
            if any(w in topic for w in ("избранн", "лайк", "фейворит", "favorite")):
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        "[СИСТЕМА: Пользователь просит включить или посмотреть Избранное (лайки) в SoundCloud! "
                        "Используй [SYS_CMD: sc_likes] или [SYS_CMD: sc_play_likes] — НЕ используй look_screen.]"
                    ),
                )
            return self._play_direct_source(src_raw, topic)

        m_ms = _RE_MUSIC_SRC.match(low)
        if m_ms:
            src_raw = m_ms.group(1).lower()
            topic = (m_ms.group(2) or "").strip()
            if topic and any(w in topic for w in ("избранн", "лайк", "фейворит", "favorite")):
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        "[СИСТЕМА: Пользователь просит Избранное (лайки) в SoundCloud! "
                        "Используй [SYS_CMD: sc_likes] или [SYS_CMD: sc_play_likes] — НЕ используй look_screen.]"
                    ),
                )
            return self._handle_music_with_source(src_raw, topic)

        # 3. Управление плеером
        if low in ("пауза", "поставь паузу", "поставь на паузу", "паузу"):
            ok, msg = self._sys.execute("music_pause")
            return QuickRouteResult(handled=True, emotion="wink" if ok else "sad", reply=msg)
        if low in ("продолжи музыку", "продолжай музыку", "сними с паузы"):
            ok, msg = self._sys.execute("music_play")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)
        if low in ("следующий трек", "следующая песня", "дальше трек", "некст трек"):
            ok, msg = self._sys.execute("music_next")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)
        if low in ("предыдущий трек", "предыдущая песня", "прошлый трек"):
            ok, msg = self._sys.execute("music_prev")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)
        if low in ("выключи музыку", "стоп музыка", "останови музыку"):
            ok, msg = self._sys.execute("music_stop")
            return QuickRouteResult(handled=True, emotion="neutral" if ok else "sad", reply=msg)

        # 4. Громкость
        m_vol = _RE_VOL_SET.match(low)
        if m_vol:
            vol = max(0, min(100, int(m_vol.group(1))))
            self._sys.set_volume(vol)
            return QuickRouteResult(handled=True, emotion="wink", reply=f"Поставила громкость музыки на {vol}%!")
        if low in ("тише", "сделай тише", "потише"):
            new_v = max(0, self._sys.volume - 15)
            self._sys.set_volume(new_v)
            return QuickRouteResult(handled=True, emotion="wink", reply=f"Сделала потише — {new_v}%.")
        if low in ("громче", "сделай громче", "погромче"):
            new_v = min(100, self._sys.volume + 15)
            self._sys.set_volume(new_v)
            return QuickRouteResult(handled=True, emotion="happy", reply=f"Сделала погромче — {new_v}%!")

        # 5. Google AI-поиск
        if is_module_enabled("google_search"):
            m_g = _RE_GOOGLE.match(text)
            if m_g:
                q = m_g.group(1).strip()
                ok, msg = self._sys.execute(f"google_search | {q}")
                return QuickRouteResult(handled=True, emotion="search" if ok else "sad", reply=msg)

        # 6. Локальные таймеры без ИИ
        if is_module_enabled("timers_notes"):
            m_t = _RE_TIMER.match(text)
            if m_t:
                dur = m_t.group(1).strip()
                lbl = (m_t.group(2) or "").strip()
                ok, msg = add_timer(dur, lbl)
                return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)

        # 6.5 Закрытие мини-окна YouTube (mpv / ffplay)
        if _RE_YT_STOP.match(low):
            ok, msg = self._sys.execute("yt_stop")
            return QuickRouteResult(handled=True, emotion="wink" if ok else "sad", reply=msg)

        # 7. Закрытие окон/программ
        if is_module_enabled("window_control"):
            m_c = _RE_CLOSE_WIN.match(text)
            if m_c:
                target = m_c.group(1).strip()
                t_low = target.lower()
                if not any(w in t_low for w in ("музык", "звук", "себя", "ауру", "режим", "таймер", "пк", "комп")):
                    ok, msg = self._sys.execute(f"close_window | {target}")
                    if ok:
                        return QuickRouteResult(handled=True, emotion="wink", reply=msg)

        # 8. Быстрый запуск известных приложений (телеграм, дискорд, хром, стим, калькулятор, обсидиан и др.)
        m_oa = _RE_OPEN_APP.match(low)
        if m_oa:
            app_target = m_oa.group(1).strip()
            known_apps = (
                "телеграм", "telegram", "дискорд", "discord", "хром", "chrome", "фаерфокс", "firefox",
                "стим", "steam", "спотифай", "spotify", "обсидиан", "obsidian", "годот", "godot",
                "блендер", "blender", "калькулятор", "calculator", "блокнот", "notepad",
                "терминал", "terminal", "проводник", "vscode", "vs code", "вскод", "obs", "обс", "paint", "пэйнт",
            )
            if app_target in known_apps:
                ok, msg = self._sys.execute(f"open_app | {app_target}")
                return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)

        # 9. JARVIS 5.9.1 быстрые команды (ПК, Workspaces, Загрузки, Порты, Брифинг, HUD, Hands-Free, Region/OCR, Перевод)
        if is_module_enabled("pc_control"):
            from modules.pc_control import execute_pc_command
            m_wp = _RE_WALLPAPER.match(text)
            if m_wp:
                wp_arg = (m_wp.group(1) or "").strip()
                wp_arg = re.sub(r"\s*на\s+рабочий\s+стол\s*$", "", wp_arg, flags=re.IGNORECASE).strip()
                ok_wp, msg_wp = execute_pc_command("pc_wallpaper", wp_arg)
                return QuickRouteResult(handled=True, emotion="happy" if ok_wp else "sad", reply=msg_wp, use_tts_cache=False)
            m_br = _RE_BRIGHTNESS.match(low)
            if m_br:
                ok_b, msg_b = execute_pc_command("pc_brightness", m_br.group(1))
                return QuickRouteResult(handled=True, emotion="wink" if ok_b else "sad", reply=msg_b)
            if low in ("заблокируй экран", "блокировка экрана"):
                ok_p, msg_p = execute_pc_command("pc_power", "lock")
                return QuickRouteResult(handled=True, emotion="wink" if ok_p else "sad", reply=msg_p)
            if low in ("отмени выключение", "отмена выключения"):
                ok_p, msg_p = execute_pc_command("pc_power", "cancel")
                return QuickRouteResult(handled=True, emotion="happy" if ok_p else "sad", reply=msg_p)
            m_ps = _RE_POWER_SHUT.match(low)
            if m_ps:
                num = int(m_ps.group(1))
                if "ч" in low:
                    num *= 60
                ok_p, msg_p = execute_pc_command("pc_power", f"shutdown_{num}")
                return QuickRouteResult(handled=True, emotion="wink" if ok_p else "sad", reply=msg_p)
            m_ws = _RE_WORKSPACE.match(low)
            if m_ws:
                ok_w, msg_w = execute_pc_command("workspace", m_ws.group(1), sys_ctrl=self._sys)
                return QuickRouteResult(handled=True, emotion="happy" if ok_w else "sad", reply=msg_w, use_tts_cache=False)
            m_dl = _RE_SORT_DL.match(low)
            if m_dl:
                tail = (m_dl.group(1) or "").lower()
                mode_dl = "dupes" if ("дубл" in tail or "очист" in tail) else "clean"
                ok_d, msg_d = execute_pc_command("sort_downloads", mode_dl)
                return QuickRouteResult(handled=True, emotion="happy" if ok_d else "sad", reply=msg_d, use_tts_cache=False)
            if low in ("переключи звук", "переключи аудио", "переключи наушники"):
                ok_a, msg_a = execute_pc_command("pc_audio_switch", "next")
                return QuickRouteResult(handled=True, emotion="wink" if ok_a else "sad", reply=msg_a)

        if is_module_enabled("dev_copilot"):
            if low in ("какие порты заняты", "покажи порты", "слушающие порты"):
                from modules.dev_copilot import list_listening_ports
                ok_p, msg_p = list_listening_ports("")
                return QuickRouteResult(handled=True, emotion="explain", reply=msg_p, use_tts_cache=False)
            m_tun = _RE_TUNNEL_START.match(low)
            if m_tun:
                from modules.dev_copilot import start_ssh_tunnel
                ok_t, msg_t, url_t = start_ssh_tunnel(m_tun.group(1), provider=m_tun.group(2) or "")
                return QuickRouteResult(
                    handled=True,
                    emotion="happy" if ok_t else "sad",
                    reply=msg_t,
                    use_tts_cache=False,
                    ui_action=f"copy_text:{url_t}" if url_t else None,
                )
            if low in ("останови туннель", "останови туннели", "закрой туннель"):
                from modules.dev_copilot import stop_ssh_tunnel
                ok_t, msg_t = stop_ssh_tunnel("all")
                return QuickRouteResult(handled=True, emotion="wink" if ok_t else "sad", reply=msg_t)
            if low in ("ревью кода из буфера", "сделай ревью кода из буфера", "проверь код из буфера"):
                return QuickRouteResult(handled=True, emotion="idea", reply="Читаю код из буфера обмена для ревью…", ui_action="review_clipboard")

        if is_module_enabled("proactive_brain"):
            if low in ("сделай брифинг", "брифинг", "утренний брифинг", "вечерний брифинг"):
                from modules.proactive_brain import build_briefing
                k_b = "morning" if "утрен" in low else ("evening" if "вечер" in low else "auto")
                ok_b, msg_b = build_briefing(kind=k_b)
                return QuickRouteResult(handled=True, emotion="explain", reply=msg_b, use_tts_cache=False)
            if low in ("что я делал сегодня", "итоги дня", "хронология дня"):
                from modules.proactive_brain import query_timeline
                ok_t, msg_t = query_timeline("today")
                return QuickRouteResult(handled=True, emotion="explain", reply=msg_t, use_tts_cache=False)
            if low in ("выгрузи итоги дня в обсидиан", "итоги дня в обсидиан"):
                from modules.proactive_brain import query_timeline
                ok_t, msg_t = query_timeline("obsidian")
                return QuickRouteResult(handled=True, emotion="happy" if ok_t else "sad", reply=msg_t, use_tts_cache=False)
            if low in ("список расписания", "моё расписание", "мое расписание", "список привычек"):
                from modules.proactive_brain import list_cron_jobs
                ok_c, msg_c = list_cron_jobs()
                return QuickRouteResult(handled=True, emotion="idea", reply=msg_c, use_tts_cache=False)

        if low in ("включи голосовой звонок", "режим разговора", "включи hands-free"):
            return QuickRouteResult(handled=True, emotion="happy", reply="Включаю Hands-Free голосовой режим!", ui_action="handsfree:start")
        if low in ("выключи голосовой звонок", "выключи hands-free", "стоп звонок"):
            return QuickRouteResult(handled=True, emotion="wink", reply="Выключаю Hands-Free голосовой режим.", ui_action="handsfree:stop")

        if is_module_enabled("screen_ocr_tools"):
            if low in ("скрин области", "выдели область", "сделай скрин области"):
                return QuickRouteResult(handled=True, emotion="idea", reply="Выдели нужную область экрана мышкой!", ui_action="region_capture:ask")
            if low in ("ocr области", "прочитай текст с области", "распознай область"):
                return QuickRouteResult(handled=True, emotion="search", reply="Выдели текст на экране — скопирую в буфер!", ui_action="region_capture:ocr")
            if low in ("переведи область", "переведи область экрана", "переведи экран"):
                return QuickRouteResult(handled=True, emotion="search", reply="Выдели текст на экране — сразу переведу!", ui_action="region_capture:translate")
            if low in ("переведи из буфера", "переведи буфер"):
                return QuickRouteResult(handled=True, emotion="wink", reply="Перевожу текст из буфера обмена…", ui_action="translate_clipboard")
            m_tr = _RE_TRANSLATE_DIRECT.match(text)
            if m_tr and len(m_tr.group(1).strip()) >= 3:
                from modules.screen_ocr_tools import quick_translate_text
                ok_tr, msg_tr = quick_translate_text(m_tr.group(1).strip())
                if ok_tr:
                    return QuickRouteResult(handled=True, emotion="idea", reply=msg_tr, use_tts_cache=False)

        if is_module_enabled("comm_hub"):
            if low in ("проверь календарь", "что в календаре", "ближайшие встречи"):
                from modules.comm_hub import check_upcoming_calendar
                ok_cal, msg_cal = check_upcoming_calendar(days=2)
                return QuickRouteResult(handled=True, emotion="idea" if ok_cal else "sad", reply=msg_cal, use_tts_cache=False)
            if low in ("проверь почту", "новые письма", "сводка почты"):
                from modules.comm_hub import check_imap_mail
                ok_m, msg_m = check_imap_mail(limit=6)
                return QuickRouteResult(handled=True, emotion="explain" if ok_m else "sad", reply=msg_m, use_tts_cache=False)

        # 10. Браузер и сайты (мгновенно без LLM)
        if is_module_enabled("browser_agent"):
            from modules.browser_agent import _POPULAR_SITES, _RE_DOMAIN, browser_tab_action, open_url_or_site, search_on_site
            tab_phrases = {
                "новая вкладка": "new",
                "открой новую вкладку": "new",
                "закрой вкладку": "close",
                "закрыть вкладку": "close",
                "верни вкладку": "reopen",
                "восстанови вкладку": "reopen",
                "следующая вкладка": "next",
                "предыдущая вкладка": "prev",
                "обнови страницу": "reload",
                "перезагрузи страницу": "reload",
                "назад в браузере": "back",
                "вперёд в браузере": "forward",
                "вперед в браузере": "forward",
                "история браузера": "history",
                "загрузки браузера": "downloads",
            }
            if low in tab_phrases:
                ok_tb, msg_tb = browser_tab_action(tab_phrases[low])
                return QuickRouteResult(handled=True, emotion="wink" if ok_tb else "sad", reply=msg_tb)

            m_ss = _RE_SITE_SEARCH.match(text)
            if m_ss:
                ok_ss, msg_ss = search_on_site(m_ss.group(1), m_ss.group(2))
                return QuickRouteResult(handled=True, emotion="search" if ok_ss else "sad", reply=msg_ss, use_tts_cache=False)

            m_os = _RE_OPEN_SITE.match(text)
            if m_os:
                cand = m_os.group(1).strip().strip("«»\"'")
                c_low = cand.lower()
                if c_low in _POPULAR_SITES or c_low.startswith(("http://", "https://")) or _RE_DOMAIN.match(cand) or text.lower().startswith(("открой сайт ", "зайди на ")):
                    ok_os, msg_os = open_url_or_site(cand)
                    return QuickRouteResult(handled=True, emotion="happy" if ok_os else "sad", reply=msg_os, use_tts_cache=False)

        if low in ("включи hud", "покажи hud", "включи джарвис hud"):
            return QuickRouteResult(handled=True, emotion="happy", reply="Включаю JARVIS HUD!", ui_action="hud:show")
        if low in ("выключи hud", "скрой hud", "выключи джарвис hud"):
            return QuickRouteResult(handled=True, emotion="wink", reply="Скрываю JARVIS HUD.", ui_action="hud:hide")

        return QuickRouteResult(handled=False)

    def _play_direct_source(self, src_raw: str, topic: str) -> QuickRouteResult:
        is_sc = any(k in src_raw for k in ("ск", "sc", "саунд", "soundcloud"))
        if is_sc:
            if not is_module_enabled("soundcloud"):
                return QuickRouteResult(handled=True, emotion="shy", reply="Модуль SoundCloud выключен в настройках.")
            # Если выбран Chromium-режим SC — отдаём в DeepSeekClient, чтобы проиграть во вкладке Chromium
            if getattr(self._sys, "sc_player", "auto") == "chromium":
                return QuickRouteResult(
                    handled=False,
                    llm_prompt=(
                        f"[СИСТЕМА: Пользователь хочет включить «{topic}» в SoundCloud (ск). "
                        f"Сразу выполни [SYS_CMD: sc_play | {topic}] — НЕ используй look_screen.]"
                    ),
                )
            ok, msg = self._sys.execute(f"sc_play | {topic}")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg, use_tts_cache=False)

        ok, msg = self._sys.execute(f"yt_play | {topic}")
        return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg, use_tts_cache=False)

    def _parse_music_source_reply(self, low: str, raw: str) -> QuickRouteResult | None:
        parts = raw.split(None, 1)
        first = parts[0].lower().rstrip(",.:")
        rest = parts[1].strip() if len(parts) > 1 else ""
        if any(k in first for k in ("ск", "sc", "саунд", "soundcloud", "ютуб", "youtube", "файл", "папк", "локаль")):
            return self._handle_music_with_source(first, rest)
        return None

    def _handle_music_with_source(self, src_raw: str, topic: str) -> QuickRouteResult:
        if any(k in src_raw for k in ("файл", "папк", "локаль")):
            ok, msg = self._sys.execute("music_play")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)

        is_sc = any(k in src_raw for k in ("ск", "sc", "саунд", "soundcloud"))
        cmd_tag = "sc_play" if is_sc else "yt_play"
        platform_name = "SoundCloud" if is_sc else "YouTube"

        if not topic:
            return QuickRouteResult(
                handled=False,
                llm_prompt=(
                    f"[СИСТЕМА: Пользователь хочет включить музыку в {platform_name} на твой вкус. "
                    f"Подбери 1–3 слова (жанр/артист/трек) и сразу вызови [SYS_CMD: {cmd_tag} | запрос].]"
                ),
            )

        return self._play_direct_source(src_raw, topic)
