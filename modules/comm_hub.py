"""[Модуль] Календарь (ICS), Почта (IMAP) и Умный автоответчик Telegram по контактам — AURA 5.9.1:
Объединяет коммуникационные функции:
- п. 24: Чтение ближайших событий из локального .ics файла или приватной ICS-ссылки (Google/Yandex/Apple Calendar)
         + напоминание за 10 минут до события + быстрая сводка непрочитанных писем по IMAP (SSL).
- п. 25: Умный автоответчик Telegram с правилами и стилями по контактам
         (например: «Даше — дружелюбно и с шутками», «Преподу — строго вежливо: сейчас занят, передам»)."""

from datetime import datetime, timedelta
import email
from email.header import decode_header
import imaplib
import json
from pathlib import Path
import re
import threading
import urllib.request

from config import get_slot_file
from core.module_manager import is_module_enabled
from core.settings import load_settings

MODULE_META = {
    "id": "comm_hub",
    "title": "Календарь, Почта (IMAP) и Правила ТГ",
    "description": "Ближайшие встречи из календаря (.ics / ссылка), напоминания за 10 мин, сводка писем IMAP и стили автоответа в Telegram по контактам.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Календарь, Почта и Правила контактов ТГ",
    "guide_body": (
        "• Календарь: укажи путь к .ics файлу или секретную ICS-ссылку календаря в Настройках — спроси «что у меня в календаре?» "
        "и Аура покажет ближайшие встречи (а также напомнит за 10 минут до созвона).\n"
        "• Почта (IMAP): укажи IMAP-сервер (например imap.gmail.com), логин и пароль приложения — спроси «проверь почту» для быстрой сводки важных писем.\n"
        "• Стили по контактам в Telegram: скажи «для контакта Даша стиль: шутки и гифки» или «для контакта Препод стиль: вежливо, он сейчас занят» — "
        "в режиме общения в Telegram Аура сама переключится на нужную манеру."
    ),
    "prompt_hint": (
        "Календарь, почта и правила ТГ: [SYS_CMD: calendar_check | 1..7], "
        "[SYS_CMD: mail_check | кол-во], "
        "[SYS_CMD: tg_rule_set | имя_контакта | стиль_или_инструкция], "
        "[SYS_CMD: tg_rule_list]."
    ),
    "settings": [
        {
            "key": "cal_ics_source",
            "label": "Календарь (.ics путь или https:// ссылка)",
            "type": "text",
            "default": "",
            "hint": "Локальный файл calendar.ics или приватная ICS-ссылка Google/Yandex Calendar.",
        },
        {
            "key": "imap_host",
            "label": "IMAP сервер почты (SSL, порт 993)",
            "type": "text",
            "default": "imap.gmail.com",
        },
        {
            "key": "imap_user",
            "label": "Email / логин почты",
            "type": "text",
            "default": "",
        },
        {
            "key": "imap_password",
            "label": "Пароль приложения IMAP",
            "type": "text",
            "default": "",
            "hint": "Используй именно App Password (пароль приложения), не основной пароль.",
        },
    ],
}

_lock = threading.Lock()
_notified_events: set[str] = set()


# ============================================================
# п. 24А: Календарь (ICS парсер — zero-dependency)
# ============================================================

def _parse_ics_datetime(raw: str) -> datetime | None:
    val = (raw or "").strip()
    if not val:
        return None
    # Убираем суффикс Z (UTC) -> приводим к локальному времени упрощённо
    is_utc = val.endswith("Z")
    clean = val.rstrip("Z")
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M", "%Y%m%d"):
        try:
            dt = datetime.strptime(clean, fmt)
            if is_utc:
                offset = datetime.now() - datetime.utcnow()
                dt = dt + offset
            return dt
        except ValueError:
            continue
    return None


def parse_ics_events(ics_text: str) -> list[dict]:
    """Разбирает VEVENT блоки из ICS-текста."""
    # Склеиваем переносы строк RFC 5545 (CRLF + пробел/таб)
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text or "")
    events: list[dict] = []
    in_event = False
    cur: dict[str, str] = {}

    for line in unfolded.splitlines():
        st = line.strip()
        if st == "BEGIN:VEVENT":
            in_event = True
            cur = {}
            continue
        if st == "END:VEVENT":
            in_event = False
            dt_start = _parse_ics_datetime(cur.get("DTSTART", ""))
            summary = cur.get("SUMMARY", "").strip()
            if dt_start and summary:
                events.append({
                    "uid": cur.get("UID") or f"{dt_start.isoformat()}:{summary}",
                    "start": dt_start,
                    "summary": summary.replace(r"\,", ",").replace(r"\n", " "),
                    "location": cur.get("LOCATION", "").strip(),
                })
            continue
        if in_event and ":" in st:
            key_part, val_part = st.split(":", 1)
            key = key_part.split(";", 1)[0].upper()
            cur[key] = val_part.strip()

    events.sort(key=lambda e: e["start"])
    return events


def _load_ics_text() -> tuple[bool, str]:
    src = str(load_settings().get("cal_ics_source") or "").strip()
    if not src:
        return False, "Не указан источник календаря (.ics путь или ссылка) в Настройках → Календарь и Почта."
    if src.startswith(("http://", "https://")):
        req = urllib.request.Request(src, headers={"User-Agent": "AURA-Calendar/5.9.1"})
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                return True, resp.read().decode("utf-8", errors="ignore")
        except Exception as e:
            return False, f"Не удалось загрузить ICS-календарь: {e}"
    p = Path(src).expanduser()
    if not p.is_file():
        return False, f"Файл календаря не найден: {p}"
    try:
        return True, p.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        return False, f"Ошибка чтения файла календаря: {e}"


def check_upcoming_calendar(days: int = 2) -> tuple[bool, str]:
    if not is_module_enabled("comm_hub"):
        return False, "Модуль «Календарь, Почта и Правила ТГ» выключен."
    ok, raw = _load_ics_text()
    if not ok:
        return False, raw
    events = parse_ics_events(raw)
    now = datetime.now()
    horizon = now + timedelta(days=max(1, min(30, int(days))))
    upcoming = [e for e in events if (now - timedelta(minutes=15)) <= e["start"] <= horizon]
    if not upcoming:
        return True, f"В ближайшие {days} дн. событий в календаре нет!"

    lines = [f"Ближайшие события в календаре ({len(upcoming)}):"]
    for e in upcoming[:12]:
        dt_s = e["start"].strftime("%d.%m %H:%M")
        loc = f" ({e['location']})" if e.get("location") else ""
        lines.append(f"• {dt_s} — {e['summary']}{loc}")
    return True, "\n".join(lines)


def poll_calendar_reminders(remind_before_min: int = 10) -> list[tuple[str, str]]:
    """Проверяет, не начинается ли встреча через ~10 минут. Возвращает [(emotion, phrase)]."""
    if not is_module_enabled("comm_hub"):
        return []
    src = str(load_settings().get("cal_ics_source") or "").strip()
    if not src or src.startswith(("http://", "https://")):
        # Чтобы не дёргать удалённый URL каждые 20 сек, автонапоминания по умолчанию для локальных .ics
        return []
    ok, raw = _load_ics_text()
    if not ok:
        return []
    now = datetime.now()
    due: list[tuple[str, str]] = []
    for e in parse_ics_events(raw):
        delta_min = (e["start"] - now).total_seconds() / 60.0
        uid = e["uid"]
        if 0.0 <= delta_min <= remind_before_min and uid not in _notified_events:
            _notified_events.add(uid)
            due.append(("surprised", f"Напоминаю: через {max(1, int(round(delta_min)))} мин начнётся «{e['summary']}»!"))
    return due


# ============================================================
# п. 24Б: Почта (IMAP SSL)
# ============================================================

def _decode_mime_header(raw_val: str) -> str:
    if not raw_val:
        return ""
    parts = []
    for chunk, enc in decode_header(raw_val):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def check_imap_mail(limit: int = 6) -> tuple[bool, str]:
    if not is_module_enabled("comm_hub"):
        return False, "Модуль «Календарь, Почта и Правила ТГ» выключен."
    s = load_settings()
    host = str(s.get("imap_host") or "").strip()
    user = str(s.get("imap_user") or "").strip()
    pwd = str(s.get("imap_password") or "").strip()
    if not (host and user and pwd):
        return False, "Заполни IMAP-сервер, логин и пароль приложения в Настройках → Календарь, Почта и Правила ТГ."

    lim = max(1, min(15, int(limit)))
    try:
        mail = imaplib.IMAP4_SSL(host, 993, timeout=12)
        mail.login(user, pwd)
        mail.select("INBOX", readonly=True)
        status, data = mail.search(None, "UNSEEN")
        ids = data[0].split() if status == "OK" and data and data[0] else []
        if not ids:
            mail.logout()
            return True, "В почте нет новых непрочитанных писем!"

        recent_ids = ids[-lim:]
        lines = [f"Непрочитанные письма ({len(ids)} всего, показываю последние {len(recent_ids)}):"]
        for mid in reversed(recent_ids):
            st_f, msg_data = mail.fetch(mid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if st_f != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            frm = _decode_mime_header(msg.get("From", ""))[:48]
            subj = _decode_mime_header(msg.get("Subject", "")) or "(без темы)"
            lines.append(f"• {frm}: «{subj[:90]}»")
        mail.logout()
        return True, "\n".join(lines)
    except Exception as e:
        return False, f"Ошибка подключения к почте ({host}): {e}"


# ============================================================
# п. 25: Умный автоответчик Telegram по контактам
# ============================================================

def _rules_file() -> Path:
    return get_slot_file("tg_contact_rules.json")


def load_tg_contact_rules() -> dict[str, str]:
    fp = _rules_file()
    if not fp.is_file():
        return {}
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except Exception:
        return {}


def set_tg_contact_rule(contact_name: str, style_instruction: str) -> tuple[bool, str]:
    name = (contact_name or "").strip().strip("\"'«»")
    rule = (style_instruction or "").strip()
    if not name:
        return False, "Укажи имя контакта в Telegram."
    with _lock:
        rules = load_tg_contact_rules()
        if rule.lower() in ("", "del", "delete", "удали", "удалить", "сброс"):
            rules.pop(name, None)
            msg = f"Удалила персональный стиль общения для «{name}»."
        else:
            rules[name] = rule
            msg = f"Сохранила стиль автоответа для «{name}»: {rule}"
        fp = _rules_file()
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    return True, msg


def list_tg_contact_rules() -> tuple[bool, str]:
    rules = load_tg_contact_rules()
    if not rules:
        return True, "Персональные стили для контактов Telegram пока не заданы."
    lines = ["Стили общения по контактам Telegram:"]
    for k, v in rules.items():
        lines.append(f"• {k}: {v}")
    return True, "\n".join(lines)


def get_tg_contact_style_hint(chat_name: str) -> str:
    """Возвращает инструкцию стиля для конкретного чата Telegram (или пустую строку)."""
    if not is_module_enabled("comm_hub") or not chat_name:
        return ""
    low = chat_name.strip().lower()
    for k, v in load_tg_contact_rules().items():
        if k.strip().lower() in low or low in k.strip().lower():
            return f"[ПЕРСОНАЛЬНОЕ ПРАВИЛО ДЛЯ КОНТАКТА «{k}»]: {v}"
    return ""


def execute_comm_command(action: str, arg: str = "") -> tuple[bool, str]:
    act = (action or "").strip().lower()
    if act == "calendar_check":
        days = int(arg) if arg.strip().isdigit() else 2
        return check_upcoming_calendar(days=days)
    if act == "mail_check":
        lim = int(arg) if arg.strip().isdigit() else 6
        return check_imap_mail(limit=lim)
    if act == "tg_rule_set":
        parts = [p.strip() for p in arg.split("|", 1)]
        if len(parts) < 2:
            return False, "Формат: [SYS_CMD: tg_rule_set | ИмяКонтакта | стиль общения]."
        return set_tg_contact_rule(parts[0], parts[1])
    if act == "tg_rule_list":
        return list_tg_contact_rules()
    return False, f"Неизвестная команда comm_hub: {action}"
