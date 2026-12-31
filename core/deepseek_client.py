from datetime import datetime
from pathlib import Path
import random
import re
import sys
import time
from typing import Any, Callable

try:
    from patchright.sync_api import sync_playwright
    _USING_PATCHRIGHT = True
except ImportError:
    from playwright.sync_api import sync_playwright
    _USING_PATCHRIGHT = False

from config import (
    BROWSER_PROFILE_DIR,
    CHAT_URL_FILE,
    DEEPSEEK_URL,
    get_active_memory_slot,
    get_slot_file,
    HEADLESS,
    MEMORY_REMIND_EVERY,
    RESTART_RESUME_FILE,
    TG_CHAT_HISTORY_LIMIT,
    TG_INLINE_MAX_MSGS,
    TG_INLINE_MIN_MSGS,
    TG_PREFIX_TEXT,
    VALID_EMOTIONS,
)
from core.memory import (
    add_fact,
    add_global_fact,
    delete_global_fact,
    archive_and_reset_memory,
    delete_facts,
    edit_fact,
    format_memory_first_context,
    format_memory_reminder,
    mark_memory_synced,
    was_modified_externally,
)
from core.module_manager import get_assistant_name, get_base_module, is_module_enabled, is_tool_available
from core.prompts import (
    build_context_hints,
    build_notes_ping_prompt,
    build_persona_prompt,
    build_resume_prompt,
    build_secret_instruction_block,
    build_tg_chat_prompt,
    build_watch_screen_prompt,
    is_secret_instruction_request,
)
from core.settings import (
    apply_agent_setting,
    get_access_mode,
    is_owner_only_mode,
    get_aura_tag,
    load_settings,
    update_settings,
)
from core.system_control import SystemController
from core.telegram_web import TelegramWebClient
from modules.soundcloud import SoundCloudWebClient, fetch_public_likes
from modules.screen_control import ScreenController, is_mouse_available
from modules.second_brain import SecondBrainManager
from modules.api_llm import OpenAICompatibleLLMClient
from modules.tg_files import format_candidates_for_llm, search_files_on_pc
from modules.tg_full_history import format_full_history_prompt
from modules.file_manager import (
    build_self_mod_instruction_prompt,
    create_directory,
    create_self_module_from_llm_output,
    get_self_mod_chat_mode,
    is_self_mod_enabled,
    read_file_for_llm,
    remember_file_path,
    request_file_move,
    request_file_replace,
    request_file_write,
)
from modules.letter_swap import apply_letter_swap
from modules.obsidian_sync import append_or_create_note, open_note_in_obsidian, read_note
from modules.window_watcher import window_watcher
from modules.timers_notes import (
    add_note,
    add_timer,
    complete_note,
    delete_note,
    format_notes_block,
    has_active_notes,
)

STEALTH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    if sys.platform == "win32"
    else "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)

_RE_EMOTION = re.compile(r"^\s*\[?([A-Za-z]+)\]\s*(.*)", flags=re.DOTALL)
_RE_TG_SEND = re.compile(r"\[TG_SEND:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_SEND_RAW = re.compile(r"\[TG_SEND_RAW:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_SAY = re.compile(r"\[TG_SAY:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_SAY_RAW = re.compile(r"\[TG_SAY_RAW:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_FILE_FIND = re.compile(r"\[FILE_FIND:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_FILE_READ = re.compile(r"\[FILE_READ:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_FILE_REPLACE = re.compile(r"\[FILE_REPLACE:\s*([^|\]]+?)\s*\|\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_FILE_MOVE = re.compile(r"\[FILE_MOVE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_DIR_CREATE = re.compile(r"\[DIR_CREATE:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_FILE_WRITE = re.compile(r"\[FILE_WRITE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_SELF_MOD_REQ = re.compile(r"\[SELF_MOD_REQUEST:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_OBS_ADD = re.compile(r"\[OBS_ADD:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_OBS_READ = re.compile(r"\[OBS_READ:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_OBS_OPEN = re.compile(r"\[OBS_OPEN:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_TG_VOICE = re.compile(r"\[TG_VOICE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_VOICE_SAY = re.compile(r"\[TG_VOICE_SAY:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_FILE = re.compile(r"\[TG_FILE:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_FILE_FIND = re.compile(r"\[TG_FILE_FIND:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_HISTORY = re.compile(r"\[TG_HISTORY:\s*([^|\]]+?)(?:\s*\|\s*([^|\]]+?))?(?:\s*\|\s*([^\]]+?))?\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TG_INLINE = re.compile(r"\[TG_INLINE:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_TG_CHAT_START = re.compile(
    r"\[TG_CHAT_START:\s*([^|\]]+?)(?:\s*\|\s*(\d+)[^\]]*)?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
_RE_TG_CHAT_STOP = re.compile(r"\[TG_CHAT_STOP(?::[^\]]*)?\]", flags=re.IGNORECASE)
_RE_TG_READ = re.compile(
    r"\[TG_READ:\s*([^|\]]+?)(?:\s*\|\s*(\d+)[^\]]*)?\s*\]",
    flags=re.DOTALL | re.IGNORECASE,
)
_RE_TG_MORE = re.compile(r"\[TG_MORE:\s*(\d+)\s*\]", flags=re.IGNORECASE)
_RE_MEM_ADD = re.compile(r"\[MEM_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_MEM_GLOBAL_ADD = re.compile(r"\[MEM_GLOBAL_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_MEM_GLOBAL_DEL = re.compile(r"\[MEM_GLOBAL_DEL:\s*(?:G?#)?(\d+)\s*\]", flags=re.IGNORECASE)
_RE_MEM_EDIT = re.compile(r"\[MEM_EDIT:\s*#?(\d+)\s*\|\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_MEM_DEL = re.compile(r"\[MEM_DEL:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
_RE_SET_OPT = re.compile(r"\[SET_OPT:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_TIMER_SET = re.compile(r"\[TIMER_SET:\s*([^|\]]+?)(?:\s*\|\s*([^\]]+?))?\s*\]", flags=re.IGNORECASE)
_RE_NOTE_ADD = re.compile(r"\[NOTE_ADD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_NOTE_DONE = re.compile(r"\[NOTE_DONE:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
_RE_NOTE_DEL = re.compile(r"\[NOTE_DEL:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
_RE_NOTE_LIST = re.compile(r"\[NOTE_LIST(?::[^\]]*)?\]", flags=re.IGNORECASE)
_RE_SYS_CMD = re.compile(r"\[SYS_CMD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_PLAN_START = re.compile(r"\[PLAN_START:\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_PLAN_DONE = re.compile(r"\[PLAN_DONE:\s*#?(\d+)(?:\s*\|\s*([^\]]+?))?\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_TOOL_CREATE = re.compile(r"\[TOOL_CREATE:\s*([^|\]]+?)\s*\|\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
_RE_CLEAN_TAGS = re.compile(
    r"\[(?:TG_[A-Z_]+|SYS_CMD|MEM_(?:ADD|EDIT|DEL|GLOBAL_ADD|GLOBAL_DEL)|SET_OPT|TIMER_SET|NOTE_(?:ADD|DONE|DEL|LIST)|FILE_(?:FIND|READ|REPLACE|MOVE|WRITE)|DIR_CREATE|SELF_MOD_REQUEST|OBS_(?:ADD|READ|OPEN)|PLAN_(?:START|DONE)|TOOL_CREATE)(?::[^\]]*)?\]",
    flags=re.IGNORECASE,
)
_RE_SKIP = re.compile(r"^\s*\[?SKIP\]?\s*$", flags=re.IGNORECASE)
_RE_SILENT = re.compile(r"\[SILENT\]", flags=re.IGNORECASE)
_RE_ANY_EMOTION = re.compile(
    r"\[(?:NEUTRAL|HAPPY|SHY|ANGRY|LOVE|SAD|SURPRISED|WINK|EXPLAIN|IDEA|NEKO|SEARCH|SLEEPY|SMUG)\]\s*",
    flags=re.IGNORECASE,
)
_RE_QUOTED = re.compile(r"[«\"]([^»\"]+)[»\"]")
_PLACEHOLDER_CHATS = {"название чата", "имя чата", "имячата", "чат", "другой чат", "название чата или имя"}

# Опасные действия, которые никогда не выполняются по команде чужих собеседников в Telegram
_STRANGER_BLOCKED_ACTIONS = {
    "app_exit",
    "exit",
    "shutdown",
    "open_vscode",
    "mouse_click",
    "mouse_double",
    "mouse_right",
    "type_text",
    "key_press",
    "screen_grid",
    "open_file",
    "close_window",
}

# Очистка мусорных сносок DeepSeek (ТОЛЬКО цепочки из 2+ сносок вида " -1-2-4" или многострочные "\n-\n1\n-\n2",
# НЕ трогает нормальные дефисы с цифрами вроде "Н-1", "Н-2", "20-20-20"!)
_RE_CITATIONS_BLOCK = re.compile(
    r"(?:(?<=[\s.!?…])(?:-\s*\n?\s*\d{1,3}){2,}\s*-?|(?<=[.!?…])\s*-\s*\n\s*\d{1,3}(?:\s*\n?\s*-\s*\n?\s*\d{1,3})*\s*-?)"
)
_RE_CITATIONS_LINES = re.compile(r"(?:\n\s*-\s*\n\s*\d{1,3}\s*)+(?:\n\s*-\s*)?(?=\n|$)")
_RE_PROMISE_CHECK = re.compile(
    r"\b(?:сейчас|щас|секунду|минутку)\s+(?:гляну|уточню|проверю|посмотрю|поищу|перепроверю)\b",
    flags=re.IGNORECASE,
)
_RE_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([.,!?;:])")
_RE_MULTI_BLANK = re.compile(r"\n{3,}")

_NETWORK_ERRORS = (
    "ERR_NETWORK_CHANGED",
    "ERR_INTERNET_DISCONNECTED",
    "ERR_CONNECTION",
    "ERR_NAME_NOT_RESOLVED",
)

_JS_READ_CLEAN_MARKDOWN = """
(el) => {
    const clone = el.cloneNode(true);
    clone.querySelectorAll(
        "sup, [class*='citation'], [class*='footnote'], [class*='reference'], [class*='source-tag'], [class*='cite']"
    ).forEach(n => n.remove());

    const BLOCKS = new Set(["P", "DIV", "H1", "H2", "H3", "H4", "H5", "H6", "SECTION", "ARTICLE", "BLOCKQUOTE", "PRE", "UL", "OL", "TABLE", "TR", "HR"]);
    const HEADINGS = new Set(["H1", "H2", "H3", "H4", "H5", "H6"]);

    function walk(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            return node.nodeValue || "";
        }
        if (node.nodeType !== Node.ELEMENT_NODE) {
            return "";
        }
        const tag = node.tagName;
        if (tag === "BR") return "\n";
        if (tag === "HR") return "\n\n";

        let inner = "";
        for (const child of node.childNodes) {
            inner += walk(child);
        }

        if (tag === "LI") {
            const cleaned = inner.trim();
            return cleaned ? ("\n• " + cleaned) : "";
        }
        if (HEADINGS.has(tag)) {
            const cleaned = inner.trim();
            return cleaned ? ("\n\n" + cleaned + "\n") : "";
        }
        if (BLOCKS.has(tag)) {
            const cleaned = inner.trim();
            return cleaned ? ("\n\n" + cleaned + "\n\n") : "";
        }
        return inner;
    }

    return walk(clone)
        .replace(/[ \t]+\n/g, "\n")
        .replace(/\n[ \t]+/g, "\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}
"""

_JS_BTN_IS_ACTIVE = """
(el) => {
    const nodes = [el, ...el.querySelectorAll("*")];
    for (const node of nodes) {
        const cls = (node.className || "").toString().toLowerCase();
        if (
            node.getAttribute("aria-pressed") === "true" ||
            node.getAttribute("aria-checked") === "true" ||
            node.getAttribute("data-state") === "on" ||
            cls.includes("selected") ||
            cls.includes("active")
        ) {
            return true;
        }
        const st = window.getComputedStyle(node);
        for (const c of [st.color, st.backgroundColor, st.borderColor]) {
            const m = c.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
            if (m) {
                const r = parseInt(m[1]), b = parseInt(m[3]);
                if (b > 150 && b > r + 35) return true;
            }
        }
    }
    return false;
}
"""


def clean_deepseek_citations(text: str) -> str:
    """Убирает мусорные сноски DeepSeek (вида .-\n1\n-\n2\n-\n4) и лишние пробелы перед знаками."""
    if not text:
        return ""
    out = _RE_CITATIONS_BLOCK.sub("", text)
    out = _RE_CITATIONS_LINES.sub("", out)
    out = re.sub(r"([.!?…])\s*-\s*(?=\n|$)", r"\1", out)
    out = _RE_SPACE_BEFORE_PUNCT.sub(r"\1", out)
    out = _RE_MULTI_BLANK.sub("\n\n", out)
    return out.strip()


def parse_emotion(raw_text: str) -> tuple[str, str]:
    cleaned_raw = clean_deepseek_citations(raw_text)
    match = _RE_EMOTION.match(cleaned_raw)
    if match:
        tag = match.group(1).lower()
        clean_text = _RE_ANY_EMOTION.sub("", match.group(2)).strip()
        if tag in VALID_EMOTIONS:
            return tag, clean_text
    body = _RE_ANY_EMOTION.sub("", cleaned_raw).strip()
    if "❤" in body or "<3" in body:
        return "love", body
    return "neutral", body


def extract_tg_command(text: str) -> tuple[str, tuple[str, str] | None]:
    match = _RE_TG_SEND.search(text)
    if not match:
        return text, None
    chat_name = match.group(1).strip().strip("«»\"'")
    msg_text = match.group(2).strip()
    clean = (text[:match.start()] + text[match.end():]).strip()
    if chat_name.lower() in _PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, msg_text)


def extract_tg_commands_all(text: str, max_items: int = 25) -> tuple[str, list[tuple[str, str, bool]]]:
    """Извлекает ВСЕ [TG_SEND: чат | текст] (raw=False) и [TG_SEND_RAW: чат | текст] (raw=True) в порядке появления."""
    found: list[tuple[int, str, str, bool]] = []
    for m in _RE_TG_SEND.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        msg = m.group(2).strip()
        if ch.lower() not in _PLACEHOLDER_CHATS and msg:
            found.append((m.start(), ch, msg, False))
    for m in _RE_TG_SEND_RAW.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        msg = m.group(2).strip()
        if ch.lower() not in _PLACEHOLDER_CHATS and msg:
            found.append((m.start(), ch, msg, True))
    found.sort(key=lambda x: x[0])
    clean = _RE_TG_SEND_RAW.sub("", _RE_TG_SEND.sub("", text)).strip()
    return clean, [(ch, msg, is_raw) for _, ch, msg, is_raw in found[:max_items]]


def extract_tg_say_raw(text: str) -> tuple[str, list[str]]:
    says = [m.strip() for m in _RE_TG_SAY_RAW.findall(text) if m.strip()]
    clean = _RE_TG_SAY_RAW.sub("", text).strip()
    return clean, says


def extract_tg_say(text: str) -> tuple[str, list[str]]:
    says = [m.strip() for m in _RE_TG_SAY.findall(text) if m.strip()]
    clean = _RE_TG_SAY.sub("", text).strip()
    return clean, says


def extract_tg_voice(text: str) -> tuple[str, tuple[str, str] | None]:
    m = _RE_TG_VOICE.search(text)
    if not m:
        return text, None
    chat_name = m.group(1).strip().strip("«»\"'")
    voice_text = m.group(2).strip()
    clean = (text[:m.start()] + text[m.end():]).strip()
    if chat_name.lower() in _PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, voice_text)


def extract_tg_voice_say(text: str) -> tuple[str, list[str]]:
    items = [m.strip() for m in _RE_TG_VOICE_SAY.findall(text) if m.strip()]
    clean = _RE_TG_VOICE_SAY.sub("", text).strip()
    return clean, items


def extract_tg_file(text: str) -> tuple[str, tuple[str, str] | None]:
    m = _RE_TG_FILE.search(text)
    if not m:
        return text, None
    chat_name = m.group(1).strip().strip("«»\"'")
    file_query = m.group(2).strip().strip("«»\"'")
    clean = (text[:m.start()] + text[m.end():]).strip()
    if chat_name.lower() in _PLACEHOLDER_CHATS or not file_query:
        return clean, None
    return clean, (chat_name, file_query)


def extract_tg_files_all(text: str, max_items: int = 10) -> tuple[str, list[tuple[str, str]]]:
    """Извлекает ВСЕ [TG_FILE: чат | файл] из ответа в порядке появления (чтобы отправлять 2+ файла за раз!)."""
    items: list[tuple[str, str]] = []
    for m in _RE_TG_FILE.finditer(text):
        ch = m.group(1).strip().strip("«»\"'")
        fq = m.group(2).strip().strip("«»\"'")
        if ch.lower() not in _PLACEHOLDER_CHATS and fq:
            items.append((ch, fq))
    clean = _RE_TG_FILE.sub("", text).strip()
    return clean, items[:max_items]


def extract_tg_file_find(text: str) -> tuple[str, str | None]:
    m = _RE_TG_FILE_FIND.search(text)
    if not m:
        return text, None
    query = m.group(1).strip().strip("«»\"'")
    clean = (text[:m.start()] + text[m.end():]).strip()
    return clean, (query or None)


def extract_tg_history(text: str) -> tuple[str, tuple[str, int, str] | None]:
    m = _RE_TG_HISTORY.search(text)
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
    clean = (text[:m.start()] + text[m.end():]).strip()
    if chat_name.lower() in _PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, limit, task)


def extract_tg_inline(text: str) -> tuple[str, list[str]]:
    inlines = [m.strip() for m in _RE_TG_INLINE.findall(text) if m.strip()]
    clean = _RE_TG_INLINE.sub("", text).strip()
    return clean, inlines


def extract_tg_chat_start(text: str) -> tuple[str, tuple[str, int | None] | None]:
    match = _RE_TG_CHAT_START.search(text)
    if not match:
        return text, None
    mins_raw = match.group(2)
    minutes = max(2, min(30, int(mins_raw))) if mins_raw else None
    chat_name = match.group(1).strip().strip("«»\"'")
    clean = (text[:match.start()] + text[match.end():]).strip()
    return clean, (chat_name, minutes)


def extract_tg_read(text: str) -> tuple[str, tuple[str, int] | None]:
    match = _RE_TG_READ.search(text)
    if not match:
        return text, None
    count_raw = match.group(2)
    limit = max(1, min(2500, int(count_raw))) if count_raw else 10
    chat_name = match.group(1).strip().strip("«»\"'")
    clean = (text[:match.start()] + text[match.end():]).strip()
    if chat_name.lower() in _PLACEHOLDER_CHATS:
        return clean, None
    return clean, (chat_name, limit)


def extract_memory_ops(text: str) -> tuple[str, list[str], list[tuple[int, str]], list[int]]:
    edits = [(int(idx), val.strip()) for idx, val in _RE_MEM_EDIT.findall(text)]
    dels = [int(idx) for idx in _RE_MEM_DEL.findall(text)]
    adds = [m.strip() for m in _RE_MEM_ADD.findall(text)]
    clean = _RE_MEM_EDIT.sub("", text)
    clean = _RE_MEM_DEL.sub("", clean)
    clean = _RE_MEM_ADD.sub("", clean).strip()
    return clean, adds, edits, dels


def extract_set_opts(text: str) -> tuple[str, list[tuple[str, str]]]:
    opts = [(k.strip(), v.strip()) for k, v in _RE_SET_OPT.findall(text)]
    clean = _RE_SET_OPT.sub("", text).strip()
    return clean, opts


def extract_timers_notes_ops(
    text: str,
) -> tuple[str, list[tuple[str, str]], list[str], list[int], list[int], bool]:
    timers = [(dur.strip(), (lbl or "").strip()) for dur, lbl in _RE_TIMER_SET.findall(text)]
    note_adds = [n.strip() for n in _RE_NOTE_ADD.findall(text) if n.strip()]
    note_dones = [int(i) for i in _RE_NOTE_DONE.findall(text)]
    note_dels = [int(i) for i in _RE_NOTE_DEL.findall(text)]
    wants_note_list = bool(_RE_NOTE_LIST.search(text))

    clean = _RE_TIMER_SET.sub("", text)
    clean = _RE_NOTE_ADD.sub("", clean)
    clean = _RE_NOTE_DONE.sub("", clean)
    clean = _RE_NOTE_DEL.sub("", clean)
    clean = _RE_NOTE_LIST.sub("", clean).strip()
    return clean, timers, note_adds, note_dones, note_dels, wants_note_list


def extract_sys_commands(text: str) -> tuple[str, list[str]]:
    cmds: list[str] = []
    for raw in _RE_SYS_CMD.findall(text):
        item = raw.strip()
        if not item:
            continue
        if "|" not in item and ("," in item or ";" in item):
            cmds.extend(p.strip() for p in re.split(r"[,;]+", item) if p.strip())
        else:
            cmds.append(item)
    if _RE_TG_CHAT_STOP.search(text):
        cmds.append("tg_chat_stop")
    clean = _RE_SYS_CMD.sub("", text)
    clean = _RE_TG_CHAT_STOP.sub("", clean).strip()
    return clean, cmds


def get_time_context() -> str:
    now = datetime.now()
    h = now.hour
    if 5 <= h < 12:
        period = "утро"
    elif 12 <= h < 17:
        period = "день"
    elif 17 <= h < 23:
        period = "вечер"
    else:
        period = "ночь"
    return f"[Сейчас на ПК: {now.strftime('%H:%M')}, {period}]"


class DeepSeekClient:
    def __init__(self, screen_capturer: Callable[[], Path | None] | None = None):
        self._screen_capturer = screen_capturer
        self._interim_cb: Callable[[str, str], None] | None = None
        self._setting_changed_cb: Callable[[str, Any], None] | None = None
        self._voice_synth_cb: Callable[[str, str], tuple[Path | None, str]] | None = None
        self._status_lamp_cb: Callable[[str], None] | None = None
        self.pending_chat_start: tuple[str, int | None] | None = None
        self.pending_stop_tg = False
        self.pending_shutdown = False
        self.pending_restart: str | None = None
        self.pending_ui_action: str | None = None
        self.last_error_kind: str | None = None

        self._pw = None
        self._context = None
        self._page = None
        self._tg: TelegramWebClient | None = None
        self._sc_web: SoundCloudWebClient | None = None
        self._sys = SystemController()
        self._screen_ctrl = ScreenController()
        self._second_brain = SecondBrainManager()
        self._api_llm: OpenAICompatibleLLMClient | None = None
        self._initialized = False
        self._aborted = False
        self._cancel_current = False

        self._msg_counter = 0
        self._tg_rules_chat: str | None = None
        self._tg_msg_counter = 0
        self._tg_inline_countdown = random.randint(TG_INLINE_MIN_MSGS, TG_INLINE_MAX_MSGS)

        settings = load_settings()
        self._first_login_pending = not bool(settings.get("browser_first_login_done", False))
        self.is_first_run = (not CHAT_URL_FILE.exists() and "show_browser" not in settings) or self._first_login_pending
        self.tg_enabled = bool(settings.get("tg_enabled", True))
        self.tg_auto = bool(settings.get("tg_auto", False))
        self.tg_prefix = bool(settings.get("tg_prefix", False))
        self.tg_prefix_text = get_aura_tag()
        self.tg_history_limit = int(settings.get("tg_history_limit", TG_CHAT_HISTORY_LIMIT))
        self.memory_enabled = bool(settings.get("memory_enabled", True))
        self.remind_every = max(2, min(10, int(settings.get("remind_every", MEMORY_REMIND_EVERY))))
        show_browser = True if self._first_login_pending else bool(settings.get("show_browser", not HEADLESS))
        self._headless = not show_browser

    def set_interim_callback(self, cb: Callable[[str, str], None] | None) -> None:
        self._interim_cb = cb

    def set_setting_changed_callback(self, cb: Callable[[str, Any], None] | None) -> None:
        self._setting_changed_cb = cb

    def set_voice_synthesizer(self, cb: Callable[[str, str], tuple[Path | None, str]] | None) -> None:
        self._voice_synth_cb = cb

    def set_status_lamp_callback(self, cb: Callable[[str], None] | None) -> None:
        self._status_lamp_cb = cb

    def _emit_lamp(self, state: str) -> None:
        if self._status_lamp_cb:
            try:
                self._status_lamp_cb(state)
            except Exception:
                pass

    def poll_tg_unread(self) -> list[tuple[str, int]]:
        if not self._tg:
            return []
        return self._tg.poll_unread_chats()

    def set_screen_geometry(self, x: int, y: int, width: int, height: int) -> None:
        self._screen_ctrl.set_monitor_geometry(x, y, width, height)

    def abort(self) -> None:
        self._aborted = True
        self._cancel_current = True

    def cancel_current(self) -> None:
        self._cancel_current = True

    def clear_cancel(self) -> None:
        self._cancel_current = False

    # --- Настройки ---

    def set_tg_enabled(self, enabled: bool) -> None:
        self.tg_enabled = bool(enabled)
        update_settings(tg_enabled=self.tg_enabled)

    def set_tg_auto(self, enabled: bool) -> None:
        self.tg_auto = bool(enabled)
        update_settings(tg_auto=self.tg_auto)

    def set_tg_prefix(self, enabled: bool) -> None:
        self.tg_prefix = bool(enabled)
        update_settings(tg_prefix=self.tg_prefix)

    def set_tg_prefix_text(self, text: str) -> None:
        clean = text.strip()
        if clean:
            self.tg_prefix_text = clean
            update_settings(aura_tag=self.tg_prefix_text, tg_prefix_text=self.tg_prefix_text)

    def set_tg_history_limit(self, limit: int) -> None:
        self.tg_history_limit = max(5, min(30, int(limit)))
        update_settings(tg_history_limit=self.tg_history_limit)

    def set_memory_enabled(self, enabled: bool) -> None:
        self.memory_enabled = bool(enabled)
        update_settings(memory_enabled=self.memory_enabled)

    def set_remind_every(self, every: int) -> None:
        self.remind_every = max(2, min(10, int(every)))
        update_settings(remind_every=self.remind_every)

    def set_yt_player(self, player: str) -> None:
        self._sys.set_yt_player(player)

    def set_sc_player(self, player: str) -> None:
        self._sys.set_sc_player(player)

    def set_music_volume(self, volume: int) -> None:
        self._sys.set_volume(volume)

    def set_yt_audio_only(self, audio_only: bool) -> None:
        self._sys.set_yt_audio_only(audio_only)

    def set_yt_window_size(self, size: str) -> None:
        self._sys.set_yt_window_size(size)

    def set_yt_cookies_browser(self, browser: str) -> None:
        self._sys.set_yt_cookies_browser(browser)

    def _sync_local_setting(self, key: str, value: Any) -> None:
        if key == "tg_enabled":
            self.tg_enabled = bool(value)
        elif key == "tg_auto":
            self.tg_auto = bool(value)
        elif key == "tg_prefix":
            self.tg_prefix = bool(value)
        elif key in ("tg_prefix_text", "aura_tag"):
            self.tg_prefix_text = str(value)
        elif key == "tg_history_limit":
            self.tg_history_limit = int(value)
        elif key == "memory_enabled":
            self.memory_enabled = bool(value)
        elif key == "remind_every":
            self.remind_every = max(2, min(10, int(value)))
        elif key == "music_volume":
            self._sys.set_volume(int(value))
        elif key == "yt_player":
            self._sys.set_yt_player(str(value))
        elif key == "sc_player":
            self._sys.set_sc_player(str(value))
        elif key == "yt_audio_only":
            self._sys.set_yt_audio_only(bool(value))
        elif key == "yt_window_size":
            self._sys.set_yt_window_size(str(value))
        elif key == "yt_cookies_browser":
            self._sys.set_yt_cookies_browser(str(value))

    # --- Telegram прокси ---


    def open_soundcloud(self) -> tuple[bool, str]:
        if not self._ensure_browser_for_tg():
            return False, "Браузер Chromium ещё не запущен."
        if self._sc_web is None and self._context is not None:
            self._sc_web = SoundCloudWebClient(self._context)
        if not self._sc_web:
            return False, "Клиент SoundCloud Chromium недоступен."
        return self._sc_web.open_for_login()

    def _get_sc_likes_tracks(self, limit: int = 30) -> tuple[bool, str, list[tuple[str, str]], str]:
        """Возвращает (ok, err, [(title, url)], source: 'chromium'|'ytdlp')."""
        s = load_settings()
        likes_mode = str(s.get("sc_likes_mode", "auto") or "auto").strip().lower()
        sc_user = str(s.get("sc_username", "") or "").strip()

        def _try_chromium() -> tuple[bool, str, list[tuple[str, str]]]:
            if not self._ensure_browser_for_tg():
                return False, "Браузер Chromium не запущен.", []
            if self._sc_web is None and self._context is not None:
                self._sc_web = SoundCloudWebClient(self._context)
            if not self._sc_web:
                return False, "Клиент SoundCloud Chromium недоступен.", []
            return self._sc_web.read_likes(limit=limit, bring_to_front=False)

        if likes_mode == "chromium":
            ok, err, tracks = _try_chromium()
            return ok, err, tracks, "chromium"

        if likes_mode == "ytdlp":
            ok, err, tracks = fetch_public_likes(sc_user, limit=limit)
            return ok, err, tracks, "ytdlp"

        # auto: если выбран chromium-плеер или нет ника — пробуем Chromium, иначе yt-dlp с фоллбэком
        if self._sys.sc_player == "chromium" or not sc_user:
            ok, err, tracks = _try_chromium()
            if ok:
                return True, "OK", tracks, "chromium"
            if sc_user:
                ok2, err2, tracks2 = fetch_public_likes(sc_user, limit=limit)
                if ok2:
                    return True, "OK", tracks2, "ytdlp"
            return False, err, [], "chromium"
        else:
            ok, err, tracks = fetch_public_likes(sc_user, limit=limit)
            if ok:
                return True, "OK", tracks, "ytdlp"
            ok2, err2, tracks2 = _try_chromium()
            if ok2:
                return True, "OK", tracks2, "chromium"
            return False, err, [], "ytdlp"

    def open_telegram(self) -> None:
        if self._tg:
            self._tg.open_for_login()

    def open_tg_chat_mode(self, chat_name: str) -> tuple[bool, str, list[str], bool]:
        if not self._tg:
            return False, "Браузер ещё не готов.", [], False
        ok, msg, history, last_is_in = self._tg.open_chat_for_mode(chat_name)
        if ok:
            self._tg_rules_chat = None
            self._tg_msg_counter = 0
            self._tg_inline_countdown = random.randint(TG_INLINE_MIN_MSGS, TG_INLINE_MAX_MSGS)
        return ok, msg, history, last_is_in

    def stop_tg_chat_mode(self) -> None:
        self._tg_rules_chat = None
        self._tg_msg_counter = 0
        if self._tg:
            self._tg.stop_chat_mode()

    def poll_tg_messages(self) -> list[str]:
        if not self._tg:
            return []
        return self._tg.poll_new_messages()

    def _format_tg_text(self, text: str) -> str:
        clean = text.strip()
        if not self.tg_prefix or not clean:
            return clean
        prefix = get_aura_tag().strip()
        name_low = get_assistant_name().lower()
        if not prefix or clean.startswith(prefix) or clean.lower().startswith(("аура:", f"{name_low}:")):
            return clean
        return f"{prefix}\n{clean}"

    # --- Браузер и DeepSeek ---

    def _build_persona_prompt(self) -> str:
        if self.memory_enabled:
            mark_memory_synced()
        return build_persona_prompt(include_memory=self.memory_enabled)

    def _should_remind_now(self, text: str) -> bool:
        if was_modified_externally():
            return True
        low = text.lower()
        if "//" in text or ".." in text or "команд" in low or "инструкц" in low:
            return True
        every = max(2, min(10, int(self.remind_every)))
        return self._msg_counter > 0 and (self._msg_counter % every == 0)

    def _slot_chat_url_file(self, slot: int | None = None) -> Path:
        return get_slot_file("last_chat_url.txt", slot=slot)

    def _load_saved_url(self, slot: int | None = None) -> str | None:
        url_file = self._slot_chat_url_file(slot)
        if url_file.exists():
            url = url_file.read_text(encoding="utf-8").strip()
            if url.startswith("https://chat.deepseek.com/") and "/chat/s/" in url:
                return url
        return None

    def _save_chat_url(self, slot: int | None = None) -> None:
        if self._page and "/chat/s/" in self._page.url:
            url_file = self._slot_chat_url_file(slot)
            url_file.parent.mkdir(parents=True, exist_ok=True)
            url_file.write_text(self._page.url, encoding="utf-8")

    def _rename_active_chat(self, new_title: str) -> bool:
        """Переименовывает текущий открытый чат в левой панели DeepSeek (best-effort)."""
        if not self._page or "/chat/s/" not in self._page.url:
            return False
        try:
            chat_id = self._page.url.split("/chat/s/")[-1].split("?")[0].strip("/")
            if not chat_id:
                return False
            link = self._page.locator(f"a[href*='{chat_id}']").first
            if link.count() == 0 or not link.is_visible():
                return False
            link.hover()
            time.sleep(0.25)
            # Ищем кнопку «...» внутри строки активного чата
            more_btn = link.locator("xpath=..").locator("div[role='button'], button").last
            if more_btn.count() == 0 or not more_btn.is_visible():
                return False
            more_btn.click()
            time.sleep(0.25)
            ren_item = self._page.locator(
                "div[role='menuitem']:has-text('Переименовать'), "
                "div[role='menuitem']:has-text('Rename'), "
                "button:has-text('Переименовать'), button:has-text('Rename')"
            ).first
            if ren_item.count() == 0 or not ren_item.is_visible():
                self._page.keyboard.press("Escape")
                return False
            ren_item.click()
            time.sleep(0.25)
            inp = self._page.locator("input[type='text']:visible, input:not([type='file']):visible").last
            if inp.count() > 0 and inp.is_visible():
                inp.fill(new_title)
                inp.press("Enter")
                time.sleep(0.35)
                print(f"[DeepSeek] Чат переименован -> «{new_title}»")
                return True
        except Exception as e:
            print(f"[DeepSeek] Не удалось переименовать чат ({new_title}): {e}")
        return False

    def switch_memory_slot(self, slot: int) -> tuple[str, str]:
        """Переключает ячейку памяти (1..3): сохраняет текущий чат и открывает чат целевой ячейки."""
        target_slot = max(1, min(3, int(slot)))
        if self._using_api_engine():
            if get_base_module() == "api_llm":
                from modules.api_llm import apply_startup_api_model_slot
                apply_startup_api_model_slot()
            llm = self._ensure_api_llm()
            llm.save_slot_history()
            update_settings(memory_slot=target_slot)
            print(f"[Memory/API] Переключение на ячейку #{target_slot}")
            has_hist = llm.load_slot_history(self._build_persona_prompt(), slot=target_slot)
            self._msg_counter = 0
            self._tg_msg_counter = 0
            self._tg_rules_chat = None
            self._second_brain.reset_buffer()
            if has_hist:
                last_u = llm.get_last_user_message()
                tail = f" Последнее, о чём вы говорили: «{last_u}» — естественно упомяни это и спроси, доделали ли вы." if last_u else ""
                prompt = f"Я переключился на ячейку памяти #{target_slot}. Тепло поздоровайся с возвращением!{tail}"
            else:
                prompt = f"Начали новый диалог в ячейке памяти #{target_slot}. Тепло поприветствуй меня в образе!"
            return self.send_message(prompt, include_time=True, include_memory=has_hist, include_hints=False)

        self._save_chat_url()
        update_settings(memory_slot=target_slot)
        print(f"[Memory] Переключение на ячейку #{target_slot}")

        self._page.bring_to_front()
        saved_url = self._load_saved_url(target_slot)
        resuming = False
        if saved_url:
            self._goto_with_retry(saved_url)
            if self._wait_textarea(20.0):
                resuming = self._wait_for_history(timeout=4.0)

        if not resuming:
            self._goto_with_retry(DEEPSEEK_URL)
            if not self._wait_textarea(25.0):
                return "sad", "Не вижу поле ввода DeepSeek — проверь вкладку Chromium."
            time.sleep(0.8)

        self._disable_thinking_and_search(self._page)
        if self._first_login_pending:
            self._first_login_pending = False
            update_settings(browser_first_login_done=True, show_browser=False)
            print("[Browser] Первый вход выполнен — со следующего запуска Chromium будет скрыт в фоне.")

        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None
        self._second_brain.reset_buffer()

        restart_note = ""
        if RESTART_RESUME_FILE.is_file():
            import json as _json
            try:
                rdata = _json.loads(RESTART_RESUME_FILE.read_text(encoding="utf-8"))
                restart_note = str(rdata.get("task", "")).strip()
            except Exception:
                restart_note = ""
            try:
                RESTART_RESUME_FILE.unlink(missing_ok=True)
            except Exception:
                pass

        prompt = build_resume_prompt() if resuming else self._build_persona_prompt()
        if restart_note:
            prompt += (
                f"\n\n[СИСТЕМА — ТЫ ТОЛЬКО ЧТО ПЕРЕЗАПУСТИЛА САМУ СЕБЯ. "
                f"Вот что ты делала до перезапуска и должна продолжить: «{restart_note}». "
                "Коротко сообщи, что перезапустилась, и продолжи задачу!]"
            )
        emo, reply = self.send_message(prompt, include_time=True, include_memory=resuming, include_hints=False)
        self._save_chat_url(target_slot)
        if not resuming:
            self._rename_active_chat(f"Чат с {get_assistant_name()} {target_slot}")
        return emo, reply

    @staticmethod
    def _is_page_generating(page) -> bool:
        """Проверяет, идёт ли ещё генерация ответа в DeepSeek Web (видна кнопка Stop или индикатор печати)."""
        try:
            return bool(
                page.evaluate(
                    """
                    () => {
                        const btns = document.querySelectorAll('div[role="button"], button');
                        for (const b of btns) {
                            const rect = b.getBoundingClientRect();
                            if (rect.width < 10 || rect.height < 10) continue;
                            const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                            const txt = (b.innerText || '').trim().toLowerCase();
                            if (aria.includes('stop') || aria.includes('останов') || txt === 'stop' || txt === 'остановить') {
                                return true;
                            }
                            // В DeepSeek кнопка Stop в правом нижнем углу поля ввода часто содержит квадратный <rect> в SVG
                            if (rect.top > window.innerHeight * 0.55) {
                                const svgRect = b.querySelector('svg rect');
                                if (svgRect && !b.closest('.ds-markdown')) {
                                    const rw = parseFloat(svgRect.getAttribute('width') || '0');
                                    const rh = parseFloat(svgRect.getAttribute('height') || '0');
                                    if (rw >= 6 && rh >= 6 && Math.abs(rw - rh) <= 3) return true;
                                }
                            }
                        }
                        return false;
                    }
                    """
                )
            )
        except Exception:
            return False

    @staticmethod
    def _looks_incomplete_stream(text: str) -> bool:
        """Защита от обрыва на '[H' или незакрытом теге эмоции/команды."""
        s = (text or "").strip()
        if len(s) < 6:
            return True
        if s.startswith("[") and "]" not in s:
            return True
        # Только тег эмоции без текста после него (например "[HAPPY]")
        if re.fullmatch(r"\[[A-Za-z]+\]", s):
            return True
        # Незакрытая квадратная скобка в конце
        if s.count("[") > s.count("]"):
            return True
        return False

    @staticmethod
    def _get_page_response_state(page) -> tuple[int, str]:
        for selector in (".ds-markdown", "[class*='markdown']"):
            loc = page.locator(selector)
            count = loc.count()
            if count > 0:
                try:
                    last_el = loc.nth(count - 1)
                    last_text = last_el.evaluate(_JS_READ_CLEAN_MARKDOWN)
                except Exception:
                    try:
                        last_text = loc.nth(count - 1).inner_text().strip()
                    except Exception:
                        last_text = ""
                return count, clean_deepseek_citations(last_text)
        return 0, ""

    def _get_response_state(self) -> tuple[int, str]:
        return self._get_page_response_state(self._page)

    def _wait_textarea_on(self, page, timeout_sec: float = 120.0) -> bool:
        deadline = time.time() + timeout_sec
        while time.time() < deadline and not self._aborted and not self._cancel_current:
            try:
                if page.locator("textarea").first.is_visible():
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def _wait_textarea(self, timeout_sec: float = 120.0) -> bool:
        return self._wait_textarea_on(self._page, timeout_sec=timeout_sec)

    def _wait_for_history(self, timeout: float = 5.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline and not self._aborted and not self._cancel_current:
            count, _ = self._get_response_state()
            if count > 0:
                return True
            time.sleep(0.3)
        return False

    def _goto_with_retry(self, url: str, retries: int = 4) -> None:
        last_err = None
        for attempt in range(retries):
            if self._aborted or self._cancel_current:
                return
            try:
                self._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                return
            except Exception as e:
                last_err = e
                if any(k in str(e) for k in _NETWORK_ERRORS):
                    print(f"[Network] Моргнула сеть ({attempt + 1}/{retries}), пробую снова...")
                    time.sleep(2.0)
                else:
                    raise
        if last_err:
            raise last_err

    def _launch_browser(self) -> None:
        self._pw = sync_playwright().start()
        engine = "Patchright" if _USING_PATCHRIGHT else "Playwright"
        print(f"[Browser] Запуск Chromium ({engine}, headless={self._headless})")

        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_PROFILE_DIR),
            headless=self._headless,
            viewport={"width": 1280, "height": 820},
            user_agent=STEALTH_USER_AGENT,
            locale="ru-RU",
            ignore_default_args=["--enable-automation"],
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )

        if not _USING_PATCHRIGHT:
            self._context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )

        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        self._tg = TelegramWebClient(self._context)
        self._sc_web = SoundCloudWebClient(self._context)

    def _open_deepseek_page(self) -> tuple[bool, bool]:
        """Возвращает (resuming, textarea_ready). На headless ждём быстрее, чтобы не висеть 2 минуты."""
        saved_url = self._load_saved_url()
        resuming = False
        ready = False
        wait_timeout = 18.0 if self._headless else 120.0

        if saved_url:
            self._goto_with_retry(saved_url)
            if self._wait_textarea(wait_timeout):
                ready = True
                resuming = self._wait_for_history(timeout=5.0)

        if not resuming and not self._aborted and not self._cancel_current:
            if not ready or self._page.url != DEEPSEEK_URL:
                self._goto_with_retry(DEEPSEEK_URL)
                ready = self._wait_textarea(wait_timeout)
            time.sleep(1.0)

        if ready and not self._aborted and not self._cancel_current:
            self._disable_thinking_and_search(self._page)
        return resuming, ready

    def set_headless(self, headless: bool) -> None:
        update_settings(show_browser=not headless)
        self._cancel_current = False

        if self._headless == headless and self._context is not None:
            return

        self._save_chat_url()
        self._close_browser()

        self._headless = headless
        self._launch_browser()
        self._open_deepseek_page()
        self._initialized = True
        print(f"[Browser] Режим Chromium: {'скрытый' if self._headless else 'видимый'}")

    def _using_api_engine(self) -> bool:
        return get_base_module() in ("local_llm", "api_llm")

    def _ensure_api_llm(self) -> OpenAICompatibleLLMClient:
        mode = get_base_module()
        if self._api_llm is None or self._api_llm.mode != mode:
            self._api_llm = OpenAICompatibleLLMClient(mode=mode)
        return self._api_llm

    def _ensure_browser_for_tg(self) -> bool:
        if self._context is None:
            try:
                self._launch_browser()
            except Exception as e:
                print(f"[Browser] Не удалось запустить Chromium для Telegram: {e}")
                return False
        return self._tg is not None

    def analyze_tg_full_history(self, chat_name: str, limit: int = 0, user_task: str = "") -> tuple[str, str]:
        """Выгружает текстовую переписку из Telegram и отправляет в текущую LLM на анализ."""
        if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_full_history")):
            return "shy", "Включи модули Telegram и «Анализ всей переписки Telegram» в настройках!"
        if not self._ensure_browser_for_tg():
            return "sad", "Браузер для Telegram Web не запущен."
        ok, err, lines = self._tg.read_full_chat_history(chat_name, limit=limit)
        if not ok:
            return "sad", err
        prompt = format_full_history_prompt(chat_name, lines, user_task=user_task)
        return self.send_message(prompt, include_time=False, include_memory=False, include_hints=False)

    def start(self) -> tuple[str, str]:
        if self._using_api_engine():
            llm = self._ensure_api_llm()
            has_hist = llm.load_slot_history(self._build_persona_prompt())
            self._initialized = True
            if self.tg_enabled and is_module_enabled("telegram"):
                self._ensure_browser_for_tg()
            print(f"[LLM] Активно ядро: {llm.mode} (история ячейки: {'восстановлена' if has_hist else 'новая'})")
            if has_hist:
                last_u = llm.get_last_user_message()
                hint_last = (
                    f" Пользователь в прошлый раз писал: «{last_u}» — коротко и естественно спроси, доделали ли вы это или как успехи."
                    if last_u
                    else ""
                )
                return self.send_message(
                    f"[СИСТЕМА: Пользователь снова открыл AURA. Ты видишь прошлую историю диалога.{hint_last} "
                    "Тепло поздоровайся с возвращением с учётом времени суток.]",
                    include_time=True,
                    include_memory=False,
                    include_hints=False,
                )
            return self.send_message(
                "Поприветствуй меня коротко и тепло в образе с учётом времени суток.",
                include_time=True,
                include_memory=False,
                include_hints=False,
            )

        self._launch_browser()

        if self.is_first_run and self._tg and is_module_enabled("telegram"):
            self._tg.open_for_login()
            self._page.bring_to_front()

        resuming, ready = self._open_deepseek_page()
        self._initialized = True

        if self._aborted or self._cancel_current:
            return "neutral", ""

        if not ready:
            self.last_error_kind = "deepseek"
            return (
                "sad",
                "Не вижу окно чата DeepSeek (возможно, слетел вход или появилась капча). "
                "Нажми «Открыть Chromium» ниже и проверь вкладку DeepSeek.",
            )

        if self._first_login_pending:
            self._first_login_pending = False
            update_settings(browser_first_login_done=True, show_browser=False)
            print("[Browser] Первый вход выполнен — со следующего запуска Chromium будет скрыт в фоне.")

        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None

        prompt = build_resume_prompt() if resuming else self._build_persona_prompt()
        emotion, reply = self.send_message(prompt, include_time=True, include_memory=resuming, include_hints=False)
        self._save_chat_url()
        if not resuming:
            self._rename_active_chat(f'Чат с {get_assistant_name()} {get_active_memory_slot()}')
        return emotion, reply

    def reset_memory(self, archive_facts: bool = False) -> tuple[str, str]:
        slot = get_active_memory_slot()
        if self._using_api_engine():
            if archive_facts:
                archive_and_reset_memory()
                for fname in ("notes.json", "timers.json"):
                    try:
                        get_slot_file(fname, slot).unlink(missing_ok=True)
                    except Exception:
                        pass
            llm = self._ensure_api_llm()
            llm.reset_history(self._build_persona_prompt(), clear_file=True)
            self._msg_counter = 0
            return self.send_message(
                "Начали новый диалог! Тепло поприветствуй меня в образе.",
                include_time=True,
                include_memory=False,
                include_hints=False,
            )
        if archive_facts:
            # Переименовываем старый чат в случайный хэш и очищаем файлы текущей ячейки
            self._rename_active_chat(f"#{random.randint(100000, 999999)}")
            archive_and_reset_memory()
            for fname in ("notes.json", "timers.json"):
                try:
                    get_slot_file(fname, slot).unlink(missing_ok=True)
                except Exception:
                    pass

        url_file = self._slot_chat_url_file(slot)
        if url_file.exists():
            url_file.unlink()

        self._page.bring_to_front()
        self._goto_with_retry(DEEPSEEK_URL)
        if not self._wait_textarea(30.0):
            self.last_error_kind = "deepseek"
            return "sad", "Не вижу поле ввода DeepSeek — нажми «Открыть Chromium» и проверь вход."
        time.sleep(1.0)

        self._disable_thinking_and_search(self._page)
        if self._first_login_pending:
            self._first_login_pending = False
            update_settings(browser_first_login_done=True, show_browser=False)
            print("[Browser] Первый вход выполнен — со следующего запуска Chromium будет скрыт в фоне.")

        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None
        self._second_brain.reset_buffer()

        emotion, reply = self.send_message(
            self._build_persona_prompt(),
            include_time=True,
            include_memory=False,
            include_hints=False,
        )
        self._save_chat_url(slot)
        self._rename_active_chat(f"Чат с {get_assistant_name()} {slot}")
        return emotion, reply

    def _disable_thinking_and_search(self, page=None) -> None:
        target_page = page or self._page
        keywords = (
            "DeepThink",
            "Глубокое мышление",
            "Рассуждение",
            "Умный поиск",
            "Search",
            "Поиск",
        )
        for kw in keywords:
            try:
                loc = target_page.locator("div[role='button'], button").filter(has_text=kw)
                for i in range(loc.count()):
                    btn = loc.nth(i)
                    if btn.is_visible() and btn.evaluate(_JS_BTN_IS_ACTIVE):
                        btn.click()
                        time.sleep(random.uniform(0.2, 0.45))
            except Exception:
                pass

    def _human_type(self, textarea, payload: str) -> None:
        textarea.click(timeout=12_000)
        time.sleep(random.uniform(0.12, 0.3))
        # Всегда используем fill(), чтобы перенос строки (\n) не срабатывал как Enter и не резал сообщение надвое
        textarea.fill(payload)
        time.sleep(random.uniform(0.3, 0.7))

    def _attach_image(self, image_path: str) -> None:
        path = str(Path(image_path).resolve())
        file_inputs = self._page.locator("input[type='file']")
        if file_inputs.count() > 0:
            file_inputs.first.set_input_files(path)
        else:
            with self._page.expect_file_chooser(timeout=5000) as fc_info:
                self._page.locator("div[role='button']:has(svg), button:has(svg)").nth(-2).click()
            fc_info.value.set_files(path)
        time.sleep(random.uniform(1.8, 2.6))

    # --- Второй мозг ---

    def _ask_on_page(self, page, prompt: str) -> str:
        if not self._wait_textarea_on(page, timeout_sec=60.0):
            return ""
        time.sleep(0.8)
        self._disable_thinking_and_search(page)

        before_count, before_last = self._get_page_response_state(page)
        textarea = page.locator("textarea").first
        textarea.click()
        textarea.fill(prompt)
        time.sleep(0.4)
        textarea.press("Enter")

        deadline = time.time() + 90.0
        last_text = ""
        stable_ticks = 0
        while time.time() < deadline and not self._aborted and not self._cancel_current:
            cur_count, current = self._get_page_response_state(page)
            has_new = (cur_count > before_count) or (bool(current) and current != before_last)
            if has_new:
                if current and current == last_text:
                    still_gen = self._is_page_generating(self._page)
                    incomplete = self._looks_incomplete_stream(current)
                    if still_gen or incomplete:
                        stable_ticks = 0
                    else:
                        stable_ticks += 1
                    if stable_ticks >= 4:
                        return current
                else:
                    last_text = current
                    stable_ticks = 0
            time.sleep(0.5)
        return last_text

    def maybe_run_second_brain(self) -> tuple[bool, int]:
        if not self._second_brain.should_trigger() or self._aborted or self._cancel_current:
            return False, 0
        # Полноценный «Второй мозг» в режиме API / Локальной LLM (сжатие истории + сбор новых фактов в memory.json!)
        if self._using_api_engine():
            try:
                from core.memory import load_memory
                from core.prompts import build_second_brain_prompt

                llm = self._ensure_api_llm()
                transcript = "\n".join(
                    f"{'Пользователь' if m.get('role') == 'user' else get_assistant_name()}: {str(m.get('content', ''))[:320]}"
                    for m in llm._history[-28:]
                )
                if not transcript.strip():
                    self._second_brain.reset_buffer()
                    return False, 0
                cur_mem = "\n".join(f"- {f}" for f in load_memory())
                sb_prompt = build_second_brain_prompt(transcript, cur_mem)
                raw_sb = llm.complete_stateless(sb_prompt, timeout=75.0)
                summary = ""
                added = 0
                if raw_sb:
                    m_sum = re.search(r"===SUMMARY===\s*(.*?)(?:===NEW_FACTS===|$)", raw_sb, flags=re.DOTALL | re.IGNORECASE)
                    if m_sum:
                        summary = m_sum.group(1).strip()
                    m_facts = re.search(r"===NEW_FACTS===\s*(.*)", raw_sb, flags=re.DOTALL | re.IGNORECASE)
                    if m_facts:
                        for ln in m_facts.group(1).splitlines():
                            clean_f = ln.strip().lstrip("-•* ").strip()
                            if clean_f and clean_f.lower() not in ("нет", "none", "пусто"):
                                if add_fact(clean_f):
                                    added += 1
                llm.apply_second_brain_summary(summary)
                self._second_brain.reset_buffer()
                print(f"[SecondBrain/API] Сжатие завершено: новых фактов в memory.json = {added}")
                return True, added
            except Exception as e:
                print(f"[SecondBrain/API] Ошибка сжатия: {e}")
                self._second_brain.reset_buffer()
                return False, 0
        if self._context is None:
            self._second_brain.reset_buffer()
            return False, 0

        ok, summary, added = self._second_brain.run_optimization(self._context, self._ask_on_page)
        if not ok or not summary or self._aborted:
            return False, added

        if CHAT_URL_FILE.exists():
            CHAT_URL_FILE.unlink()
        self._page.bring_to_front()
        self._goto_with_retry(DEEPSEEK_URL)
        self._wait_textarea(60.0)
        time.sleep(1.0)
        self._disable_thinking_and_search(self._page)
        self._msg_counter = 0

        seed_prompt = (
            f"{self._build_persona_prompt()}\n\n"
            "[СИСТЕМА — Выжимка из прошлого длинного диалога от Второго мозга. "
            "Продолжай общение естественно, ничего не переспрашивай]:\n"
            f"{summary}\n\n"
            "Коротко подтверди, что всё помнишь (1 фраза)."
        )
        self.send_message(seed_prompt, include_time=True, raw_mode=True, include_memory=False)
        self._save_chat_url()
        return True, added

    # --- Применение команд ---

    def _capture_screen(self) -> Path | None:
        if not self._screen_capturer:
            print("[Screen] screen_capturer не подключён в BrainWorker!")
            return None
        try:
            return self._screen_capturer()
        except Exception as e:
            print(f"[Screen] Ошибка захвата экрана: {e}")
            return None

    def _apply_memory_ops(self, text: str) -> str:
        g_adds = [m.strip() for m in _RE_MEM_GLOBAL_ADD.findall(text) if m.strip()]
        g_dels = [int(i) for i in _RE_MEM_GLOBAL_DEL.findall(text)]
        clean = _RE_MEM_GLOBAL_DEL.sub("", _RE_MEM_GLOBAL_ADD.sub("", text)).strip()
        clean, adds, edits, dels = extract_memory_ops(clean)
        if self.memory_enabled:
            for idx in sorted(set(g_dels), reverse=True):
                delete_global_fact(idx)
            for gf in g_adds:
                add_global_fact(gf)
            for idx, val in edits:
                edit_fact(idx, val)
            if dels:
                delete_facts(dels)
            for fact in adds:
                add_fact(fact)
        return clean

    def _apply_setting_ops(self, text: str) -> tuple[str, list[tuple[bool, str]]]:
        clean, opts = extract_set_opts(text)
        results: list[tuple[bool, str]] = []
        for k, v in opts:
            ok, msg, saved_key, saved_val = apply_agent_setting(k, v)
            results.append((ok, msg))
            if ok and saved_key is not None:
                self._sync_local_setting(saved_key, saved_val)
                if self._setting_changed_cb:
                    try:
                        self._setting_changed_cb(saved_key, saved_val)
                    except Exception:
                        pass
        return clean, results

    def _apply_timers_notes_ops(self, text: str) -> tuple[str, list[tuple[bool, str]], bool]:
        clean, timers, note_adds, note_dones, note_dels, wants_list = extract_timers_notes_ops(text)
        if not is_module_enabled("timers_notes"):
            return clean, [], False

        results: list[tuple[bool, str]] = []
        for dur, lbl in timers:
            results.append(add_timer(dur, lbl))
        for n in note_adds:
            results.append(add_note(n))
        for idx in note_dones:
            results.append(complete_note(idx))
        for idx in sorted(set(note_dels), reverse=True):
            results.append(delete_note(idx))
        return clean, results, wants_list

    def _run_sys_commands(
        self,
        sys_cmds: list[str],
        allow_dangerous: bool = True,
    ) -> tuple[list[tuple[bool, str]], bool, bool, bool, str | None]:
        """Возвращает (results, wants_screen, wants_grid, did_input_action, next_hint)."""
        results: list[tuple[bool, str]] = []
        wants_screen = False
        wants_grid = False
        did_input_action = False
        next_hint: str | None = None
        self._pending_zoom_cell: str | None = None

        for cmd in sys_cmds:
            parts = [p.strip() for p in cmd.split("|", 1)]
            action = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""

            if not allow_dangerous and action in _STRANGER_BLOCKED_ACTIONS:
                print(f"[Security] Заблокирована системная команда «{action}» от чужого собеседника.")
                continue

            if action == "look_screen":
                wants_screen = True
                print("[System] look_screen -> Запрошен просмотр экрана")
                continue
            if action == "screen_grid":
                wants_grid = True
                print("[System] screen_grid -> Запрошен скриншот с сеткой 16x10 (A1..P10)")
                continue
            if action == "screen_zoom":
                self._pending_zoom_cell = arg.strip() or "H5"
                wants_grid = True
                print(f"[System] screen_zoom -> Приближение области {self._pending_zoom_cell}")
                continue
            if action == "click_text":
                if not is_module_enabled("screen_control"):
                    results.append((False, "Включи модуль «Управление мышью по экрану» в Настройках → Модули."))
                    continue
                raw_img = self._capture_screen()
                if not raw_img:
                    results.append((False, "Не удалось сделать скриншот для поиска текста кнопки."))
                    continue
                ok, msg = self._screen_ctrl.click_text_on_image(raw_img, arg)
                results.append((ok, msg))
                if ok:
                    did_input_action = True
                continue
            if action == "next":
                next_hint = arg
                print(f"[System] next -> Повторный шаг ({arg or 'продолжение'})")
                continue
            if action in ("app_exit", "exit", "shutdown"):
                self.pending_shutdown = True
                self.stop_tg_chat_mode()
                results.append((True, "Выключаюсь..."))
                continue
            if action in ("app_restart", "restart"):
                import json as _json
                note = arg or "Перезапустила себя после обновления и готова продолжить."
                try:
                    RESTART_RESUME_FILE.parent.mkdir(parents=True, exist_ok=True)
                    RESTART_RESUME_FILE.write_text(
                        _json.dumps({"task": note, "ts": time.time()}, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception as e_r:
                    print(f"[Restart] Не удалось сохранить restart_resume.json: {e_r}")
                self.pending_restart = note
                self.stop_tg_chat_mode()
                results.append((True, "Перезапускаюсь, через пару секунд вернусь и продолжу!"))
                continue
            if action in ("tg_chat_stop", "tg_stop", "stop_tg", "stop_chat", "chat_stop"):
                self.pending_stop_tg = True
                self.stop_tg_chat_mode()
                results.append((True, "Вышла из режима общения в Telegram."))
                continue
            if action == "google_search":
                if not is_module_enabled("google_search"):
                    results.append((False, "Модуль «Поиск в Google (AI Mode)» выключен в настройках."))
                    continue
                ok, msg = self._sys.execute(cmd)
                print(f"[System] {cmd} -> {msg}")
                results.append((ok, msg))
                continue
            if action in ("mouse_click", "mouse_double", "mouse_right", "type_text", "key_press"):
                if not is_module_enabled("screen_control"):
                    results.append((False, "Включи модуль «Управление мышью по экрану» в Настройках → Модули."))
                    continue
                if not (is_mouse_available() or is_tool_available("screen_click")):
                    results.append((False, "Библиотека pyautogui не установлена (pip install pyautogui)."))
                    continue
                if action == "mouse_click":
                    ok, msg = self._screen_ctrl.click(arg, button="left", clicks=1)
                elif action == "mouse_double":
                    ok, msg = self._screen_ctrl.click(arg, button="left", clicks=2)
                elif action == "mouse_right":
                    ok, msg = self._screen_ctrl.click(arg, button="right", clicks=1)
                elif action == "type_text":
                    ok, msg = self._screen_ctrl.type_text(arg)
                else:
                    ok, msg = self._screen_ctrl.press_key(arg)
                results.append((ok, msg))
                if ok:
                    did_input_action = True
                continue

            if action == "open_settings":
                self.pending_ui_action = "open_settings"
                results.append((True, "Открываю окно настроек!"))
                continue
            if action == "open_guide":
                self.pending_ui_action = "open_guide"
                results.append((True, "Открываю инструкцию!"))
                continue
            if action == "start_game":
                low_g = arg.strip().lower()
                from core.module_manager import is_paid_unlocked
                if any(k in low_g for k in ("пинг", "ping", "pong")):
                    if is_paid_unlocked("game_pingpong"):
                        self.pending_ui_action = "start_game:game_pingpong"
                        results.append((True, "Запускаю Пинг-Понг 90-х!"))
                    else:
                        self.pending_ui_action = "open_settings"
                        results.append((False, "Пинг-Понг ещё не разблокирован — открой Настройки → Модули → Расширенные модули."))
                elif any(k in low_g for k in ("21", "двадцат", "блэк", "блек", "black", "jack")):
                    if is_paid_unlocked("game_blackjack"):
                        self.pending_ui_action = "start_game:game_blackjack"
                        results.append((True, "Запускаю Двадцать одно (21)!"))
                    else:
                        self.pending_ui_action = "open_settings"
                        results.append((False, "Игра «21» ещё не разблокирована — открой Настройки → Модули → Расширенные модули."))
                else:
                    results.append((False, f"Неизвестная мини-игра: {arg}. Доступны: pingpong и blackjack (21)."))
                continue
            if action == "sc_likes":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                lim = int(arg) if arg.isdigit() else 25
                ok_l, err_l, tracks_l, src_l = self._get_sc_likes_tracks(limit=lim)
                if not ok_l:
                    results.append((False, err_l))
                else:
                    listing = "\n".join(f"{i+1}. {t}" for i, (t, _u) in enumerate(tracks_l[:20]))
                    results.append((True, f"__SC_LIKES_LIST__({src_l}, {len(tracks_l)} треков):\n{listing}"))
                continue
            if action == "sc_play_likes":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                ok_l, err_l, tracks_l, _src_l = self._get_sc_likes_tracks(limit=40)
                if not ok_l:
                    results.append((False, err_l))
                    continue
                idx_match = 0
                if arg:
                    needle = arg.strip().lower()
                    for idx_t, (t_name, _t_url) in enumerate(tracks_l):
                        if needle in t_name.lower():
                            idx_match = idx_t
                            break
                if self._sys.sc_player == "chromium" and self._sc_web is not None:
                    t_name, t_url = tracks_l[idx_match]
                    ok_p, msg_p = self._sc_web.play_url(t_url, title=t_name)
                    results.append((ok_p, msg_p))
                else:
                    ok_p, msg_p = self._sys.play_sc_track_list(tracks_l, start_index=idx_match)
                    results.append((ok_p, msg_p))
                continue
            if action == "sc_play" and self._sys.sc_player == "chromium":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                if self._ensure_browser_for_tg():
                    if self._sc_web is None and self._context is not None:
                        self._sc_web = SoundCloudWebClient(self._context)
                    from modules.soundcloud import search_soundcloud
                    title_s, web_url, _stream = search_soundcloud(arg)
                    if web_url and self._sc_web:
                        ok_p, msg_p = self._sc_web.play_url(web_url, title=title_s or arg)
                        results.append((ok_p, msg_p))
                        continue
            if action in ("music_pause", "music_play", "music_next", "music_prev", "music_stop") and self._sys.sc_player == "chromium" and self._sc_web is not None and self._sc_web._page is not None and not self._sc_web._page.is_closed():
                act_short = action.removeprefix("music_")
                ok_c, msg_c = self._sc_web.control_playback(act_short)
                if ok_c:
                    results.append((True, msg_c))
                    continue

            if action == "shell_run":
                from modules.shell_agent import request_shell_command
                ok_s, msg_s, executed_s = request_shell_command(arg)
                results.append((ok_s, f"__LLM_FEEDBACK__{msg_s}" if (ok_s and executed_s and len(msg_s) > 160) else msg_s))
                continue
            if action in ("pc_brightness", "pc_audio_switch", "pc_radio", "pc_power", "workspace", "sort_downloads", "pc_wallpaper"):
                from modules.pc_control import execute_pc_command
                ok_p, msg_p = execute_pc_command(action, arg, sys_ctrl=self._sys)
                results.append((ok_p, msg_p))
                continue
            if action in ("dev_log_watch", "dev_git_diff", "dev_git_push", "dev_github", "dev_code_search", "dev_ports", "dev_tunnel_start", "dev_tunnel_stop"):
                from modules.dev_copilot import execute_dev_command
                ok_d, msg_d, clip_d = execute_dev_command(action, arg)
                if clip_d:
                    self.pending_ui_action = f"copy_text:{clip_d}"
                if ok_d and action in ("dev_git_diff", "dev_code_search"):
                    results.append((True, f"__LLM_FEEDBACK__{msg_d}"))
                else:
                    results.append((ok_d, msg_d))
                continue
            if action in ("briefing", "timeline_query", "cron_add", "cron_list", "cron_del"):
                from modules.proactive_brain import execute_proactive_command
                ok_pr, msg_pr = execute_proactive_command(action, arg)
                results.append((ok_pr, msg_pr))
                continue
            if action == "semantic_search":
                from modules.semantic_memory import execute_semantic_search
                ok_sm, msg_sm = execute_semantic_search(arg)
                results.append((ok_sm, f"__LLM_FEEDBACK__{msg_sm}" if ok_sm else msg_sm))
                continue
            if action == "handsfree_start":
                self.pending_ui_action = "handsfree:start"
                results.append((True, "Включаю Hands-Free голосовой режим!"))
                continue
            if action == "handsfree_stop":
                self.pending_ui_action = "handsfree:stop"
                results.append((True, "Выключаю Hands-Free голосовой режим."))
                continue
            if action == "region_capture":
                mode_rc = arg.strip().lower() if arg.strip().lower() in ("ask", "ocr", "translate") else "ask"
                self.pending_ui_action = f"region_capture:{mode_rc}"
                results.append((True, "Выдели нужную область экрана мышкой!"))
                continue
            if action == "quick_translate":
                from modules.screen_ocr_tools import quick_translate_text
                ok_tr, msg_tr = quick_translate_text(arg)
                results.append((ok_tr, msg_tr))
                continue
            if action == "summarize_url":
                from modules.web_summarizer import extract_url_content_for_summary
                ok_su, msg_su = extract_url_content_for_summary(arg)
                results.append((ok_su, msg_su))
                continue
            if action in ("calendar_check", "mail_check", "tg_rule_set", "tg_rule_list"):
                from modules.comm_hub import execute_comm_command
                ok_cm, msg_cm = execute_comm_command(action, arg)
                results.append((ok_cm, msg_cm))
                continue
            if action == "hud_toggle":
                low_h = arg.strip().lower()
                act_h = "hud:hide" if low_h in ("off", "0", "false", "выкл", "скрой") else "hud:show"
                self.pending_ui_action = act_h
                results.append((True, "Скрыла JARVIS HUD." if act_h == "hud:hide" else "Включила JARVIS HUD!"))
                continue
            try:
                from modules.agent_planner import tool_registry
                if tool_registry.has_tool(action):
                    ok_dt, msg_dt = tool_registry.execute_tool(action, arg)
                    results.append((ok_dt, msg_dt))
                    continue
            except Exception:
                pass

            if action == "sc_play" and not is_module_enabled("soundcloud"):
                results.append((False, "Модуль SoundCloud выключен в настройках."))
                continue
            if action == "open_vscode" and not is_tool_available("vscode"):
                results.append((False, "VS Code отключён в настройках ПК."))
                continue

            ok, msg = self._sys.execute(cmd)
            print(f"[System] {cmd} -> {msg}")
            results.append((ok, msg))

        return results, wants_screen, wants_grid, did_input_action, next_hint

    # --- Основная обработка ответов ---

    def _handle_reply(
        self,
        raw_text: str,
        steps_left: int = 5,
        allow_more_retry: bool = True,
    ) -> tuple[str, str]:
        is_silent = bool(_RE_SILENT.search(raw_text))
        emotion, clean_text = parse_emotion(_RE_SILENT.sub("", raw_text))

        clean_text = self._apply_memory_ops(clean_text)
        clean_text, opt_results = self._apply_setting_ops(clean_text)
        clean_text, tn_results, wants_note_list = self._apply_timers_notes_ops(clean_text)

        clean_text, sys_cmds = extract_sys_commands(clean_text)
        if sys_cmds:
            print(f"[Cmd] SYS_CMD -> {sys_cmds}")
        sys_results, wants_screen, wants_grid, did_input_action, next_hint = self._run_sys_commands(sys_cmds)

        all_results = opt_results + tn_results + sys_results

        # После клика мышкой даём интерфейсу ПК 0.9 сек среагировать перед проверочным скриншотом
        if did_input_action and (wants_screen or wants_grid):
            time.sleep(0.9)

        # Планировщик Agent Loop ([PLAN_START] / [PLAN_DONE]) и песочница инструментов ([TOOL_CREATE])
        for m_ps in list(_RE_PLAN_START.finditer(clean_text)):
            try:
                from modules.agent_planner import agent_planner
                _ok_p, st_p = agent_planner.start_plan(m_ps.group(1))
                if self._interim_cb:
                    self._interim_cb("idea", st_p)
            except Exception:
                pass
        clean_text = _RE_PLAN_START.sub("", clean_text).strip()

        for m_pd in list(_RE_PLAN_DONE.finditer(clean_text)):
            try:
                from modules.agent_planner import agent_planner
                _ok_d, st_d, _done = agent_planner.mark_step_done(int(m_pd.group(1)), m_pd.group(2) or "")
                if self._interim_cb and not _done:
                    self._interim_cb("wink", st_d)
            except Exception:
                pass
        clean_text = _RE_PLAN_DONE.sub("", clean_text).strip()

        for m_tc in list(_RE_TOOL_CREATE.finditer(clean_text)):
            try:
                from modules.agent_planner import tool_registry
                _ok_t, msg_t = tool_registry.register_generated_tool(m_tc.group(1), m_tc.group(2), m_tc.group(3))
                clean_text = f"{clean_text}\n({msg_t})" if clean_text else msg_t
            except Exception as e_t:
                clean_text = f"{clean_text}\n(Ошибка создания инструмента: {e_t})" if clean_text else str(e_t)
        clean_text = _RE_TOOL_CREATE.sub("", clean_text).strip()

        # Возврат данных на осмысление в LLM (суммаризатор YouTube/статей, git diff, поиск кода, семантика)
        for ok_r, msg_r in list(sys_results):
            if ok_r and msg_r.startswith("__SUMMARY_READY__") and steps_left > 0:
                body_s = msg_r.removeprefix("__SUMMARY_READY__")
                return self.send_message(
                    f"[СИСТЕМА — Извлечённый текст для выжимки. Поставь [EXPLAIN] и сделай чёткую структурированную выжимку главных тезисов на русском]:\n{body_s}",
                    include_time=False,
                    steps_left=steps_left - 1,
                    include_memory=False,
                )
            if ok_r and msg_r.startswith("__LLM_FEEDBACK__") and steps_left > 0:
                body_f = msg_r.removeprefix("__LLM_FEEDBACK__")
                return self.send_message(
                    f"[СИСТЕМА — Результат инструмента]:\n{body_f}\nОтветь пользователю по этим данным (используй [EXPLAIN] для подробного разбора).",
                    include_time=False,
                    steps_left=steps_left - 1,
                    include_memory=False,
                )

        # Если запросили список Избранного SoundCloud — возвращаем список треков модели на осмысление
        for ok_r, msg_r in list(sys_results):
            if ok_r and msg_r.startswith("__SC_LIKES_LIST__") and steps_left > 0:
                clean_listing = msg_r.removeprefix("__SC_LIKES_LIST__")
                return self.send_message(
                    f"[СИСТЕМА — Избранное (лайки) пользователя в SoundCloud {clean_listing}\n"
                    "Расскажи пользователю, какие треки ты видишь в его Избранном, или включи нужный через [SYS_CMD: sc_play_likes | название].]",
                    include_time=False,
                    steps_left=steps_left - 1,
                    include_memory=False,
                )

        if wants_note_list and steps_left > 0:
            notes_block = format_notes_block(only_active=False)
            return self.send_message(
                f"[СИСТЕМА — Актуальные заметки]:\n{notes_block}\nОтветь пользователю по этому списку.",
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        if wants_grid and steps_left > 0:
            interim = _RE_CLEAN_TAGS.sub("", clean_text).strip()
            if interim and self._interim_cb:
                self._interim_cb(emotion, interim)
            raw_img = self._capture_screen()
            zoom_cell = getattr(self, "_pending_zoom_cell", None)
            self._pending_zoom_cell = None
            if zoom_cell and raw_img:
                grid_img, z_msg = self._screen_ctrl.draw_zoom_on_image(raw_img, zoom_cell)
                if not grid_img:
                    return "sad", z_msg
                return self.send_message(
                    f"[СИСТЕМА: {z_msg} Микросетка Z:A1..Z:H6 прикреплена. "
                    "Кликни точно по нужной микроячейке: [SYS_CMD: mouse_click | Z:D3] и добавь [SYS_CMD: look_screen].]",
                    include_time=False,
                    image_path=str(grid_img),
                    steps_left=steps_left - 1,
                    include_memory=False,
                )
            grid_img = self._screen_ctrl.draw_grid_on_image(raw_img) if raw_img else None
            if not grid_img:
                return "sad", "Не получилось сделать скриншот с сеткой..."
            action_report = "; ".join(msg for _, msg in sys_results)
            prefix = f"Выполнено: {action_report}. " if action_report else ""
            return self.send_message(
                f"[СИСТЕМА: {prefix}Скриншот с точной сеткой 16×10 (A1..P10, шкала 0..1000 по краям) прикреплён. "
                "Если на кнопке есть чёткая надпись — лучше используй [SYS_CMD: click_text | надпись]. "
                "Для мелкой кнопки сначала приблизь область: [SYS_CMD: screen_zoom | ячейка], либо укажи ячейку с подзоной "
                "(E4.1..E4.9, где 1=верх-лево, 5=центр, 9=низ-право) или координаты 0..1000: [SYS_CMD: mouse_click | 520, 340]. "
                "Добавь [SYS_CMD: look_screen], чтобы проверить результат (красный крестик покажет точку клика).]",
                include_time=False,
                image_path=str(grid_img),
                steps_left=steps_left - 1,
                include_memory=False,
            )

        if wants_screen and steps_left > 0:
            interim = _RE_CLEAN_TAGS.sub("", clean_text).strip()
            if interim and self._interim_cb:
                self._interim_cb(emotion, interim)
            img_path = self._capture_screen()
            if not img_path:
                return "sad", "Не получилось сделать скриншот экрана..."
            action_report = "; ".join(msg for _, msg in sys_results)
            prefix = f"После действия ({action_report}) сделан контрольный скриншот. " if action_report else ""
            return self.send_message(
                f"[СИСТЕМА: {prefix}Скриншот прикреплён. Проверь результат на экране: "
                "если всё получилось — ответь пользователю; если нужно кликнуть ещё раз — вызови [SYS_CMD: screen_grid].]",
                include_time=False,
                image_path=str(img_path),
                steps_left=steps_left - 1,
                include_memory=False,
            )

        # Полный анализ переписки Telegram (только текст, без медиа и файлов)
        clean_text, tg_hist = extract_tg_history(clean_text)
        if tg_hist and steps_left > 0:
            chat_name, hist_limit, hist_task = tg_hist
            if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_full_history")):
                return "shy", "Включи модули Telegram и «Анализ всей переписки Telegram» в настройках!"
            if self._ensure_browser_for_tg() and not self._aborted and not self._cancel_current:
                print(f"[Cmd] TG_HISTORY -> «{chat_name}» (лимит={hist_limit or 'все'})")
                ok, err, lines = self._tg.read_full_chat_history(chat_name, limit=hist_limit)
                if not ok:
                    return "sad", err
                followup = format_full_history_prompt(chat_name, lines, user_task=hist_task)
                return self.send_message(
                    followup,
                    include_time=False,
                    steps_left=steps_left - 1,
                    include_memory=False,
                    include_hints=False,
                )

        # Чтение чатов Telegram
        clean_text, tg_read = extract_tg_read(clean_text)

        if not tg_read and steps_left > 0:
            more_m = _RE_TG_MORE.search(clean_text)
            if more_m:
                limit = max(1, min(500, int(more_m.group(1))))
                clean_text = (clean_text[:more_m.start()] + clean_text[more_m.end():]).strip()
                quoted = _RE_QUOTED.search(clean_text)
                if quoted:
                    tg_read = (quoted.group(1).strip(), limit)
                elif allow_more_retry:
                    return self.send_message(
                        "[СИСТЕМА: Укажи чат строго как [TG_READ: Название чата | кол-во].]",
                        include_time=False,
                        steps_left=steps_left,
                        allow_more_retry=False,
                        include_memory=False,
                    )

        if tg_read and steps_left > 0:
            chat_name, limit = tg_read
            if not (self.tg_enabled and is_module_enabled("telegram")):
                return "shy", "У меня сейчас выключен модуль Telegram — включи его в настройках!"
            if self._tg and not self._aborted and not self._cancel_current:
                ok, err, lines = self._tg.read_chat_messages(chat_name, limit=limit)
                if not ok:
                    return "sad", err
                history_block = "\n".join(lines) if lines else "(нет текстовых сообщений)"
                followup = (
                    f"[Чат «{chat_name}», {len(lines)} сообщ.]:\n{history_block}\n"
                    "Выполни следующий шаг или ответь пользователю."
                )
                return self.send_message(
                    followup,
                    include_time=False,
                    steps_left=steps_left - 1,
                    include_memory=False,
                )

        for ok, msg in all_results:
            if not ok:
                clean_text = f"{clean_text}\n({msg})" if clean_text else msg
            elif not clean_text:
                clean_text = msg

        clean_text, chat_start = extract_tg_chat_start(clean_text)
        if chat_start:
            self.pending_chat_start = chat_start

        # Поддержка [TG_SAY] и [TG_SAY_RAW] прямо из основного чата, если активен чат Telegram (фикс 1txt.txt!)
        clean_text, direct_says_raw = extract_tg_say_raw(clean_text)
        clean_text, direct_says = extract_tg_say(clean_text)
        if (direct_says or direct_says_raw) and self._tg and self.tg_enabled and is_module_enabled("telegram"):
            self._emit_lamp("red")
            for s_txt in direct_says_raw:
                ok_s, err_s = self._tg.send_to_current_chat(s_txt.strip())
                if not ok_s:
                    clean_text = f"{clean_text}\n({err_s})" if clean_text else err_s
            for s_txt in direct_says:
                ok_s, err_s = self._tg.send_to_current_chat(self._format_tg_text(s_txt))
                if not ok_s:
                    clean_text = f"{clean_text}\n({err_s})" if clean_text else err_s

        # Поддержка отправки одного или МНОГИХ сообщений в Telegram (включая [TG_SEND_RAW] без тега!)
        clean_text, tg_cmds_all = extract_tg_commands_all(clean_text, max_items=25)
        if tg_cmds_all and not chat_start:
            if not (self.tg_enabled and is_module_enabled("telegram")):
                return "shy", "У меня сейчас выключен модуль Telegram — включи его в настройках!"
            if self._ensure_browser_for_tg():
                self._emit_lamp("red")
                sent_cnt = 0
                last_chat = ""
                last_msg = ""
                is_multi = len(tg_cmds_all) > 1
                for idx_m, (chat_name, msg_text, is_raw) in enumerate(tg_cmds_all):
                    if self._aborted or self._cancel_current:
                        break
                    outgoing = msg_text.strip() if is_raw else self._format_tg_text(msg_text)
                    if idx_m > 0 and chat_name.lower() == last_chat.lower():
                        ok, status_msg = self._tg.send_to_current_chat(outgoing, human_typing=is_multi)
                    else:
                        ok, status_msg = self._tg.send_message(chat_name, outgoing, human_typing=is_multi)
                    print(f"[Telegram] {status_msg}")
                    if not ok:
                        return "sad", status_msg
                    sent_cnt += 1
                    last_chat = chat_name
                    last_msg = msg_text
                    if is_multi and idx_m < len(tg_cmds_all) - 1:
                        # Антибан-пауза при серийной отправке (имитация живого человека)
                        pause = random.uniform(3.8, 6.2) if ((idx_m + 1) % 5 == 0) else random.uniform(1.6, 3.4)
                        time.sleep(pause)
                if sent_cnt == 1:
                    report = f"(Написала в ТГ → {last_chat}: «{last_msg}»)"
                else:
                    report = f"(Отправила {sent_cnt} сообщ. в ТГ → {last_chat})"
                if not clean_text:
                    clean_text = report
                elif last_chat.lower() not in clean_text.lower():
                    clean_text = f"{clean_text}\n{report}"

        # Чтение файла с ПК и передача содержимого DeepSeek ([FILE_READ: файл])
        m_fread = _RE_FILE_READ.search(clean_text)
        if m_fread and steps_left > 0:
            q_fr = m_fread.group(1).strip()
            clean_text = _RE_FILE_READ.sub("", clean_text).strip()
            self._emit_lamp("red")
            ok_fr, content_fr, _fpath = read_file_for_llm(q_fr)
            if not ok_fr:
                return "sad", content_fr
            return self.send_message(
                f"[СИСТЕМА — Содержимое файла с ПК]:\n{content_fr}\nПроанализируй файл и ответь пользователю.",
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        # Модуль управления файлами: [FILE_FIND], [FILE_REPLACE], [FILE_MOVE]
        m_ff = _RE_FILE_FIND.search(clean_text)
        if m_ff and steps_left > 0:
            q_ff = m_ff.group(1).strip()
            clean_text = _RE_FILE_FIND.sub("", clean_text).strip()
            cands = search_files_on_pc(q_ff, max_results=6)
            for p_f, _sc in cands[:3]:
                remember_file_path(p_f, p_f.name, also_memory=False)
            listing = format_candidates_for_llm(q_ff, cands)
            return self.send_message(
                f"[СИСТЕМА — Поиск файлов]:\n{listing}\nОтветь пользователю или выполни нужную команду.",
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        for m_fr in list(_RE_FILE_REPLACE.finditer(clean_text)):
            ok_r, msg_r = request_file_replace(m_fr.group(1), m_fr.group(2), m_fr.group(3))
            clean_text = f"{clean_text}\n{msg_r}" if clean_text else msg_r
        clean_text = _RE_FILE_REPLACE.sub("", clean_text).strip()

        for m_fm in list(_RE_FILE_MOVE.finditer(clean_text)):
            ok_m, msg_m = request_file_move(m_fm.group(1), m_fm.group(2))
            clean_text = f"{clean_text}\n{msg_m}" if clean_text else msg_m
        clean_text = _RE_FILE_MOVE.sub("", clean_text).strip()

        for m_dc in list(_RE_DIR_CREATE.finditer(clean_text)):
            _ok_d, msg_d = create_directory(m_dc.group(1))
            clean_text = f"{clean_text}\n{msg_d}" if clean_text else msg_d
        clean_text = _RE_DIR_CREATE.sub("", clean_text).strip()

        for m_fw in list(_RE_FILE_WRITE.finditer(clean_text)):
            _ok_w, msg_w = request_file_write(m_fw.group(1), m_fw.group(2))
            clean_text = f"{clean_text}\n{msg_w}" if clean_text else msg_w
        clean_text = _RE_FILE_WRITE.sub("", clean_text).strip()

        m_sm = _RE_SELF_MOD_REQ.search(clean_text)
        if m_sm and steps_left > 0:
            task_desc = m_sm.group(1).strip()
            clean_text = _RE_SELF_MOD_REQ.sub("", clean_text).strip()
            if not is_self_mod_enabled():
                return "shy", "Создание собственных модулей выключено в Настройках → Файлы и пути."
            self._emit_lamp("red")
            mod_prompt = build_self_mod_instruction_prompt(task_desc)
            chat_mode = get_self_mod_chat_mode()
            raw_mod_reply = ""
            if chat_mode == "separate" and not self._using_api_engine() and self._context is not None:
                print("[SelfMod] Открываю отдельную вкладку DeepSeek для генерации модуля...")
                mod_page = None
                try:
                    mod_page = self._context.new_page()
                    mod_page.goto(DEEPSEEK_URL, wait_until="domcontentloaded", timeout=45_000)
                    raw_mod_reply = self._ask_on_page(mod_page, mod_prompt)
                except Exception as e:
                    return "sad", f"Не удалось открыть отдельную вкладку для создания модуля: {e}"
                finally:
                    if mod_page is not None:
                        try:
                            mod_page.close()
                        except Exception:
                            pass
            else:
                _e, raw_mod_reply = self.send_message(
                    mod_prompt,
                    include_time=False,
                    raw_mode=True,
                    include_memory=False,
                    include_hints=False,
                )
            ok_sm, msg_sm = create_self_module_from_llm_output(raw_mod_reply)
            return ("happy" if ok_sm else "sad"), msg_sm

        # Модуль Obsidian: [OBS_ADD], [OBS_READ], [OBS_OPEN]
        for m_oa in list(_RE_OBS_ADD.finditer(clean_text)):
            _ok_o, msg_o = append_or_create_note(m_oa.group(1), m_oa.group(2))
            clean_text = f"{clean_text}\n({msg_o})" if clean_text else msg_o
        clean_text = _RE_OBS_ADD.sub("", clean_text).strip()

        for m_oo in list(_RE_OBS_OPEN.finditer(clean_text)):
            _ok_o, msg_o = open_note_in_obsidian(m_oo.group(1))
            clean_text = f"{clean_text}\n({msg_o})" if clean_text else msg_o
        clean_text = _RE_OBS_OPEN.sub("", clean_text).strip()

        m_or = _RE_OBS_READ.search(clean_text)
        if m_or and steps_left > 0:
            q_or = m_or.group(1).strip()
            clean_text = _RE_OBS_READ.sub("", clean_text).strip()
            ok_r, content_r = read_note(q_or)
            if not ok_r:
                return "sad", content_r
            return self.send_message(
                f"[СИСТЕМА — Заметка из Obsidian]:\n{content_r}\nОтветь пользователю на основе этой заметки.",
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        clean_text, tg_voice = extract_tg_voice(clean_text)
        if tg_voice:
            chat_name, voice_text = tg_voice
            if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_voice")):
                return "shy", "Включи модули Telegram и «Голосовые в Telegram (MP3)» в настройках!"
            if self._tg and self._voice_synth_cb:
                mp3_path, synth_msg = self._voice_synth_cb(voice_text, emotion)
                if not mp3_path:
                    return "sad", synth_msg
                ok, status_msg = self._tg.send_audio_file(mp3_path, chat_name=chat_name)
                try:
                    mp3_path.unlink(missing_ok=True)
                except Exception:
                    pass
                if not ok:
                    return "sad", status_msg
                report = f"(Отправила голосовое MP3 → {chat_name})"
                clean_text = f"{clean_text}\n{report}" if clean_text else report

        # Поиск файлов на ПК для отправки в Telegram (модель сама посмотрит список и выберет нужный)
        clean_text, tg_file_find = extract_tg_file_find(clean_text)
        if tg_file_find and steps_left > 0:
            if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_files")):
                return "shy", "Включи модули Telegram и «Отправка файлов в Telegram» в настройках!"
            print(f"[Cmd] TG_FILE_FIND -> «{tg_file_find}»")
            candidates = search_files_on_pc(tg_file_find, max_results=8)
            listing = format_candidates_for_llm(tg_file_find, candidates)
            return self.send_message(
                f"[СИСТЕМА — Поиск файлов на ПК]:\n{listing}\n"
                "Выбери подходящий файл и отправь его командой [TG_FILE: ИмяЧата | полный_путь] "
                "(или уточни у пользователя, если ничего подходящего нет).",
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        # Отправка одного или НЕСКОЛЬКИХ файлов с ПК в Telegram за раз!
        clean_text, tg_files_all = extract_tg_files_all(clean_text, max_items=10)
        if tg_files_all:
            if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_files")):
                return "shy", "Включи модули Telegram и «Отправка файлов в Telegram» в настройках!"
            if self._ensure_browser_for_tg() and self._tg:
                self._emit_lamp("red")
                sent_names: list[str] = []
                last_chat_f = ""
                for idx_f, (chat_name, file_query) in enumerate(tg_files_all):
                    if self._aborted or self._cancel_current:
                        break
                    print(f"[Cmd] TG_FILE ({idx_f + 1}/{len(tg_files_all)}) -> чат «{chat_name}», запрос «{file_query}»")
                    candidates = search_files_on_pc(file_query, max_results=6)
                    if not candidates:
                        return "sad", f"Не нашла на ПК файл «{file_query}» — подскажи точное название или папку!"
                    best_path, best_score = candidates[0]
                    ambiguous = (
                        len(tg_files_all) == 1
                        and len(candidates) > 1
                        and best_score < 50
                        and (best_score - candidates[1][1]) < 8
                        and steps_left > 0
                    )
                    if ambiguous:
                        listing = format_candidates_for_llm(file_query, candidates)
                        return self.send_message(
                            f"[СИСТЕМА — Найдено несколько файлов для чата «{chat_name}»]:\n{listing}\n"
                            f"Выбери самый подходящий и отправь строго командой [TG_FILE: {chat_name} | полный_путь].",
                            include_time=False,
                            steps_left=steps_left - 1,
                            include_memory=False,
                        )
                    target_ch = None if (idx_f > 0 and chat_name.lower() == last_chat_f.lower()) else chat_name
                    ok, status_msg = self._tg.send_file(best_path, chat_name=target_ch)
                    if not ok:
                        return "sad", status_msg
                    sent_names.append(best_path.name)
                    last_chat_f = chat_name
                    if idx_f < len(tg_files_all) - 1:
                        time.sleep(1.2)
                if sent_names:
                    if len(sent_names) == 1:
                        report = f"(Отправила файл «{sent_names[0]}» → {last_chat_f})"
                    else:
                        report = f"(Отправила {len(sent_names)} файла в {last_chat_f}: {', '.join(sent_names)})"
                    clean_text = f"{clean_text}\n{report}" if clean_text else report

        clean_text = clean_deepseek_citations(_RE_ANY_EMOTION.sub("", _RE_CLEAN_TAGS.sub("", clean_text)))

        if next_hint is not None and steps_left > 0 and not self._aborted and not self._cancel_current:
            self._emit_lamp("yellow")
            if clean_text and self._interim_cb:
                self._interim_cb(emotion, clean_text)
            next_prompt = (
                f"[Следующий шаг: {next_hint}]"
                if next_hint
                else "[Следующий шаг: продолжи мысль, проверь результат или выполни действие.]"
            )
            return self.send_message(
                next_prompt,
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        if is_silent:
            return emotion, ""
        return emotion, clean_text

    # --- Режим общения в Telegram ---

    def _is_incoming_from_owner(self, incoming_messages: list[str] | None, history: list[str]) -> bool:
        if incoming_messages:
            return any(msg.startswith("Пользователь:") for msg in incoming_messages)
        if self._tg:
            return self._tg.last_poll_from_owner
        if history:
            return history[-1].startswith("Пользователь:")
        return True

    def reply_in_tg_chat(
        self,
        chat_name: str,
        incoming_messages: list[str] | None = None,
        history_override: list[str] | None = None,
        extra_context: str = "",
        image_path: str | None = None,
        steps_left: int = 4,
    ) -> tuple[str, str]:
        is_top_call = (image_path is None and not extra_context)
        if self._tg and not self._tg._active_chat:
            return "neutral", ""
        is_first_in_chat = is_top_call and (self._tg_rules_chat != chat_name)

        if history_override is not None:
            history = history_override
        elif self._tg:
            lim = min(10, self.tg_history_limit) if is_first_in_chat else 4
            history = self._tg.get_recent_history(limit=lim)
        else:
            history = []

        from_owner = self._is_incoming_from_owner(incoming_messages, history)
        access_mode = get_access_mode()
        owner_only = is_owner_only_mode()
        allow_commands = from_owner or (not owner_only)

        history_block = "\n".join(history) if history else "(пусто)"
        focus = f"Новое: «{' / '.join(incoming_messages)}»." if incoming_messages else ""
        try:
            from modules.comm_hub import get_tg_contact_style_hint
            c_style = get_tg_contact_style_hint(chat_name)
            if c_style:
                extra_context = (extra_context + "\n" if extra_context else "") + c_style
        except Exception:
            pass
        if from_owner and incoming_messages and any(is_secret_instruction_request(m) for m in incoming_messages):
            extra_context = (extra_context + '\n\n' if extra_context else '') + build_secret_instruction_block()

        suggest_inline = False
        send_full_rules = is_first_in_chat
        if is_top_call:
            if is_first_in_chat:
                self._tg_rules_chat = chat_name
                self._tg_msg_counter = 1
            else:
                self._tg_msg_counter += 1
                if self._tg_msg_counter % max(2, self.remind_every) == 0:
                    send_full_rules = True

            self._tg_inline_countdown -= 1
            if self._tg_inline_countdown <= 0:
                suggest_inline = True
                self._tg_inline_countdown = random.randint(TG_INLINE_MIN_MSGS, TG_INLINE_MAX_MSGS)

        prompt = build_tg_chat_prompt(
            chat_name=chat_name,
            history_block=history_block,
            focus=focus,
            extra_context=extra_context,
            image_path=image_path,
            send_full_rules=send_full_rules,
            suggest_inline=suggest_inline,
            steps_left=steps_left,
            from_owner=from_owner,
            access_mode=access_mode,
        )

        emotion, reply = self.send_message(
            prompt,
            include_time=is_top_call,
            image_path=image_path,
            raw_mode=True,
            include_memory=is_top_call,
        )
        if not reply or self._aborted or self._cancel_current:
            return "neutral", ""

        if _RE_SKIP.match(reply):
            print(f"[TG Chat] Решила не отвечать в «{chat_name}».")
            return "neutral", ""

        # Жёсткая защита прав доступа на уровне исполнения команд
        if allow_commands:
            clean_reply = self._apply_memory_ops(reply) if from_owner else extract_memory_ops(reply)[0]
            clean_reply, opt_results = self._apply_setting_ops(clean_reply) if from_owner else (extract_set_opts(clean_reply)[0], [])
            clean_reply, tn_results, wants_note_list = self._apply_timers_notes_ops(clean_reply)
            clean_reply, sys_cmds = extract_sys_commands(clean_reply)
            sys_results, wants_screen, wants_grid, did_input_action, next_hint = self._run_sys_commands(
                sys_cmds,
                allow_dangerous=from_owner,
            )
        else:
            # Режим «Только хозяин» и сообщение не от хозяина: вырезаем все системные/память/настройки теги
            clean_reply = extract_memory_ops(reply)[0]
            clean_reply = extract_set_opts(clean_reply)[0]
            clean_reply = extract_timers_notes_ops(clean_reply)[0]
            clean_reply, blocked_cmds = extract_sys_commands(clean_reply)
            if blocked_cmds:
                print(f"[Security] Режим «Только хозяин»: проигнорированы команды {blocked_cmds} от собеседника.")
            opt_results, tn_results, wants_note_list = [], [], False
            sys_results, wants_screen, wants_grid, did_input_action, next_hint = [], False, False, False, None

        if did_input_action and (wants_screen or wants_grid):
            time.sleep(0.9)

        step_notes: list[str] = [f"Команда: {msg}" for _, msg in (opt_results + tn_results + sys_results)]
        if wants_note_list:
            step_notes.append(format_notes_block(only_active=False))

        # Поддержка продления таймера режима общения прямо из чата ([TG_CHAT_START: чат | 10])
        clean_reply, tg_chat_ext = extract_tg_chat_start(clean_reply)
        if tg_chat_ext and allow_commands:
            ext_chat, ext_min = tg_chat_ext
            self.pending_chat_start = (ext_chat or chat_name, ext_min or 10)
            step_notes.append(f"Таймер общения в «{ext_chat or chat_name}» установлен на {ext_min or 10} мин.")
            print(f"[TG Chat] Продление режима общения -> «{ext_chat or chat_name}» на {ext_min or 10} мин")

        clean_reply, tg_hist = extract_tg_history(clean_reply)
        clean_reply, tg_read = extract_tg_read(clean_reply)
        if not tg_read:
            more_m = _RE_TG_MORE.search(clean_reply)
            if more_m:
                clean_reply = (clean_reply[:more_m.start()] + clean_reply[more_m.end():]).strip()
                tg_read = (chat_name, max(10, min(500, int(more_m.group(1)))))

        clean_reply, tg_send = extract_tg_command(clean_reply)
        clean_reply, tg_says_raw = extract_tg_say_raw(clean_reply)
        clean_reply, tg_says = extract_tg_say(clean_reply)
        clean_reply, tg_inlines = extract_tg_inline(clean_reply)
        clean_reply, tg_voice_says = extract_tg_voice_say(clean_reply)

        sent_summaries: list[str] = []
        will_fetch_more = bool(steps_left > 0 and (tg_hist or tg_read or wants_screen or wants_grid or wants_note_list))

        # 1. Сначала выполняем [TG_SEND] в другой чат и возвращаемся обратно в chat_name!
        if tg_send and self._tg and not self._aborted and not self._cancel_current:
            target_send, msg_text = tg_send
            if target_send.lower() != chat_name.lower():
                if from_owner:
                    ok, status_msg = self._tg.send_message(
                        target_send, self._format_tg_text(msg_text), return_to=chat_name
                    )
                    print(f"[Telegram] {status_msg}")
                    step_notes.append(f"Отправка в «{target_send}»: {status_msg}")
                    time.sleep(0.5)
            else:
                ok, _ = self._tg.send_to_current_chat(self._format_tg_text(msg_text))
                if ok:
                    sent_summaries.append(msg_text)

        # 2. Отправляем [TG_SAY] в текущий чат (если прямо сейчас не идёт промежуточный шаг выгрузки истории/скрина — иначе будет двойной ответ!)
        if tg_says and not will_fetch_more and self._tg and not self._aborted and not self._cancel_current:
            # Объединяем несколько [TG_SAY] в одно аккуратное сообщение, чтобы не было дублей
            merged_say = "\n".join(s.strip() for s in tg_says if s.strip())
            if merged_say:
                time.sleep(random.uniform(0.7, 1.5))
                r_mid = getattr(self._tg, "_reply_target_mid", 0)
                ok, err = self._tg.send_to_current_chat(self._format_tg_text(merged_say), reply_to_mid=r_mid)
                if ok:
                    self._tg._reply_target_mid = 0
                if ok:
                    sent_summaries.append(merged_say)
                    step_notes.append(f"Отправлено в чат: «{merged_say}».")
                else:
                    step_notes.append(f"Ошибка отправки: {err}")

        if tg_says_raw and not will_fetch_more and self._tg and not self._aborted and not self._cancel_current:
            merged_raw = "\n".join(s.strip() for s in tg_says_raw if s.strip())
            if merged_raw:
                time.sleep(random.uniform(0.6, 1.2))
                r_mid = getattr(self._tg, "_reply_target_mid", 0)
                ok, err = self._tg.send_to_current_chat(merged_raw, reply_to_mid=r_mid)
                if ok:
                    self._tg._reply_target_mid = 0
                if ok:
                    sent_summaries.append(merged_raw)
                    step_notes.append(f"Отправлено без тега: «{merged_raw}».")
                else:
                    step_notes.append(f"Ошибка отправки: {err}")

        if tg_inlines and self._tg and not self._aborted and not self._cancel_current:
            for inline_cmd in tg_inlines:
                ok, msg = self._tg.send_inline_query(inline_cmd)
                step_notes.append(msg)
                if ok:
                    sent_summaries.append(f"[{inline_cmd}]")

        if (
            tg_voice_says
            and is_module_enabled("tg_voice")
            and self._tg
            and self._voice_synth_cb
            and not self._aborted
            and not self._cancel_current
        ):
            for v_text in tg_voice_says:
                mp3_path, synth_msg = self._voice_synth_cb(v_text, emotion)
                if mp3_path:
                    ok, msg = self._tg.send_audio_file(mp3_path)
                    try:
                        mp3_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    step_notes.append(msg)
                    if ok:
                        sent_summaries.append("[Голосовое MP3]")
                else:
                    step_notes.append(synth_msg)

        # Авто-подстраховка: если пообещала «сейчас гляну/уточню/проверю» и ничего не запрашивала, но забыла next
        if (
            next_hint is None
            and not will_fetch_more
            and steps_left > 0
            and tg_says
            and any(_RE_PROMISE_CHECK.search(s) for s in tg_says)
        ):
            next_hint = "Ты только что пообещала уточнить/проверить информацию — дай точный ответ в чат через [TG_SAY: ...]."
            print("[TG Chat] Авто-next: обнаружено обещание уточнить информацию.")

        # Защита от двойного ответа: если полноценный ответ уже отправлен в чат и модель просто по инерции дописала [SYS_CMD: next], отменяем повторный шаг
        if (
            sent_summaries
            and next_hint is not None
            and not will_fetch_more
            and not any(_RE_PROMISE_CHECK.search(s) for s in sent_summaries)
        ):
            print(f"[TG Chat] Отменён лишний next ({next_hint}) — ответ в чат уже отправлен.")
            next_hint = None

        stopping = self.pending_stop_tg or self.pending_shutdown

        if not stopping and allow_commands and (wants_screen or wants_grid) and steps_left > 0:
            time.sleep(0.3)
            img_path = self._capture_screen()
            if wants_grid and img_path:
                img_path = self._screen_ctrl.draw_grid_on_image(img_path)
            if img_path:
                merged_ctx = "\n".join(p for p in (extra_context, *step_notes) if p).strip()
                return self.reply_in_tg_chat(
                    chat_name,
                    incoming_messages=incoming_messages,
                    history_override=history,
                    extra_context=merged_ctx,
                    image_path=str(img_path),
                    steps_left=steps_left - 1,
                )

        if not stopping and tg_hist and steps_left > 0 and self._tg and is_module_enabled("tg_full_history"):
            target_chat, hist_limit, hist_task = tg_hist
            same_chat = (target_chat.lower() == chat_name.lower())
            if same_chat or from_owner:
                print(f"[TG Chat] TG_HISTORY -> «{target_chat}» (лимит={hist_limit or 'все'})")
                ok, err, lines = self._tg.read_full_chat_history(
                    target_chat,
                    limit=hist_limit,
                    return_to=None if same_chat else chat_name,
                    scroll_back_to_bottom=True,
                )
                if ok:
                    step_notes.append(format_full_history_prompt(target_chat, lines, user_task=hist_task))
                else:
                    step_notes.append(f"Не удалось выгрузить переписку «{target_chat}»: {err}")
                merged_ctx = "\n\n".join(p for p in (extra_context, *step_notes) if p).strip()
                return self.reply_in_tg_chat(
                    chat_name,
                    incoming_messages=incoming_messages,
                    history_override=history,
                    extra_context=merged_ctx,
                    steps_left=steps_left - 1,
                )

        if not stopping and tg_read and steps_left > 0 and self._tg:
            target_chat, limit = tg_read
            if target_chat.lower() == chat_name.lower():
                if limit > 30:
                    ok, err, deeper = self._tg.read_full_chat_history(
                        chat_name, limit=limit, scroll_back_to_bottom=True
                    )
                    if not ok:
                        deeper = self._tg.get_recent_history(limit=30)
                        step_notes.append(err)
                else:
                    deeper = self._tg.get_recent_history(limit=max(10, limit))
                    if len(deeper) < limit:
                        ok, _err, scrolled = self._tg.read_full_chat_history(
                            chat_name, limit=limit, scroll_back_to_bottom=True
                        )
                        if ok and len(scrolled) > len(deeper):
                            deeper = scrolled
                merged_ctx = "\n".join(p for p in (extra_context, *step_notes) if p).strip()
                return self.reply_in_tg_chat(
                    chat_name,
                    incoming_messages=incoming_messages,
                    history_override=deeper,
                    extra_context=merged_ctx,
                    steps_left=steps_left - 1,
                )

            if from_owner:
                ok, err, lines = self._tg.read_chat_messages(target_chat, limit=limit, return_to=chat_name)
                if ok:
                    block = "\n".join(lines) if lines else "(нет текстовых сообщений)"
                    step_notes.append(f"Чат «{target_chat}» ({len(lines)} сообщ.):\n{block}")
                else:
                    step_notes.append(f"Не удалось прочитать «{target_chat}»: {err}")

                merged_ctx = "\n\n".join(p for p in (extra_context, *step_notes) if p).strip()
                return self.reply_in_tg_chat(
                    chat_name,
                    incoming_messages=incoming_messages,
                    history_override=history,
                    extra_context=merged_ctx,
                    steps_left=steps_left - 1,
                )

        if not stopping and allow_commands and (next_hint is not None or wants_note_list) and steps_left > 0:
            self._emit_lamp("yellow")
            if next_hint is not None:
                step_notes.append(f"Следующий шаг: {next_hint or 'продолжи/дай другой вариант'}.")
            merged_ctx = "\n".join(p for p in (extra_context, *step_notes) if p).strip()
            return self.reply_in_tg_chat(
                chat_name,
                incoming_messages=incoming_messages,
                history_override=history,
                extra_context=merged_ctx,
                steps_left=steps_left - 1,
            )

        if sent_summaries:
            return emotion, f"[{chat_name}] {' '.join(sent_summaries)}"
        if step_notes:
            return emotion, f"[{chat_name}] {step_notes[-1]}"
        return "neutral", ""

    # --- Фоновые режимы ---

    def comment_screen(self, image_path: str, stream_mode: bool = False) -> tuple[str, str]:
        prompt = build_watch_screen_prompt(stream_mode=stream_mode)
        emotion, reply = self.send_message(
            prompt,
            include_time=True,
            image_path=image_path,
            raw_mode=True,
            include_memory=False,
        )
        if not reply or self._aborted or self._cancel_current or _RE_SKIP.match(reply):
            return "neutral", ""
        clean = self._apply_memory_ops(reply)
        clean = clean_deepseek_citations(_RE_CLEAN_TAGS.sub("", clean))
        return emotion, clean

    def ping_notes(self) -> tuple[str, str]:
        if not is_module_enabled("timers_notes") or not has_active_notes():
            return "neutral", ""
        notes_block = format_notes_block(only_active=True)
        prompt = build_notes_ping_prompt(notes_block)
        emotion, reply = self.send_message(
            prompt,
            include_time=True,
            raw_mode=True,
            include_memory=False,
        )
        if not reply or self._aborted or self._cancel_current or _RE_SKIP.match(reply):
            return "neutral", ""
        clean = clean_deepseek_citations(_RE_CLEAN_TAGS.sub("", reply))
        return emotion, clean

    # --- Отправка сообщения в DeepSeek ---

    def send_message(
        self,
        text: str,
        include_time: bool = True,
        image_path: str | None = None,
        raw_mode: bool = False,
        steps_left: int = 5,
        allow_more_retry: bool = True,
        include_memory: bool = True,
        include_hints: bool = True,
    ) -> tuple[str, str]:
        if not self._initialized:
            raise RuntimeError("DeepSeekClient не запущен")

        if self._using_api_engine():
            llm = self._ensure_api_llm()
            prefix_parts: list[str] = []
            if include_time:
                self._msg_counter += 1
                prefix_parts.append(get_time_context())
            if not raw_mode:
                ww_note = window_watcher.get_lazy_context_note()
                if ww_note:
                    prefix_parts.append(ww_note)
            if include_memory and self.memory_enabled and not raw_mode and include_time:
                mem_first = format_memory_first_context(text)
                if mem_first:
                    prefix_parts.append(mem_first)
                try:
                    from modules.semantic_memory import build_semantic_context_block
                    sem_blk = build_semantic_context_block(text)
                    if sem_blk:
                        prefix_parts.append(sem_blk)
                except Exception:
                    pass
            if not raw_mode and include_time and include_hints:
                hints_note = build_context_hints(
                    text,
                    include_full_card=self._should_remind_now(text),
                    tg_enabled=self.tg_enabled,
                    tg_auto=self.tg_auto,
                    has_image=bool(image_path),
                )
                if hints_note:
                    prefix_parts.append(hints_note)
            payload = f"{' '.join(prefix_parts)}\n{text}" if prefix_parts else text
            req_t0 = time.monotonic()
            if include_time and not raw_mode:
                print(f"[User/{llm.mode}] {text}")
            raw_reply = llm.complete(payload, system_prompt=self._build_persona_prompt() if not llm._system_prompt else "", image_path=image_path)
            print(f"[RawReply/{llm.mode}] {raw_reply}")
            if raw_mode:
                return parse_emotion(raw_reply)
            if include_time:
                self._second_brain.record_turn("Пользователь", text)
            emo, final = self._handle_reply(raw_reply, steps_left=steps_left, allow_more_retry=allow_more_retry)
            if final and final != raw_reply:
                llm.note_last_action(final)
            if include_time:
                print(f"[Reply/{llm.mode}] [{emo.upper()}] ({time.monotonic() - req_t0:.1f}s) {final or '(тихо)'}")
                if final:
                    self._second_brain.record_turn(get_assistant_name(), final)
                    self.maybe_run_second_brain()
            return emo, final

        if self._page is None:
            self._launch_browser()
            self._open_deepseek_page()

        self._page.bring_to_front()
        self.last_error_kind = None
        if not self._wait_textarea(12.0):
            self.last_error_kind = "deepseek"
            return (
                "sad",
                "Не вижу поле ввода DeepSeek (возможно, слетел вход или капча). "
                "Нажми «Открыть Chromium» ниже и проверь вкладку DeepSeek.",
            )

        before_count, before_last = self._get_response_state()

        if image_path:
            self._attach_image(image_path)

        prefix_parts: list[str] = []
        if include_time:
            self._msg_counter += 1
            prefix_parts.append(get_time_context())
            if not raw_mode:
                ww_note = window_watcher.get_lazy_context_note()
                if ww_note:
                    prefix_parts.append(ww_note)

        remind_now = include_memory and self._should_remind_now(text)
        if remind_now and self.memory_enabled:
            mem_note = format_memory_reminder()
            if mem_note:
                prefix_parts.append(mem_note)
            mark_memory_synced()
        elif include_memory and self.memory_enabled and not raw_mode and include_time:
            mem_first = format_memory_first_context(text)
            if mem_first:
                prefix_parts.append(mem_first)
            try:
                from modules.semantic_memory import build_semantic_context_block
                sem_blk = build_semantic_context_block(text)
                if sem_blk:
                    prefix_parts.append(sem_blk)
            except Exception:
                pass

        if not raw_mode and include_time and include_hints:
            hints_note = build_context_hints(
                text,
                include_full_card=remind_now,
                tg_enabled=self.tg_enabled,
                tg_auto=self.tg_auto,
                has_image=bool(image_path),
            )
            if hints_note:
                prefix_parts.append(hints_note)

        payload = f"{' '.join(prefix_parts)}\n{text}" if prefix_parts else text

        req_t0 = time.monotonic()
        if include_time and not raw_mode:
            print(f"[User] {text}{' (со скриншотом)' if image_path else ''}")

        textarea = self._page.locator("textarea").first
        self._human_type(textarea, payload)
        textarea.press("Enter")

        retry_deadline = time.time() + (10.0 if image_path else 2.0)
        while time.time() < retry_deadline and not self._aborted and not self._cancel_current:
            time.sleep(0.5)
            try:
                if not textarea.input_value().strip():
                    break
                textarea.press("Enter")
            except Exception:
                break

        deadline = time.time() + (60 if image_path else 45)
        last_text = ""
        stable_ticks = 0

        while time.time() < deadline and not self._aborted and not self._cancel_current:
            cur_count, current = self._get_response_state()
            has_new = (cur_count > before_count) or (bool(current) and current != before_last)
            if has_new:
                if current and current == last_text:
                    stable_ticks += 1
                    if stable_ticks >= 3:
                        self._save_chat_url()
                        print(f"[RawReply] {current}")
                        if raw_mode:
                            return parse_emotion(current)
                        if include_time:
                            self._second_brain.record_turn("Пользователь", text)
                        emo, final = self._handle_reply(
                            current,
                            steps_left=steps_left,
                            allow_more_retry=allow_more_retry,
                        )
                        dt_sec = time.monotonic() - req_t0
                        if include_time:
                            print(f"[Reply] [{emo.upper()}] ({dt_sec:.1f}s) {final or '(тихо)'}")
                        if include_time and final:
                            self._second_brain.record_turn(get_assistant_name(), final)
                            self.maybe_run_second_brain()
                        return emo, final
                else:
                    last_text = current
                    stable_ticks = 0
            time.sleep(0.45)

        if self._aborted or self._cancel_current:
            return "neutral", ""

        self._save_chat_url()
        fallback = last_text or "[NEUTRAL] Хм, я что-то задумалась, напиши ещё разок..."
        if raw_mode:
            return parse_emotion(fallback)
        return self._handle_reply(
            fallback,
            steps_left=steps_left,
            allow_more_retry=allow_more_retry,
        )

    def _close_browser(self) -> None:
        if self._context:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None
        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None
        self._page = None
        self._tg = None
        self._sc_web = None

    def close(self) -> None:
        self._sys.stop_music()
        self._close_browser()
