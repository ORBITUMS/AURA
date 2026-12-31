"""Ядро LLM-клиента AURA 6.0 (DeepSeek Web + Ollama/LM Studio + OpenAI API).

В v6.0 вся логика парсинга тегов вынесена в core/tag_parser.py, а исполнение команд
для основного чата и Telegram Web объединено в core/command_executor.py.
"""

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
    HEADLESS,
    MEMORY_REMIND_EVERY,
    RESTART_RESUME_FILE,
    TG_CHAT_HISTORY_LIMIT,
    TG_INLINE_MAX_MSGS,
    TG_INLINE_MIN_MSGS,
    get_active_memory_slot,
    get_slot_file,
)
from core.command_executor import CommandExecutor, ExecutionContext
from core.logger import log_info, log_tg, log_warn
from core.memory import (
    add_fact,
    archive_and_reset_memory,
    format_memory_first_context,
    format_memory_reminder,
    mark_memory_synced,
    was_modified_externally,
)
from core.module_manager import get_assistant_name, get_base_module, is_module_enabled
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
    get_access_mode,
    get_aura_tag,
    is_owner_only_mode,
    load_settings,
    update_settings,
)
from core.system_control import SystemController
from core.tag_parser import (
    RE_CLEAN_TAGS,
    RE_SKIP,
    clean_deepseek_citations,
    extract_memory_ops,
    extract_set_opts,
    extract_sys_commands,
    extract_tg_chat_start,
    extract_tg_command,
    extract_tg_commands_all,
    extract_tg_file,
    extract_tg_file_find,
    extract_tg_files_all,
    extract_tg_history,
    extract_tg_inline,
    extract_tg_read,
    extract_tg_say,
    extract_tg_say_raw,
    extract_tg_voice,
    extract_tg_voice_say,
    extract_timers_notes_ops,
    is_slash_screen_msg,
    parse_all_tags,
    parse_emotion,
)
from core.telegram_web import TelegramWebClient
from modules.api_llm import OpenAICompatibleLLMClient
from modules.file_manager import (
    build_self_mod_instruction_prompt,
    create_self_module_from_llm_output,
    get_self_mod_chat_mode,
)
from modules.screen_control import ScreenController
from modules.second_brain import SecondBrainManager
from modules.soundcloud import SoundCloudWebClient, fetch_public_likes
from modules.tg_full_history import format_full_history_prompt
from modules.timers_notes import format_notes_block, has_active_notes
from modules.window_watcher import window_watcher

STEALTH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    if sys.platform == "win32"
    else "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)

_NETWORK_ERRORS = (
    "ERR_NETWORK_CHANGED",
    "ERR_INTERNET_DISCONNECTED",
    "ERR_CONNECTION",
    "ERR_NAME_NOT_RESOLVED",
)

_JS_READ_CLEAN_MARKDOWN = r"""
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

_JS_BTN_IS_ACTIVE = r"""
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
            const m = c.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
            if (m) {
                const r = parseInt(m[1]), b = parseInt(m[3]);
                if (b > 150 && b > r + 35) return true;
            }
        }
    }
    return false;
}
"""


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
        self._executor = CommandExecutor(self)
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

    # --- SoundCloud и Telegram прокси ---

    def open_soundcloud(self) -> tuple[bool, str]:
        if not self._ensure_browser_for_tg():
            return False, "Браузер Chromium ещё не запущен."
        if self._sc_web is None and self._context is not None:
            self._sc_web = SoundCloudWebClient(self._context)
        if not self._sc_web:
            return False, "Клиент SoundCloud Chromium недоступен."
        return self._sc_web.open_for_login()

    def _get_sc_likes_tracks(self, limit: int = 30) -> tuple[bool, str, list[tuple[str, str]], str]:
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

        if self._sys.sc_player == "chromium" or not sc_user:
            ok, err, tracks = _try_chromium()
            if ok:
                return True, "OK", tracks, "chromium"
            if sc_user:
                ok2, err2, tracks2 = fetch_public_likes(sc_user, limit=limit)
                if ok2:
                    return True, "OK", tracks2, "ytdlp"
            return False, err, [], "chromium"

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
                log_info("DeepSeek", f"Чат переименован -> «{new_title}»")
                return True
        except Exception as e:
            log_warn("DeepSeek", f"Не удалось переименовать чат ({new_title}): {e}")
        return False

    def switch_memory_slot(self, slot: int) -> tuple[str, str]:
        target_slot = max(1, min(3, int(slot)))
        if self._using_api_engine():
            if get_base_module() == "api_llm":
                from modules.api_llm import apply_startup_api_model_slot
                apply_startup_api_model_slot()
            llm = self._ensure_api_llm()
            llm.save_slot_history()
            update_settings(memory_slot=target_slot)
            log_info("Memory/API", f"Переключение на ячейку #{target_slot}")
            has_hist = llm.load_slot_history(self._build_persona_prompt(), slot=target_slot)
            self._msg_counter = 0
            self._tg_msg_counter = 0
            self._tg_rules_chat = None
            self._second_brain.reset_buffer()
            if has_hist:
                last_u = llm.get_last_user_message()
                tail = (
                    f" Последнее, о чём вы говорили: «{last_u}» — естественно упомяни это и спроси, доделали ли вы."
                    if last_u
                    else ""
                )
                prompt = f"Я переключился на ячейку памяти #{target_slot}. Тепло поздоровайся с возвращением!{tail}"
            else:
                prompt = f"Начали новый диалог в ячейке памяти #{target_slot}. Тепло поприветствуй меня в образе!"
            return self.send_message(prompt, include_time=True, include_memory=has_hist, include_hints=False)

        self._save_chat_url()
        update_settings(memory_slot=target_slot)
        log_info("Memory", f"Переключение на ячейку #{target_slot}")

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
            log_info("Browser", "Первый вход выполнен — со следующего запуска Chromium будет скрыт в фоне.")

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
        s = (text or "").strip()
        if len(s) < 6:
            return True
        if s.startswith("[") and "]" not in s:
            return True
        if re.fullmatch(r"\[[A-Za-z]+\]", s):
            return True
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
                    log_warn("Network", f"Моргнула сеть ({attempt + 1}/{retries}), пробую снова...")
                    time.sleep(2.0)
                else:
                    raise
        if last_err:
            raise last_err

    def _launch_browser(self) -> None:
        self._pw = sync_playwright().start()
        engine = "Patchright" if _USING_PATCHRIGHT else "Playwright"
        log_info("Browser", f"Запуск Chromium ({engine}, headless={self._headless})")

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
        log_info("Browser", f"Режим Chromium: {'скрытый' if self._headless else 'видимый'}")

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
                log_warn("Browser", f"Не удалось запустить Chromium для Telegram: {e}")
                return False
        return self._tg is not None

    def analyze_tg_full_history(self, chat_name: str, limit: int = 0, user_task: str = "") -> tuple[str, str]:
        if not (self.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_full_history")):
            return "shy", "Включи модули Telegram и «Анализ всей переписки Telegram» в настройках!"
        if not self._ensure_browser_for_tg():
            return "sad", "Браузер для Telegram Web не запущен."
        ok, err, lines = self._tg.read_full_chat_history(
            chat_name,
            limit=limit,
            cancel_check=lambda: self._aborted or self._cancel_current,
        )
        if not ok:
            return "sad", err
        prompt = format_full_history_prompt(chat_name, lines, user_task=user_task)
        return self.send_message(prompt, include_time=False, include_memory=False, include_hints=False)

    def start(self) -> tuple[str, str]:
        if self._using_api_engine():
            if get_base_module() == "api_llm":
                from modules.api_llm import apply_startup_api_model_slot
                apply_startup_api_model_slot()
            llm = self._ensure_api_llm()
            has_hist = llm.load_slot_history(self._build_persona_prompt())
            self._initialized = True
            if self.tg_enabled and is_module_enabled("telegram"):
                self._ensure_browser_for_tg()
            log_info("LLM", f"Активно ядро: {llm.mode} (история ячейки: {'восстановлена' if has_hist else 'новая'})")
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
            log_info("Browser", "Первый вход выполнен — со следующего запуска Chromium будет скрыт в фоне.")

        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None

        prompt = build_resume_prompt() if resuming else self._build_persona_prompt()
        emotion, reply = self.send_message(prompt, include_time=True, include_memory=resuming, include_hints=False)
        self._save_chat_url()
        if not resuming:
            self._rename_active_chat(f"Чат с {get_assistant_name()} {get_active_memory_slot()}")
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
        keywords = ("DeepThink", "Глубокое мышление", "Рассуждение", "Умный поиск", "Search", "Поиск")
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

    # --- Второй мозг и самомодули ---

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
                    still_gen = self._is_page_generating(page)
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

    def _run_self_mod_generation(self, task_desc: str) -> tuple[bool, str]:
        self._emit_lamp("red")
        mod_prompt = build_self_mod_instruction_prompt(task_desc)
        chat_mode = get_self_mod_chat_mode()
        raw_mod_reply = ""
        if chat_mode == "separate" and not self._using_api_engine() and self._context is not None:
            log_info("SelfMod", "Открываю отдельную вкладку DeepSeek для генерации модуля...")
            mod_page = None
            try:
                mod_page = self._context.new_page()
                mod_page.goto(DEEPSEEK_URL, wait_until="domcontentloaded", timeout=45_000)
                raw_mod_reply = self._ask_on_page(mod_page, mod_prompt)
            except Exception as e:
                return False, f"Не удалось открыть отдельную вкладку для создания модуля: {e}"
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
        return create_self_module_from_llm_output(raw_mod_reply)

    def maybe_run_second_brain(self) -> tuple[bool, int]:
        if not self._second_brain.should_trigger() or self._aborted or self._cancel_current:
            return False, 0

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
                log_info("SecondBrain/API", f"Сжатие завершено: новых фактов в memory.json = {added}")
                return True, added
            except Exception as e:
                log_warn("SecondBrain/API", f"Ошибка сжатия: {e}")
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

    # --- Захват экрана ---

    def _capture_screen(self, hide_self: bool = True, silent: bool = False) -> Path | None:
        if not self._screen_capturer:
            log_warn("Screen", "screen_capturer не подключён в BrainWorker!")
            return None
        try:
            try:
                return self._screen_capturer(hide_self, silent)
            except TypeError:
                try:
                    return self._screen_capturer(hide_self)
                except TypeError:
                    return self._screen_capturer()
        except Exception as e:
            log_warn("Screen", f"Ошибка захвата экрана: {e}")
            return None

    # --- Основная обработка ответов через единый CommandExecutor ---

    def _handle_reply(
        self,
        raw_text: str,
        steps_left: int = 5,
        allow_more_retry: bool = True,
    ) -> tuple[str, str]:
        ctx = ExecutionContext(
            source="desktop",
            from_owner=True,
            allow_commands=True,
            allow_dangerous=True,
            steps_left=steps_left,
            allow_more_retry=allow_more_retry,
        )
        res = self._executor.execute(raw_text, ctx)
        if res.followup_kind == "desktop_prompt":
            return self.send_message(
                res.followup_prompt,
                include_time=False,
                image_path=res.followup_image,
                steps_left=res.followup_steps_left,
                allow_more_retry=res.followup_allow_more_retry,
                include_memory=False,
                include_hints=res.followup_include_hints,
            )
        if res.is_silent or res.is_skip:
            return res.emotion, ""
        return res.emotion, res.reply_text

    # --- Режим общения в Telegram через единый CommandExecutor ---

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
        is_top_call = image_path is None and not extra_context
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

        # Тихие команды //скрин и //скрин2: выполняются без LLM, модель их не видит
        if incoming_messages:
            scr_msgs = [m for m in incoming_messages if is_slash_screen_msg(m)]
            if scr_msgs:
                if from_owner and self._tg:
                    m_s2 = any(re.search(r"//(?:скрин|screen)2\b", m, flags=re.IGNORECASE) for m in scr_msgs)
                    img_p = self._capture_screen(hide_self=not m_s2, silent=True)
                    if img_p and img_p.is_file():
                        _ok_s, msg_s = self._tg.send_file(img_p, chat_name=None)
                        log_tg(f"Screen/{chat_name}: {msg_s}")
                    else:
                        log_warn("TG Screen", f"{chat_name}: Не удалось сделать скриншот.")
                incoming_messages = [m for m in incoming_messages if not is_slash_screen_msg(m)]
                if not incoming_messages:
                    return "neutral", ""

        history = [h for h in history if not is_slash_screen_msg(h)]
        history_block = "\n".join(history) if history else "(пусто)"
        if incoming_messages:
            log_tg(f"In/{chat_name}: {' | '.join(incoming_messages)}")
        focus = f"Новое: «{' / '.join(incoming_messages)}»." if incoming_messages else ""

        try:
            from modules.comm_hub import get_tg_contact_style_hint
            c_style = get_tg_contact_style_hint(chat_name)
            if c_style:
                extra_context = (extra_context + "\n" if extra_context else "") + c_style
        except Exception:
            pass

        if from_owner and incoming_messages and any(is_secret_instruction_request(m) for m in incoming_messages):
            extra_context = (extra_context + "\n\n" if extra_context else "") + build_secret_instruction_block()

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

        _emo, raw_reply = self.send_message(
            prompt,
            include_time=is_top_call,
            image_path=image_path,
            raw_mode=True,
            include_memory=is_top_call,
            preserve_raw=True,
        )
        if not raw_reply or self._aborted or self._cancel_current:
            return "neutral", ""

        ctx = ExecutionContext(
            source="tg_web",
            chat_name=chat_name,
            from_owner=from_owner,
            allow_commands=allow_commands,
            allow_dangerous=from_owner,
            steps_left=steps_left,
            incoming_messages=incoming_messages,
            history=history,
            extra_context=extra_context,
        )
        res = self._executor.execute(raw_reply, ctx)
        if res.is_skip:
            log_tg(f"Решила не отвечать в «{chat_name}».")
            return "neutral", ""
        if res.followup_kind == "tg_followup":
            return self.reply_in_tg_chat(
                chat_name,
                incoming_messages=incoming_messages,
                history_override=res.followup_history,
                extra_context=res.followup_extra_context,
                image_path=res.followup_image,
                steps_left=res.followup_steps_left,
            )
        return res.emotion, res.reply_text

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
        if not reply or self._aborted or self._cancel_current or RE_SKIP.match(reply):
            return "neutral", ""
        parsed = parse_all_tags(f"[{emotion.upper()}] {reply}")
        self._executor._apply_memory_ops(parsed)
        return emotion, parsed.clean_text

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
        if not reply or self._aborted or self._cancel_current or RE_SKIP.match(reply):
            return "neutral", ""
        clean = clean_deepseek_citations(RE_CLEAN_TAGS.sub("", reply))
        return emotion, clean

    # --- Отправка сообщения в LLM ---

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
        preserve_raw: bool = False,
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
            if is_secret_instruction_request(text):
                prefix_parts.append(build_secret_instruction_block())
            elif not raw_mode and include_time and include_hints:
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
                log_info(f"User/{llm.mode}", text)
            raw_reply = llm.complete(
                payload,
                system_prompt=self._build_persona_prompt() if not llm._system_prompt else "",
                image_path=image_path,
            )
            log_info(f"RawReply/{llm.mode}", raw_reply)
            if raw_mode:
                if preserve_raw:
                    emo, _ = parse_emotion(raw_reply)
                    return emo, raw_reply
                return parse_emotion(raw_reply)
            if include_time:
                self._second_brain.record_turn("Пользователь", text)
            emo, final = self._handle_reply(raw_reply, steps_left=steps_left, allow_more_retry=allow_more_retry)
            if final and final != raw_reply:
                llm.note_last_action(final)
            if include_time:
                log_info(f"Reply/{llm.mode}", f"[{emo.upper()}] ({time.monotonic() - req_t0:.1f}s) {final or '(тихо)'}")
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

        prefix_parts = []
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

        if is_secret_instruction_request(text):
            prefix_parts.append(build_secret_instruction_block())
        elif not raw_mode and include_time and include_hints:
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
            log_info("User", f"{text}{' (со скриншотом)' if image_path else ''}")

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
                    if self._is_page_generating(self._page) or self._looks_incomplete_stream(current):
                        stable_ticks = 0
                    else:
                        stable_ticks += 1
                    if stable_ticks >= 3:
                        self._save_chat_url()
                        log_info("RawReply", current)
                        if raw_mode:
                            if preserve_raw:
                                emo, _ = parse_emotion(current)
                                return emo, current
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
                            log_info("Reply", f"[{emo.upper()}] ({dt_sec:.1f}s) {final or '(тихо)'}")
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
            if preserve_raw:
                emo, _ = parse_emotion(fallback)
                return emo, fallback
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
