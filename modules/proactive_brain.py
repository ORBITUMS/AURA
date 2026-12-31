"""[Модуль] Проактивный интеллект (JARVIS Daily) — AURA 5.9.1:
Объединяет 3 взаимосвязанных функции расписания и дня:
- п. 12: Утренний и вечерний брифинг (погода по городу через wttr.in, активные заметки, итоги дня).
- п. 14: Локальная хронология активности (Activity Timeline — 100% на ПК, запись активных окон/приложений по времени,
         ответ на «что я делал в 15:00?», экспорт итогов дня в Obsidian).
- п. 15: Cron-агент (повторяющиеся привычки и напоминания по дням недели и времени, напр. «по будням в 21:00 бэкап»)."""

from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
import urllib.parse
import urllib.request

from config import get_slot_file
from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "proactive_brain",
    "title": "Брифинг, Хронология дня и Cron-привычки",
    "description": "Утренний/вечерний брифинг (погода + дела), локальный трекер активности дня (с выгрузкой в Obsidian) и повторяющиеся напоминания.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Брифинг, Хронология дня и Cron",
    "guide_body": (
        "• Утренний/вечерний брифинг: скажи «сделай брифинг» (или включи авто-брифинг при первом запуске за день) — погода, незакрытые дела и сводка дня.\n"
        "• Хронология активности (100% локально на ПК): «что я делал сегодня?» / «что я делал в 15:00?» / «выгрузи итоги дня в обсидиан».\n"
        "• Cron-привычки: «каждый будний день в 21:00 напоминай про бэкап», «каждую пятницу в 18:00 отчёт», «список расписания», «удали расписание #1»."
    ),
    "prompt_hint": (
        "Модуль дня и расписания: [SYS_CMD: briefing | morning/evening], "
        "[SYS_CMD: timeline_query | today или ЧЧ:ММ или obsidian], "
        "[SYS_CMD: cron_add | расписание (daily/weekdays/mon..sun) | ЧЧ:ММ | текст], "
        "[SYS_CMD: cron_list], [SYS_CMD: cron_del | номер]."
    ),
    "settings": [
        {
            "key": "briefing_city",
            "label": "Город для прогноза погоды в брифинге",
            "type": "text",
            "default": "Minsk",
            "hint": "Например: Minsk, Moscow, Amsterdam (используется бесплатный wttr.in без ключей).",
        },
        {
            "key": "briefing_auto_morning",
            "label": "Автоматический утренний брифинг при первом запуске за день",
            "type": "bool",
            "default": False,
        },
        {
            "key": "timeline_enabled",
            "label": "Вести локальную хронологию активности (Activity Timeline)",
            "type": "bool",
            "default": True,
            "hint": "Хранится только на твоём ПК в activity_timeline.json.",
        },
    ],
}

_lock = threading.Lock()
_WEEKDAY_MAP: dict[str, list[int]] = {
    "daily": [0, 1, 2, 3, 4, 5, 6],
    "everyday": [0, 1, 2, 3, 4, 5, 6],
    "каждый день": [0, 1, 2, 3, 4, 5, 6],
    "ежедневно": [0, 1, 2, 3, 4, 5, 6],
    "weekdays": [0, 1, 2, 3, 4],
    "будни": [0, 1, 2, 3, 4],
    "по будням": [0, 1, 2, 3, 4],
    "weekends": [5, 6],
    "выходные": [5, 6],
    "по выходным": [5, 6],
    "mon": [0], "пн": [0], "понедельник": [0],
    "tue": [1], "вт": [1], "вторник": [1],
    "wed": [2], "ср": [2], "среда": [2], "среду": [2],
    "thu": [3], "чт": [3], "четверг": [3],
    "fri": [4], "пт": [4], "пятница": [4], "пятницу": [4],
    "sat": [5], "сб": [5], "суббота": [5], "субботу": [5],
    "sun": [6], "вс": [6], "воскресенье": [6],
}
_DAY_NAMES_RU = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


# ============================================================
# п. 12: Утренний и вечерний брифинг
# ============================================================

_WMO_CODES_RU: dict[int, str] = {
    0: "ясно",
    1: "малооблачно",
    2: "переменная облачность",
    3: "пасмурно",
    45: "туман",
    48: "изморозь",
    51: "слабая морось",
    53: "морось",
    55: "сильная морось",
    61: "небольшой дождь",
    63: "дождь",
    65: "сильный дождь",
    66: "ледяной дождь",
    67: "сильный ледяной дождь",
    71: "небольшой снег",
    73: "снег",
    75: "сильный снег",
    77: "снежная крупа",
    80: "кратковременный дождь",
    81: "ливень",
    82: "сильный ливень",
    85: "снегопад",
    86: "сильный снегопад",
    95: "гроза",
    96: "гроза с градом",
    99: "сильная гроза с градом",
}


def _fetch_weather_open_meteo(city: str) -> str:
    """Быстрый и стабильный прогноз погоды через Open-Meteo (без API-ключей, <0.5с)."""
    geo_q = urllib.parse.urlencode({"name": city, "count": 1, "language": "ru", "format": "json"})
    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?{geo_q}"
    req_g = urllib.request.Request(geo_url, headers={"User-Agent": "AURA/5.9"})
    with urllib.request.urlopen(req_g, timeout=6.0) as r:
        gdata = json.loads(r.read().decode("utf-8", errors="replace"))
    results = gdata.get("results") or []
    if not results:
        return ""
    loc = results[0]
    lat, lon = loc["latitude"], loc["longitude"]
    loc_name = str(loc.get("name") or city)

    wx_q = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min",
        "timezone": "auto",
        "forecast_days": 1,
    })
    wx_url = f"https://api.open-meteo.com/v1/forecast?{wx_q}"
    req_w = urllib.request.Request(wx_url, headers={"User-Agent": "AURA/5.9"})
    with urllib.request.urlopen(req_w, timeout=6.0) as r:
        wdata = json.loads(r.read().decode("utf-8", errors="replace"))

    cur = wdata.get("current") or {}
    daily = wdata.get("daily") or {}
    temp = cur.get("temperature_2m")
    feels = cur.get("apparent_temperature")
    code = int(cur.get("weather_code", 0) or 0)
    wind = cur.get("wind_speed_10m")
    if temp is None:
        return ""

    cond = _WMO_CODES_RU.get(code, "облачно")
    t_str = f"{temp:+.0f}°C" if temp != 0 else "0°C"
    parts = [f"{cond}, {t_str}"]
    if feels is not None:
        f_str = f"{feels:+.0f}°C" if feels != 0 else "0°C"
        parts.append(f"ощущается {f_str}")

    t_mins = daily.get("temperature_2m_min") or []
    t_maxs = daily.get("temperature_2m_max") or []
    if t_mins and t_maxs:
        parts.append(f"днём {t_mins[0]:+.0f}…{t_maxs[0]:+.0f}°C")
    if wind is not None:
        parts.append(f"ветер {wind:.0f} км/ч")
    return f"{loc_name}: " + ", ".join(parts)


def fetch_weather_short(city: str = "") -> str:
    """Получает сводку погоды: сначала быстрый Open-Meteo, при сбое — фоллбэк на wttr.in."""
    c = (city or str(load_settings().get("briefing_city") or "Minsk")).strip()
    if not c:
        return ""
    try:
        om = _fetch_weather_open_meteo(c)
        if om:
            return om
    except Exception as e:
        print(f"[Briefing] Open-Meteo недоступен ({c}): {e}")

    encoded = urllib.parse.quote(c)
    url = f"https://wttr.in/{encoded}?format=%C,+%t+(ощущается+%f),+ветер+%w&lang=ru"
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0 AURA"})
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            txt = resp.read().decode("utf-8", errors="ignore").strip()
            if txt and "unknown location" not in txt.lower() and len(txt) < 160:
                return f"{c}: {txt}"
    except Exception as e:
        print(f"[Briefing] wttr.in недоступен ({c}): {e}")
    return ""


def build_briefing(kind: str = "auto", unread_tg: list[tuple[str, int]] | None = None) -> tuple[bool, str]:
    """Собирает утренний или вечерний брифинг: погода, активные заметки, расписание, хронология, ТГ."""
    now = datetime.now()
    if kind not in ("morning", "evening"):
        kind = "evening" if now.hour >= 18 else "morning"

    title = "Утренний брифинг" if kind == "morning" else "Вечерний брифинг"
    lines = [f"=== {title} ({now.strftime('%d.%m.%Y, %H:%M')}) ==="]

    weather = fetch_weather_short()
    if weather:
        lines.append(f"• Погода — {weather}")
    else:
        city = str(load_settings().get("briefing_city") or "Minsk").strip()
        lines.append(f"• Погода ({city}) — не удалось загрузить (проверь интернет или город в Настройках).")

    # Активные заметки
    try:
        from modules.timers_notes import format_notes_block, has_active_notes

        if has_active_notes():
            lines.append("• Активные дела:\n" + format_notes_block(only_active=True))
        else:
            lines.append("• Активных незакрытых дел в заметках нет.")
    except Exception:
        pass

    # Расписание Cron на сегодня
    today_jobs = get_today_cron_summary()
    if today_jobs:
        lines.append("• Привычки / расписание на сегодня:\n" + today_jobs)

    # Непрочитанные в Telegram (если переданы)
    if unread_tg:
        tg_str = ", ".join(f"{name} ({cnt})" for name, cnt in unread_tg[:5])
        lines.append(f"• Непрочитанные в Telegram: {tg_str}")

    # Вечером добавляем итоги локальной хронологии активности
    if kind == "evening":
        _ok, tl = query_timeline("today")
        if tl:
            lines.append("• Итоги активности за сегодня:\n" + tl)

    return True, "\n\n".join(lines)


def check_auto_morning_briefing() -> tuple[str, str] | None:
    """Проверяет, нужно ли автоматически показать утренний брифинг при первом запуске за день."""
    if not is_module_enabled("proactive_brain"):
        return None
    s = load_settings()
    if not bool(s.get("briefing_auto_morning", False)):
        return None
    today = datetime.now().strftime("%Y-%m-%d")
    if str(s.get("briefing_last_auto_date") or "") == today:
        return None
    update_settings(briefing_last_auto_date=today)
    _ok, report = build_briefing(kind="morning")
    return "happy", report


def format_briefing_for_speech(report: str) -> str:
    """Делает короткую живую фразу для озвучки брифинга (погода + дела)."""
    spoken_parts: list[str] = ["Утренний брифинг!"]
    for ln in (report or "").splitlines():
        s = ln.strip().lstrip("•- ").strip()
        if s.startswith("Погода"):
            spoken_parts.append(s.replace("°C", " градусов").replace("км/ч", "километров в час") + ".")
        elif s.startswith("Активных незакрытых дел"):
            spoken_parts.append("Активных дел в заметках нет.")
        elif s.startswith("Активные дела"):
            spoken_parts.append("У тебя есть незакрытые дела, я показала их в окне.")
    return " ".join(spoken_parts)


# ============================================================
# п. 14: Локальная хронология активности (Activity Timeline)
# ============================================================

def _timeline_file() -> Path:
    return get_slot_file("activity_timeline.json")


def _load_timeline_data() -> dict[str, list[dict]]:
    fp = _timeline_file()
    if not fp.is_file():
        return {}
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_timeline_data(data: dict[str, list[dict]]) -> None:
    fp = _timeline_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    # Храним последние 14 дней, чтобы файл не разрастался
    keys = sorted(data.keys())[-14:]
    trimmed = {k: data[k] for k in keys}
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(fp)


class ActivityTimelineTracker:
    def __init__(self) -> None:
        self._last_title = ""
        self._last_ts = 0.0

    def record_sample(self, app_title: str, duration_sec: int = 60) -> None:
        """Фиксирует активное окно/приложение локально (вызывается из таймера раз в ~60 сек)."""
        if not is_module_enabled("proactive_brain"):
            return
        if not bool(load_settings().get("timeline_enabled", True)):
            return
        clean = " ".join((app_title or "").strip().split())[:120]
        if not clean:
            return

        now = datetime.now()
        day_key = now.strftime("%Y-%m-%d")
        hhmm = now.strftime("%H:%M")

        with _lock:
            data = _load_timeline_data()
            entries = data.setdefault(day_key, [])
            if entries and entries[-1].get("app") == clean:
                entries[-1]["end"] = hhmm
                entries[-1]["sec"] = int(entries[-1].get("sec", 0)) + max(10, int(duration_sec))
            else:
                entries.append({
                    "app": clean,
                    "start": hhmm,
                    "end": hhmm,
                    "sec": max(10, int(duration_sec)),
                })
            _save_timeline_data(data)
            self._last_title = clean
            self._last_ts = time.monotonic()


activity_timeline = ActivityTimelineTracker()


def query_timeline(arg: str = "today") -> tuple[bool, str]:
    """Отвечает на «что я делал сегодня?», «что я делал в 15:00?» или сохраняет итоги дня в Obsidian."""
    clean = (arg or "today").strip().lower()
    day_key = datetime.now().strftime("%Y-%m-%d")
    with _lock:
        data = _load_timeline_data()
        entries = list(data.get(day_key, []))

    if not entries:
        return True, "За сегодня пока нет записей в хронологии активности."

    # Запрос конкретного времени вида "15:00" или "15"
    m_time = re.search(r"\b(\d{1,2})(?::(\d{2}))?\b", clean)
    if m_time and clean not in ("today", "сегодня", "obsidian", "обсидиан"):
        hh = int(m_time.group(1))
        mm = int(m_time.group(2) or 0)
        target_min = hh * 60 + mm
        hits: list[str] = []
        for e in entries:
            try:
                sh, sm = map(int, str(e["start"]).split(":"))
                eh, em = map(int, str(e["end"]).split(":"))
                s_m, e_m = sh * 60 + sm, eh * 60 + em
                if (s_m - 25) <= target_min <= (e_m + 25):
                    mins = max(1, int(e.get("sec", 60)) // 60)
                    hits.append(f"• {e['start']}–{e['end']} ({mins} мин): {e['app']}")
            except Exception:
                continue
        if hits:
            return True, f"Около {hh:02d}:{mm:02d} ты занимался:\n" + "\n".join(hits[:8])
        return True, f"Около {hh:02d}:{mm:02d} записей активности не найдено."

    # Агрегация по приложениям за день
    totals: dict[str, int] = {}
    for e in entries:
        app = str(e.get("app") or "Неизвестно")
        totals[app] = totals.get(app, 0) + int(e.get("sec", 60))

    top_items = sorted(totals.items(), key=lambda x: x[1], reverse=True)[:10]
    summary_lines = []
    for app, sec in top_items:
        mins = max(1, sec // 60)
        if mins >= 60:
            summary_lines.append(f"• {app} — {mins // 60} ч {mins % 60} мин")
        else:
            summary_lines.append(f"• {app} — {mins} мин")

    report = "\n".join(summary_lines)

    if any(k in clean for k in ("obsidian", "обсидиан", "итоги")):
        try:
            from modules.obsidian_sync import append_or_create_note

            note_title = f"Итоги дня {day_key}"
            body = f"## Активность за {day_key}\n\n" + report
            ok_o, msg_o = append_or_create_note(note_title, body)
            if ok_o:
                return True, f"Выгрузила итоги дня в Obsidian («{note_title}»):\n{report}"
            return True, f"Итоги дня:\n{report}\n(Obsidian: {msg_o})"
        except Exception as e:
            return True, f"Итоги дня:\n{report}\n(Obsidian недоступен: {e})"

    return True, f"Хронология активности за сегодня ({day_key}):\n" + report


# ============================================================
# п. 15: Повторяющиеся привычки и расписание (Cron-агент)
# ============================================================

def _cron_file() -> Path:
    return get_slot_file("cron_jobs.json")


def _load_cron_jobs() -> list[dict]:
    fp = _cron_file()
    if not fp.is_file():
        return []
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_cron_jobs(jobs: list[dict]) -> None:
    fp = _cron_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(fp)


def _parse_days_spec(raw: str) -> list[int]:
    low = (raw or "daily").strip().lower()
    if low in _WEEKDAY_MAP:
        return list(_WEEKDAY_MAP[low])
    found: set[int] = set()
    for token in re.split(r"[,;\s]+", low):
        if token in _WEEKDAY_MAP:
            found.update(_WEEKDAY_MAP[token])
    return sorted(found) if found else [0, 1, 2, 3, 4, 5, 6]


def add_cron_job(schedule_spec: str, time_str: str, text: str) -> tuple[bool, str]:
    m_t = re.search(r"(\d{1,2})[:.](\d{2})", (time_str or "").strip())
    if not m_t:
        return False, "Укажи время в формате ЧЧ:ММ (например 21:00)."
    hh, mm = int(m_t.group(1)), int(m_t.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return False, f"Некорректное время: {hh:02d}:{mm:02d}."
    label = (text or "").strip()
    if not label:
        return False, "Укажи текст напоминания."

    days = _parse_days_spec(schedule_spec)
    hhmm = f"{hh:02d}:{mm:02d}"
    with _lock:
        jobs = _load_cron_jobs()
        jobs.append({
            "days": days,
            "time": hhmm,
            "text": label,
            "last_fired": "",
        })
        _save_cron_jobs(jobs)

    days_ru = "ежедневно" if len(days) == 7 else (
        "по будням" if days == [0, 1, 2, 3, 4] else ", ".join(_DAY_NAMES_RU[d] for d in days)
    )
    return True, f"Добавила в расписание ({days_ru} в {hhmm}): «{label}»!"


def list_cron_jobs() -> tuple[bool, str]:
    with _lock:
        jobs = _load_cron_jobs()
    if not jobs:
        return True, "В повторяющемся расписании пока пусто."
    lines = ["Твоё расписание и привычки:"]
    for idx, j in enumerate(jobs, start=1):
        days = j.get("days", [0, 1, 2, 3, 4, 5, 6])
        d_txt = "каждый день" if len(days) == 7 else (
            "будни" if days == [0, 1, 2, 3, 4] else ",".join(_DAY_NAMES_RU[d] for d in days if 0 <= d <= 6)
        )
        lines.append(f"#{idx}. [{d_txt} {j.get('time', '09:00')}] {j.get('text', '')}")
    return True, "\n".join(lines)


def delete_cron_job(raw_index: str) -> tuple[bool, str]:
    m = re.search(r"\d+", str(raw_index or ""))
    if not m:
        return False, "Укажи номер задачи из расписания (например #1)."
    idx = int(m.group()) - 1
    with _lock:
        jobs = _load_cron_jobs()
        if not (0 <= idx < len(jobs)):
            return False, f"Задачи #{idx + 1} нет в расписании."
        removed = jobs.pop(idx)
        _save_cron_jobs(jobs)
    return True, f"Удалила из расписания: «{removed.get('text', '')}»."


def get_today_cron_summary() -> str:
    today_wd = datetime.now().weekday()
    with _lock:
        jobs = _load_cron_jobs()
    items = [f"  • {j.get('time')} — {j.get('text')}" for j in jobs if today_wd in j.get("days", [])]
    return "\n".join(items)


def poll_due_cron_jobs() -> list[tuple[str, str]]:
    """Проверяет расписание раз в ~20–30 сек. Возвращает [(emotion, reminder_text)]."""
    if not is_module_enabled("proactive_brain"):
        return []
    now = datetime.now()
    today_wd = now.weekday()
    today_str = now.strftime("%Y-%m-%d")
    cur_hhmm = now.strftime("%H:%M")

    due: list[tuple[str, str]] = []
    with _lock:
        jobs = _load_cron_jobs()
        changed = False
        for j in jobs:
            if today_wd not in j.get("days", []):
                continue
            if str(j.get("time") or "") == cur_hhmm and str(j.get("last_fired") or "") != today_str:
                j["last_fired"] = today_str
                changed = True
                due.append(("wink", f"Напоминание по расписанию ({cur_hhmm}): {j.get('text', '')} ♡"))
        if changed:
            _save_cron_jobs(jobs)
    return due


def execute_proactive_command(action: str, arg: str = "") -> tuple[bool, str]:
    if not is_module_enabled("proactive_brain"):
        return False, "Модуль «Брифинг, Хронология дня и Cron-привычки» выключен в Настройках."

    act = (action or "").strip().lower()
    if act == "briefing":
        return build_briefing(kind=arg.strip().lower() or "auto")
    if act == "timeline_query":
        return query_timeline(arg or "today")
    if act == "cron_add":
        parts = [p.strip() for p in arg.split("|")]
        if len(parts) < 3:
            return False, "Формат: [SYS_CMD: cron_add | weekdays/daily/fri | 21:00 | текст]."
        return add_cron_job(parts[0], parts[1], parts[2])
    if act == "cron_list":
        return list_cron_jobs()
    if act == "cron_del":
        return delete_cron_job(arg)
    return False, f"Неизвестная команда proactive_brain: {action}"
