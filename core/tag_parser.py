"""Единый парсер всех тегов и сносок AURA 6.0.

Вынесен из core/deepseek_client.py для:
- устранения дублирования regex-логики между основным чатом и Telegram Web;
- покрытия каждого тега автотестами (tests/test_tags_and_router.py);
- подготовки единого структурированного вывода ParsedReply для core/command_executor.py.
"""

from dataclasses import dataclass, field
import re

from config import VALID_EMOTIONS

PLACEHOLDER_CHATS: set[str] = {
    "название чата",
    "имя чата",
    "имячата",
    "чат",
    "другой чат",
    "название чата или имя",
}

RE_EMOTION = re.compile(r"^\s*\[?([A-Za-z]+)\]\s*(.*)", flags=re.DOTALL)
RE_TG_SEND = re.compile(r"\[TG_SEND:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_SEND_RAW = re.compile(r"\[TG_SEND_RAW:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_SAY = re.compile(r"\[TG_SAY:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_SAY_RAW = re.compile(r"\[TG_SAY_RAW:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_FILE_FIND = re.compile(r"\[FILE_FIND:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_FILE_READ = re.compile(r"\[FILE_READ:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_FILE_REPLACE = re.compile(
    r"\[FILE_REPLACE:\s*([^|\]]+?)\s*\|\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_FILE_MOVE = re.compile(r"\[FILE_MOVE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_DIR_CREATE = re.compile(r"\[DIR_CREATE:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_FILE_WRITE = re.compile(r"\[FILE_WRITE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_SELF_MOD_REQ = re.compile(r"\[SELF_MOD_REQUEST:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_OBS_ADD = re.compile(r"\[OBS_ADD:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_OBS_READ = re.compile(r"\[OBS_READ:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_OBS_OPEN = re.compile(r"\[OBS_OPEN:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_TG_VOICE = re.compile(r"\[TG_VOICE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_VOICE_SAY = re.compile(r"\[TG_VOICE_SAY:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_FILE = re.compile(r"\[TG_FILE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_SCREEN = re.compile(r"\[TG_SCREEN:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_SCREEN_SAY = re.compile(r"\[TG_SCREEN_SAY(?::[^\]]*)?\]", flags=re.IGNORECASE)
RE_SLASH_SCREEN_CMD = re.compile(r"^//(?:скрин|screen)(2)?(?:\s+.*)?$", flags=re.IGNORECASE)
RE_TG_FILE_FIND = re.compile(r"\[TG_FILE_FIND:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_TG_HISTORY = re.compile(
    r"\[TG_HISTORY:\s*([^|\]]+?)(?:\s*\|\s*([^|\]]+?))?(?:\s*\|\s*([^\]]+?))?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_TG_INLINE = re.compile(r"\[TG_INLINE:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_TG_CHAT_START = re.compile(
    r"\[TG_CHAT_START:\s*([^|\]]+?)(?:\s*\|\s*(\d+)[^\]]*)?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_TG_CHAT_STOP = re.compile(r"\[TG_CHAT_STOP(?::[^\]]*)?\]", flags=re.IGNORECASE)
RE_TG_READ = re.compile(
    r"\[TG_READ:\s*([^|\]]+?)(?:\s*\|\s*(\d+)[^\]]*)?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_TG_MORE = re.compile(r"\[TG_MORE:\s*(\d+)\s*\]", flags=re.IGNORECASE)
RE_MEM_ADD = re.compile(r"\[MEM_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_MEM_GLOBAL_ADD = re.compile(r"\[MEM_GLOBAL_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_MEM_GLOBAL_DEL = re.compile(r"\[MEM_GLOBAL_DEL:\s*(?:G?#)?(\d+)\s*\]", flags=re.IGNORECASE)
RE_MEM_EDIT = re.compile(r"\[MEM_EDIT:\s*#?(\d+)\s*\|\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_MEM_DEL = re.compile(r"\[MEM_DEL:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
RE_SET_OPT = re.compile(r"\[SET_OPT:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_TIMER_SET = re.compile(r"\[TIMER_SET:\s*([^|\]]+?)(?:\s*\|\s*([^\]]+?))?\s*\]", flags=re.IGNORECASE)
RE_NOTE_ADD = re.compile(r"\[NOTE_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_NOTE_DONE = re.compile(r"\[NOTE_DONE:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
RE_NOTE_DEL = re.compile(r"\[NOTE_DEL:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
RE_NOTE_LIST = re.compile(r"\[NOTE_LIST(?::[^\]]*)?\]", flags=re.IGNORECASE)
RE_SYS_CMD = re.compile(r"\[SYS_CMD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
RE_PLAN_START = re.compile(r"\[PLAN_START:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
RE_PLAN_DONE = re.compile(
    r"\[PLAN_DONE:\s*#?(\d+)(?:\s*\|\s*([^\]]+?))?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_TOOL_CREATE = re.compile(
    r"\[TOOL_CREATE:\s*([^|\]]+?)\s*\|\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
RE_CLEAN_TAGS = re.compile(
    r"\[(?:TG_[A-Z_]+|SYS_CMD|MEM_(?:ADD|EDIT|DEL|GLOBAL_ADD|GLOBAL_DEL)|SET_OPT|TIMER_SET|"
    r"NOTE_(?:ADD|DONE|DEL|LIST)|FILE_(?:FIND|READ|REPLACE|MOVE|WRITE)|DIR_CREATE|"
    r"SELF_MOD_REQUEST|OBS_(?:ADD|READ|OPEN)|PLAN_(?:START|DONE)|TOOL_CREATE)(?::[^\]]*)?\]",
    flags=re.IGNORECASE,
)
RE_SKIP = re.compile(r"^\s*\[?SKIP\]?\s*$", flags=re.IGNORECASE)
RE_SILENT = re.compile(r"\[SILENT\]", flags=re.IGNORECASE)
RE_ANY_EMOTION = re.compile(
    r"\[(?:NEUTRAL|HAPPY|SHY|ANGRY|LOVE|SAD|SURPRISED|WINK|EXPLAIN|IDEA|NEKO|SEARCH|SLEEPY|SMUG)\]\s*",
    flags=re.IGNORECASE,
)
RE_QUOTED = re.compile(r"[«\"]([^»\"]+)[»\"]")

# Очистка мусорных сносок DeepSeek (цепочки из 2+ сносок вида " -1-2-4" или "\n-\n1\n-\n2";
# нормальные дефисы с цифрами вроде "Н-1" или "20-20-20" не трогает)
RE_CITATIONS_BLOCK = re.compile(
    r"(?:(?<=[\s.!?…])(?:-\s*\n?\s*\d{1,3}){2,}\s*-?|(?<=[.!?…])\s*-\s*\n\s*\d{1,3}(?:\s*\n?\s*-\s*\n?\s*\d{1,3})*\s*-?)"
)
RE_CITATIONS_LINES = re.compile(r"(?:\n\s*-\s*\n\s*\d{1,3}\s*)+(?:\n\s*-\s*)?(?=\n|$)")
RE_PROMISE_CHECK = re.compile(
    r"\b(?:сейчас|щас|секунду|минутку)\s+(?:гляну|уточню|проверю|посмотрю|поищу|перепроверю)\b",
    flags=re.IGNORECASE,
)
RE_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([.,!?;:])")
RE_MULTI_BLANK = re.compile(r"\n{3,}")


@dataclass
class ParsedReply:
    """Структурированный разбор ответа LLM для единого CommandExecutor."""

    raw_text: str = ""
    emotion: str = "neutral"
    clean_text: str = ""
    is_silent: bool = False
    is_skip: bool = False

    # Память
    mem_adds: list[str] = field(default_factory=list)
    mem_edits: list[tuple[int, str]] = field(default_factory=list)
    mem_dels: list[int] = field(default_factory=list)
    mem_global_adds: list[str] = field(default_factory=list)
    mem_global_dels: list[int] = field(default_factory=list)

    # Настройки, таймеры и заметки
    set_opts: list[tuple[str, str]] = field(default_factory=list)
    timers: list[tuple[str, str]] = field(default_factory=list)
    note_adds: list[str] = field(default_factory=list)
    note_dones: list[int] = field(default_factory=list)
    note_dels: list[int] = field(default_factory=list)
    wants_note_list: bool = False

    # Системные команды и планировщик
    sys_cmds: list[str] = field(default_factory=list)
    plan_starts: list[str] = field(default_factory=list)
    plan_dones: list[tuple[int, str]] = field(default_factory=list)
    tool_creates: list[tuple[str, str, str]] = field(default_factory=list)

    # Telegram
    tg_chat_start: tuple[str, int | None] | None = None
    tg_history: tuple[str, int, str] | None = None
    tg_read: tuple[str, int] | None = None
    tg_more: int | None = None
    tg_sends: list[tuple[str, str, bool]] = field(default_factory=list)  # (chat, msg, is_raw)
    tg_says: list[str] = field(default_factory=list)
    tg_says_raw: list[str] = field(default_factory=list)
    tg_inlines: list[str] = field(default_factory=list)
    tg_voice: tuple[str, str] | None = None
    tg_voice_says: list[str] = field(default_factory=list)
    tg_file_find: str | None = None
    tg_files: list[tuple[str, str]] = field(default_factory=list)
    tg_screen_targets: list[str] = field(default_factory=list)
    tg_screen_say: bool = False

    # Файлы и самомодули
    file_read: str | None = None
    file_find: str | None = None
    file_replaces: list[tuple[str, str, str]] = field(default_factory=list)
    file_moves: list[tuple[str, str]] = field(default_factory=list)
    dir_creates: list[str] = field(default_factory=list)
    file_writes: list[tuple[str, str]] = field(default_factory=list)
    self_mod_request: str | None = None

    # Obsidian
    obs_adds: list[tuple[str, str]] = field(default_factory=list)
    obs_opens: list[str] = field(default_factory=list)
    obs_read: str | None = None


def clean_deepseek_citations(text: str) -> str:
    """Убирает мусорные сноски DeepSeek (вида .-\n1\n-\n2\n-\n4) и лишние пробелы перед знаками."""
    if not text:
        return ""
    out = RE_CITATIONS_BLOCK.sub("", text)
    out = RE_CITATIONS_LINES.sub("", out)
    out = re.sub(r"([.!?…])\s*-\s*(?=\n|$)", r"\1", out)
    out = RE_SPACE_BEFORE_PUNCT.sub(r"\1", out)
    out = RE_MULTI_BLANK.sub("\n\n", out)
    return out.strip()


def is_slash_screen_msg(msg: str) -> bool:
    raw = (msg or "").strip()
    body = raw.split(":", 1)[1].strip() if ":" in raw else raw
    return bool(RE_SLASH_SCREEN_CMD.match(body))


def is_skip_reply(text: str) -> bool:
    return bool(RE_SKIP.match(text or ""))


def has_promise_check(text: str) -> bool:
    return bool(RE_PROMISE_CHECK.search(text or ""))


def strip_all_tags(text: str) -> str:
    cleaned = RE_CLEAN_TAGS.sub("", text or "")
    cleaned = RE_SILENT.sub("", cleaned)
    cleaned = RE_ANY_EMOTION.sub("", cleaned)
    return clean_deepseek_citations(cleaned)


def parse_emotion(raw_text: str) -> tuple[str, str]:
    cleaned_raw = clean_deepseek_citations(raw_text)
    match = RE_EMOTION.match(cleaned_raw)
    if match:
        tag = match.group(1).lower()
        clean_text = RE_ANY_EMOTION.sub("", match.group(2)).strip()
        if tag in VALID_EMOTIONS:
            return tag, clean_text
    body = RE_ANY_EMOTION.sub("", cleaned_raw).strip()
    if "❤" in body or "<3" in body:
        return "love", body
    return "neutral", body


def extract_tg_command(text: str) -> tuple[str, tuple[str, str] | None]:
    match = RE_TG_SEND.search(text)
    if not match:
        return text, None
    chat_name = match.group(1).strip().strip("«»\"'")
    msg_text = match.group(2).strip()
    clean = (text[: match.start()] + text[match.end() :]).strip()
    if chat_name.lower() in PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, msg_text)


def extract_tg_commands_all(text: str, max_items: int = 25) -> tuple[str, list[tuple[str, str, bool]]]:
    """Извлекает ВСЕ [TG_SEND: чат | текст] (raw=False) и [TG_SEND_RAW: чат | текст] (raw=True) в порядке появления."""
    found: list[tuple[int, str, str, bool]] = []
    for m in RE_TG_SEND.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        msg = m.group(2).strip()
        if ch.lower() not in PLACEHOLDER_CHATS and msg:
            found.append((m.start(), ch, msg, False))
    for m in RE_TG_SEND_RAW.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        msg = m.group(2).strip()
        if ch.lower() not in PLACEHOLDER_CHATS and msg:
            found.append((m.start(), ch, msg, True))
    found.sort(key=lambda x: x[0])
    clean = RE_TG_SEND_RAW.sub("", RE_TG_SEND.sub("", text)).strip()
    return clean, [(ch, msg, is_raw) for _, ch, msg, is_raw in found[:max_items]]


def extract_tg_say_raw(text: str) -> tuple[str, list[str]]:
    says = [m.strip() for m in RE_TG_SAY_RAW.findall(text) if m.strip()]
    clean = RE_TG_SAY_RAW.sub("", text).strip()
    return clean, says


def extract_tg_say(text: str) -> tuple[str, list[str]]:
    says = [m.strip() for m in RE_TG_SAY.findall(text) if m.strip()]
    clean = RE_TG_SAY.sub("", text).strip()
    return clean, says


def extract_tg_voice(text: str) -> tuple[str, tuple[str, str] | None]:
    m = RE_TG_VOICE.search(text)
    if not m:
        return text, None
    chat_name = m.group(1).strip().strip("«»\"'")
    voice_text = m.group(2).strip()
    clean = (text[: m.start()] + text[m.end() :]).strip()
    if chat_name.lower() in PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, voice_text)


def extract_tg_voice_say(text: str) -> tuple[str, list[str]]:
    items = [m.strip() for m in RE_TG_VOICE_SAY.findall(text) if m.strip()]
    clean = RE_TG_VOICE_SAY.sub("", text).strip()
    return clean, items


def extract_tg_file(text: str) -> tuple[str, tuple[str, str] | None]:
    m = RE_TG_FILE.search(text)
    if not m:
        return text, None
    chat_name = m.group(1).strip().strip("«»\"'")
    file_query = m.group(2).strip().strip("«»\"'")
    clean = (text[: m.start()] + text[m.end() :]).strip()
    if chat_name.lower() in PLACEHOLDER_CHATS or not file_query:
        return clean, None
    return clean, (chat_name, file_query)


def extract_tg_files_all(text: str, max_items: int = 10) -> tuple[str, list[tuple[str, str]]]:
    """Извлекает ВСЕ [TG_FILE: чат | файл] из ответа в порядке появления."""
    items: list[tuple[str, str]] = []
    for m in RE_TG_FILE.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        fq = m.group(2).strip().strip("«»\"'")
        if ch.lower() not in PLACEHOLDER_CHATS and fq:
            items.append((ch, fq))
    clean = RE_TG_FILE.sub("", text).strip()
    return clean, items[:max_items]


def extract_tg_file_find(text: str) -> tuple[str, str | None]:
    m = RE_TG_FILE_FIND.search(text)
    if not m:
        return text, None
    query = m.group(1).strip().strip("«»\"'")
    clean = (text[: m.start()] + text[m.end() :]).strip()
    return clean, (query or None)


def extract_tg_history(text: str) -> tuple[str, tuple[str, int, str] | None]:
    m = RE_TG_HISTORY.search(text)
    if not m:
        return text, None
    chat_name = m.group(1).strip().strip("«»\"'")
    raw_lim = (m.group(2) or "all").strip().lower()
    task = (m.group(3) or "").strip()
    if raw_lim in ("all", "все", "всё", "0", ""):
        limit = 0
    elif raw_lim.isdigit():
        limit = int(raw_lim)
    else:
        limit = 0
        if not task:
            task = raw_lim
    clean = (text[: m.start()] + text[m.end() :]).strip()
    if chat_name.lower() in PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, limit, task)


def extract_tg_inline(text: str) -> tuple[str, list[str]]:
    inlines = [m.strip() for m in RE_TG_INLINE.findall(text) if m.strip()]
    clean = RE_TG_INLINE.sub("", text).strip()
    return clean, inlines


def extract_tg_chat_start(text: str) -> tuple[str, tuple[str, int | None] | None]:
    match = RE_TG_CHAT_START.search(text)
    if not match:
        return text, None
    mins_raw = match.group(2)
    minutes = max(2, min(30, int(mins_raw))) if mins_raw else None
    chat_name = match.group(1).strip().strip("«»\"'")
    clean = (text[: match.start()] + text[match.end() :]).strip()
    return clean, (chat_name, minutes)


def extract_tg_read(text: str) -> tuple[str, tuple[str, int] | None]:
    match = RE_TG_READ.search(text)
    if not match:
        return text, None
    count_raw = match.group(2)
    limit = max(1, min(2500, int(count_raw))) if count_raw else 10
    chat_name = match.group(1).strip().strip("«»\"'")
    clean = (text[: match.start()] + text[match.end() :]).strip()
    if chat_name.lower() in PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, limit)


def extract_tg_more(text: str) -> tuple[str, int | None]:
    m = RE_TG_MORE.search(text)
    if not m:
        return text, None
    limit = max(1, min(500, int(m.group(1))))
    clean = (text[: m.start()] + text[m.end() :]).strip()
    return clean, limit


def extract_tg_screen(text: str) -> tuple[str, list[str], bool]:
    targets = [
        m.strip().strip("«»\"'")
        for m in RE_TG_SCREEN.findall(text)
        if m.strip() and m.strip().strip("«»\"'").lower() not in PLACEHOLDER_CHATS
    ]
    wants_say = bool(RE_TG_SCREEN_SAY.search(text))
    clean = RE_TG_SCREEN_SAY.sub("", RE_TG_SCREEN.sub("", text)).strip()
    return clean, targets, wants_say


def extract_memory_ops(text: str) -> tuple[str, list[str], list[tuple[int, str]], list[int]]:
    edits = [(int(idx), val.strip()) for idx, val in RE_MEM_EDIT.findall(text)]
    dels = [int(idx) for idx in RE_MEM_DEL.findall(text)]
    adds = [m.strip() for m in RE_MEM_ADD.findall(text)]
    clean = RE_MEM_EDIT.sub("", text)
    clean = RE_MEM_DEL.sub("", clean)
    clean = RE_MEM_ADD.sub("", clean).strip()
    return clean, adds, edits, dels


def extract_global_memory_ops(text: str) -> tuple[str, list[str], list[int]]:
    g_adds = [m.strip() for m in RE_MEM_GLOBAL_ADD.findall(text) if m.strip()]
    g_dels = [int(i) for i in RE_MEM_GLOBAL_DEL.findall(text)]
    clean = RE_MEM_GLOBAL_DEL.sub("", RE_MEM_GLOBAL_ADD.sub("", text)).strip()
    return clean, g_adds, g_dels


def extract_set_opts(text: str) -> tuple[str, list[tuple[str, str]]]:
    opts = [(k.strip(), v.strip()) for k, v in RE_SET_OPT.findall(text)]
    clean = RE_SET_OPT.sub("", text).strip()
    return clean, opts


def extract_timers_notes_ops(
    text: str,
) -> tuple[str, list[tuple[str, str]], list[str], list[int], list[int], bool]:
    timers = [(dur.strip(), (lbl or "").strip()) for dur, lbl in RE_TIMER_SET.findall(text)]
    note_adds = [n.strip() for n in RE_NOTE_ADD.findall(text) if n.strip()]
    note_dones = [int(i) for i in RE_NOTE_DONE.findall(text)]
    note_dels = [int(i) for i in RE_NOTE_DEL.findall(text)]
    wants_note_list = bool(RE_NOTE_LIST.search(text))

    clean = RE_TIMER_SET.sub("", text)
    clean = RE_NOTE_ADD.sub("", clean)
    clean = RE_NOTE_DONE.sub("", clean)
    clean = RE_NOTE_DEL.sub("", clean)
    clean = RE_NOTE_LIST.sub("", clean).strip()
    return clean, timers, note_adds, note_dones, note_dels, wants_note_list


def extract_sys_commands(text: str) -> tuple[str, list[str]]:
    cmds: list[str] = []
    for raw in RE_SYS_CMD.findall(text):
        item = raw.strip()
        if not item:
            continue
        if "|" not in item and ("," in item or ";" in item):
            cmds.extend(p.strip() for p in re.split(r"[,;]+", item) if p.strip())
        else:
            cmds.append(item)
    if RE_TG_CHAT_STOP.search(text):
        cmds.append("tg_chat_stop")
    clean = RE_SYS_CMD.sub("", text)
    clean = RE_TG_CHAT_STOP.sub("", clean).strip()
    return clean, cmds


def extract_file_ops(text: str) -> tuple[str, dict]:
    m_read = RE_FILE_READ.search(text)
    file_read = m_read.group(1).strip() if m_read else None
    clean = RE_FILE_READ.sub("", text)

    m_find = RE_FILE_FIND.search(clean)
    file_find = m_find.group(1).strip() if m_find else None
    clean = RE_FILE_FIND.sub("", clean)

    replaces = [(m.group(1), m.group(2), m.group(3)) for m in RE_FILE_REPLACE.finditer(clean)]
    clean = RE_FILE_REPLACE.sub("", clean)

    moves = [(m.group(1), m.group(2)) for m in RE_FILE_MOVE.finditer(clean)]
    clean = RE_FILE_MOVE.sub("", clean)

    dirs = [m.group(1).strip() for m in RE_DIR_CREATE.finditer(clean) if m.group(1).strip()]
    clean = RE_DIR_CREATE.sub("", clean)

    writes = [(m.group(1).strip(), m.group(2)) for m in RE_FILE_WRITE.finditer(clean)]
    clean = RE_FILE_WRITE.sub("", clean)

    m_sm = RE_SELF_MOD_REQ.search(clean)
    self_mod = m_sm.group(1).strip() if m_sm else None
    clean = RE_SELF_MOD_REQ.sub("", clean).strip()

    return clean, {
        "read": file_read,
        "find": file_find,
        "replaces": replaces,
        "moves": moves,
        "dirs": dirs,
        "writes": writes,
        "self_mod": self_mod,
    }


def extract_obsidian_ops(text: str) -> tuple[str, dict]:
    adds = [(m.group(1).strip(), m.group(2).strip()) for m in RE_OBS_ADD.finditer(text)]
    clean = RE_OBS_ADD.sub("", text)

    opens = [m.group(1).strip() for m in RE_OBS_OPEN.finditer(clean) if m.group(1).strip()]
    clean = RE_OBS_OPEN.sub("", clean)

    m_r = RE_OBS_READ.search(clean)
    read_q = m_r.group(1).strip() if m_r else None
    clean = RE_OBS_READ.sub("", clean).strip()

    return clean, {"adds": adds, "opens": opens, "read": read_q}


def extract_planner_ops(
    text: str,
) -> tuple[str, list[str], list[tuple[int, str]], list[tuple[str, str, str]]]:
    starts = [m.group(1).strip() for m in RE_PLAN_START.finditer(text) if m.group(1).strip()]
    clean = RE_PLAN_START.sub("", text)

    dones = [(int(m.group(1)), (m.group(2) or "").strip()) for m in RE_PLAN_DONE.finditer(clean)]
    clean = RE_PLAN_DONE.sub("", clean)

    tools = [
        (m.group(1).strip(), m.group(2).strip(), m.group(3).strip())
        for m in RE_TOOL_CREATE.finditer(clean)
    ]
    clean = RE_TOOL_CREATE.sub("", clean).strip()
    return clean, starts, dones, tools


def parse_all_tags(raw_text: str) -> ParsedReply:
    """Единый проход по сырому ответу LLM: извлекает эмоцию, все теги и чистый текст."""
    parsed = ParsedReply(raw_text=raw_text or "")
    if not raw_text:
        return parsed

    parsed.is_silent = bool(RE_SILENT.search(raw_text))
    no_silent = RE_SILENT.sub("", raw_text)
    if is_skip_reply(no_silent):
        parsed.is_skip = True
        return parsed

    parsed.emotion, txt = parse_emotion(no_silent)
    if is_skip_reply(txt):
        parsed.is_skip = True
        return parsed

    txt, parsed.mem_global_adds, parsed.mem_global_dels = extract_global_memory_ops(txt)
    txt, parsed.mem_adds, parsed.mem_edits, parsed.mem_dels = extract_memory_ops(txt)
    txt, parsed.set_opts = extract_set_opts(txt)
    txt, parsed.timers, parsed.note_adds, parsed.note_dones, parsed.note_dels, parsed.wants_note_list = (
        extract_timers_notes_ops(txt)
    )
    txt, parsed.sys_cmds = extract_sys_commands(txt)
    txt, parsed.plan_starts, parsed.plan_dones, parsed.tool_creates = extract_planner_ops(txt)

    txt, parsed.tg_chat_start = extract_tg_chat_start(txt)
    txt, parsed.tg_history = extract_tg_history(txt)
    txt, parsed.tg_read = extract_tg_read(txt)
    txt, parsed.tg_more = extract_tg_more(txt)
    txt, parsed.tg_sends = extract_tg_commands_all(txt)
    txt, parsed.tg_says_raw = extract_tg_say_raw(txt)
    txt, parsed.tg_says = extract_tg_say(txt)
    txt, parsed.tg_inlines = extract_tg_inline(txt)
    txt, parsed.tg_voice = extract_tg_voice(txt)
    txt, parsed.tg_voice_says = extract_tg_voice_say(txt)
    txt, parsed.tg_file_find = extract_tg_file_find(txt)
    txt, parsed.tg_files = extract_tg_files_all(txt)
    txt, parsed.tg_screen_targets, parsed.tg_screen_say = extract_tg_screen(txt)

    txt, fops = extract_file_ops(txt)
    parsed.file_read = fops["read"]
    parsed.file_find = fops["find"]
    parsed.file_replaces = fops["replaces"]
    parsed.file_moves = fops["moves"]
    parsed.dir_creates = fops["dirs"]
    parsed.file_writes = fops["writes"]
    parsed.self_mod_request = fops["self_mod"]

    txt, oops = extract_obsidian_ops(txt)
    parsed.obs_adds = oops["adds"]
    parsed.obs_opens = oops["opens"]
    parsed.obs_read = oops["read"]

    parsed.clean_text = strip_all_tags(txt)
    return parsed
