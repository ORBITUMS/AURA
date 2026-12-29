"""Локальный роутер быстрых команд AURA (Zero-Latency Command Router):
перехватывает типовые команды за ~0.05 сек без обращения к DeepSeek."""

from dataclasses import dataclass
import re

from core.module_manager import is_module_enabled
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
_RE_MUSIC_BARE = re.compile(r"^(?:включи|поставь|запусти)\s+музык\w*$", flags=re.IGNORECASE)
_RE_MUSIC_SRC = re.compile(
    r"^(?:включи|поставь|запусти)?\s*(?:музык\w*|трек\w*|песн\w*)?\s*(?:в|на|из|через)\s+"
    r"(ск|саундклауд\w*|soundcloud|ютуб\w*|youtube|файл\w*|папк\w*|локальн\w*)(?:\s+(.+))?$",
    flags=re.IGNORECASE,
)


@dataclass
class QuickRouteResult:
    handled: bool = False
    emotion: str = "happy"
    reply: str = ""
    use_tts_cache: bool = True
    # Если не None — перенаправляем подготовленный системный промпт в LLM (например, подбор трека по теме)
    llm_prompt: str | None = None


class QuickCommandRouter:
    """Мгновенный локальный роутер команд (0.05 сек без LLM)."""

    def __init__(self, sys_ctrl):
        self._sys = sys_ctrl
        self._awaiting_music_source = False

    def route(self, raw_text: str) -> QuickRouteResult:
        text = " ".join((raw_text or "").strip().split())
        if not text:
            return QuickRouteResult(handled=False)
        low = text.lower().rstrip("!.?")

        # -2. Мгновенное подтверждение «да / нет» для модуля файлов (текстом или голосом, без ИИ!)
        fm_ans = handle_confirmation_reply(text)
        if fm_ans is not None:
            ok_fm, msg_fm = fm_ans
            return QuickRouteResult(handled=True, emotion="happy" if ok_fm else "sad", reply=msg_fm, use_tts_cache=False)

        # -1. Мгновенное подтверждение «да / нет» для наблюдателя входящих Telegram (без ИИ!)
        tgw_ans = tg_watcher.handle_user_answer(text)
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

        # 0. Пользовательские сценарии (приоритет №1, мгновенно без ИИ)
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

        # 1. Если на прошлом шаге спросили «где включить музыку?»
        if self._awaiting_music_source:
            self._awaiting_music_source = False
            m_src = self._parse_music_source_reply(low, text)
            if m_src is not None:
                return m_src

        # 2. Базовые команды музыки без ИИ
        if _RE_MUSIC_BARE.match(low):
            self._awaiting_music_source = True
            return QuickRouteResult(
                handled=True,
                emotion="wink",
                reply="Где включить музыку — в SoundCloud (ск), на YouTube или из локальных файлов? Можешь сразу дописать тему!",
                use_tts_cache=True,
            )

        m_ms = _RE_MUSIC_SRC.match(text)
        if m_ms:
            src_raw = m_ms.group(1).lower()
            topic = (m_ms.group(2) or "").strip()
            return self._handle_music_with_source(src_raw, topic)

        # 3. Управление плеером (пауза / дальше / назад / стоп)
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

        # 7. Закрытие окон/программ (не перехватываем музыку/звук/программу)
        if is_module_enabled("window_control"):
            m_c = _RE_CLOSE_WIN.match(text)
            if m_c:
                target = m_c.group(1).strip()
                t_low = target.lower()
                if not any(w in t_low for w in ("музык", "звук", "себя", "ауру", "режим", "таймер", "пк", "комп")):
                    ok, msg = close_window_or_app(target)
                    if ok:
                        return QuickRouteResult(handled=True, emotion="wink", reply=msg)

        return QuickRouteResult(handled=False)

    def _parse_music_source_reply(self, low: str, raw: str) -> QuickRouteResult | None:
        parts = raw.split(None, 1)
        first = parts[0].lower().rstrip(",.:")
        rest = parts[1].strip() if len(parts) > 1 else ""
        if any(k in first for k in ("ск", "саунд", "soundcloud", "ютуб", "youtube", "файл", "папк", "локаль")):
            return self._handle_music_with_source(first, rest)
        return None

    def _handle_music_with_source(self, src_raw: str, topic: str) -> QuickRouteResult:
        if any(k in src_raw for k in ("файл", "папк", "локаль")):
            ok, msg = self._sys.execute("music_play")
            return QuickRouteResult(handled=True, emotion="happy" if ok else "sad", reply=msg)

        is_sc = any(k in src_raw for k in ("ск", "саунд", "soundcloud"))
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

        # Если указана тема (например «фонк») — передаём короткую подсказку в LLM, чтобы она подобрала название и команду
        return QuickRouteResult(
            handled=False,
            llm_prompt=(
                f"[СИСТЕМА: Пользователь хочет включить музыку/видео в {platform_name} на тему «{topic}». "
                f"Подбери подходящий короткий запрос (1–3 слова) и сразу выполни [SYS_CMD: {cmd_tag} | запрос].]"
            ),
        )
