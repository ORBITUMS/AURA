from datetime import datetime
from pathlib import Path
import random
import re
import time
from typing import Callable
import sys

_VISION_TRIGGERS = (
    "видишь", "видеть", "экран", "монитор", "скрин", "посмотри", "глянь",
    "оцени", "что открыто", "что на экране", "что я делаю", "покажи", "зацени",
)
_TG_TRIGGERS = ("телеграм", "тг", "напиши ", "прочитай ", "чат", "сообщени", "перешли")
_MEDIA_TRIGGERS = ("музык", "трек", "песн", "ютуб", "youtube", "видео", "пауз", "выключи звук", "vscode", "вскод")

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
    PERSONA_PROMPT,
    RESUME_PROMPT,
    TG_CHAT_HISTORY_LIMIT,
    TG_PREFIX_TEXT,
    VALID_EMOTIONS,
)

from core.memory import (
    add_fact,
    delete_facts,
    edit_fact,
    format_memory_block,
    format_memory_reminder,
    mark_memory_synced,
    was_modified_externally,
)
from core.settings import load_settings, update_settings
from core.system_control import SystemController
from core.telegram_web import TelegramWebClient

STEALTH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    if sys.platform == "win32"
    else "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)

_RE_EMOTION = re.compile(r"^\s*\[([A-Za-z]+)\]\s*(.*)", flags=re.DOTALL)
_RE_TG_SEND = re.compile(r"\[TG_SEND:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", flags=re.DOTALL | re.IGNORECASE)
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
_RE_MEM_EDIT = re.compile(r"\[MEM_EDIT:\s*#?(\d+)\s*\|\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_MEM_DEL = re.compile(r"\[MEM_DEL:\s*#?(\d+)\s*\]", flags=re.IGNORECASE)
_RE_SYS_CMD = re.compile(r"\[SYS_CMD:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_RE_CLEAN_TAGS = re.compile(r"\[(?:TG_[A-Z_]+|SYS_CMD|MEM_(?:ADD|EDIT|DEL))(?::[^\]]*)?\]", flags=re.IGNORECASE)
_RE_SKIP = re.compile(r"^\s*\[?SKIP\]?\s*$", flags=re.IGNORECASE)
_RE_QUOTED = re.compile(r"[«\"]([^»\"]+)[»\"]")

_NETWORK_ERRORS = (
    "ERR_NETWORK_CHANGED",
    "ERR_INTERNET_DISCONNECTED",
    "ERR_CONNECTION",
    "ERR_NAME_NOT_RESOLVED",
)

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


def parse_emotion(raw_text: str) -> tuple[str, str]:
    match = _RE_EMOTION.match(raw_text)
    if match:
        tag = match.group(1).lower()
        clean_text = match.group(2).strip()
        if tag in VALID_EMOTIONS:
            return tag, clean_text
    if "❤" in raw_text or "<3" in raw_text:
        return "love", raw_text.strip()
    return "neutral", raw_text.strip()


def extract_tg_command(text: str) -> tuple[str, tuple[str, str] | None]:
    match = _RE_TG_SEND.search(text)
    if not match:
        return text, None
    chat_name = match.group(1).strip().strip("«»\"'")
    msg_text = match.group(2).strip()
    clean = (text[:match.start()] + text[match.end():]).strip()
    return clean, (chat_name, msg_text)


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
    limit = max(1, min(30, int(count_raw))) if count_raw else 10
    chat_name = match.group(1).strip().strip("«»\"'")
    clean = (text[:match.start()] + text[match.end():]).strip()
    return clean, (chat_name, limit)


def extract_memory_ops(text: str) -> tuple[str, list[str], list[tuple[int, str]], list[int]]:
    edits = [(int(idx), val.strip()) for idx, val in _RE_MEM_EDIT.findall(text)]
    dels = [int(idx) for idx in _RE_MEM_DEL.findall(text)]
    adds = [m.strip() for m in _RE_MEM_ADD.findall(text)]
    clean = _RE_MEM_EDIT.sub("", text)
    clean = _RE_MEM_DEL.sub("", clean)
    clean = _RE_MEM_ADD.sub("", clean).strip()
    return clean, adds, edits, dels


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
        self.pending_chat_start: tuple[str, int | None] | None = None
        self.pending_stop_tg = False
        self.pending_shutdown = False
        self._pw = None
        self._context = None
        self._page = None
        self._tg: TelegramWebClient | None = None
        self._sys = SystemController()
        self._initialized = False
        self._aborted = False
        self._cancel_current = False

        # Счётчики для экономной отправки напоминаний о памяти и правилах
        self._msg_counter = 0
        self._tg_rules_chat: str | None = None
        self._tg_msg_counter = 0

        settings = load_settings()
        self.is_first_run = not CHAT_URL_FILE.exists() and "show_browser" not in settings
        self.tg_enabled = bool(settings.get("tg_enabled", True))
        self.tg_auto = bool(settings.get("tg_auto", False))
        self.tg_prefix = bool(settings.get("tg_prefix", False))
        self.tg_prefix_text = str(settings.get("tg_prefix_text", TG_PREFIX_TEXT))
        self.tg_history_limit = int(settings.get("tg_history_limit", TG_CHAT_HISTORY_LIMIT))
        self.memory_enabled = bool(settings.get("memory_enabled", True))
        show_browser = True if self.is_first_run else bool(settings.get("show_browser", not HEADLESS))
        self._headless = not show_browser

    def set_interim_callback(self, cb: Callable[[str, str], None] | None) -> None:
        self._interim_cb = cb

    def abort(self) -> None:
        self._aborted = True
        self._cancel_current = True

    def cancel_current(self) -> None:
        """Мгновенно прерывает текущее ожидание (без закрытия потока)."""
        self._cancel_current = True

    def clear_cancel(self) -> None:
        self._cancel_current = False

    # --- Настройки (управляются из UI) ---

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
            update_settings(tg_prefix_text=self.tg_prefix_text)

    def set_tg_history_limit(self, limit: int) -> None:
        self.tg_history_limit = max(5, min(30, int(limit)))
        update_settings(tg_history_limit=self.tg_history_limit)

    def set_memory_enabled(self, enabled: bool) -> None:
        self.memory_enabled = bool(enabled)
        update_settings(memory_enabled=self.memory_enabled)

    def set_yt_player(self, player: str) -> None:
        self._sys.set_yt_player(player)

    def set_music_volume(self, volume: int) -> None:
        if hasattr(self._sys, "set_volume"):
            self._sys.set_volume(volume)
        else:
            update_settings(music_volume=max(0, min(100, int(volume))))

    def set_yt_audio_only(self, audio_only: bool) -> None:
        if hasattr(self._sys, "set_yt_audio_only"):
            self._sys.set_yt_audio_only(audio_only)
        else:
            update_settings(yt_audio_only=bool(audio_only))

    def set_yt_window_size(self, size: str) -> None:
        if hasattr(self._sys, "set_yt_window_size"):
            self._sys.set_yt_window_size(size)
        else:
            update_settings(yt_window_size=size)

    def set_yt_cookies_browser(self, browser: str) -> None:
        if hasattr(self._sys, "set_yt_cookies_browser"):
            self._sys.set_yt_cookies_browser(browser)
        else:
            update_settings(yt_cookies_browser=browser)

    # --- Telegram прокси ---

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
        prefix = self.tg_prefix_text.strip()
        if not prefix or clean.startswith(prefix) or clean.lower().startswith("аура:"):
            return clean
        return f"{prefix}\n{clean}"

    # --- Браузер и DeepSeek ---

    def _build_persona_prompt(self) -> str:
        if self.memory_enabled:
            mark_memory_synced()
            return PERSONA_PROMPT + format_memory_block()
        return PERSONA_PROMPT

    def _should_remind_memory(self, text: str) -> bool:
        if not self.memory_enabled:
            return False
        if was_modified_externally():
            return True
        if "//" in text or ".." in text:
            return True
        every = max(1, int(MEMORY_REMIND_EVERY))
        return self._msg_counter > 0 and (self._msg_counter % every == 0)

    def _load_saved_url(self) -> str | None:
        if CHAT_URL_FILE.exists():
            url = CHAT_URL_FILE.read_text(encoding="utf-8").strip()
            if url.startswith("https://chat.deepseek.com/") and "/chat/s/" in url:
                return url
        return None

    def _save_chat_url(self) -> None:
        if self._page and "/chat/s/" in self._page.url:
            CHAT_URL_FILE.parent.mkdir(parents=True, exist_ok=True)
            CHAT_URL_FILE.write_text(self._page.url, encoding="utf-8")

    def _get_response_state(self) -> tuple[int, str]:
        """Быстро возвращает (кол-во ответов, текст последнего ответа) без чтения всей истории."""
        for selector in (".ds-markdown", "[class*='markdown']"):
            loc = self._page.locator(selector)
            count = loc.count()
            if count > 0:
                try:
                    last_text = loc.nth(count - 1).inner_text().strip()
                except Exception:
                    last_text = ""
                return count, last_text
        return 0, ""

    def _wait_textarea(self, timeout_sec: float = 120.0) -> bool:
        deadline = time.time() + timeout_sec
        while time.time() < deadline and not self._aborted and not self._cancel_current:
            try:
                if self._page.locator("textarea").first.is_visible():
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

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

    def _open_deepseek_page(self) -> bool:
        saved_url = self._load_saved_url()
        resuming = False

        if saved_url:
            self._goto_with_retry(saved_url)
            if self._wait_textarea(120.0):
                resuming = self._wait_for_history(timeout=5.0)

        if not resuming and not self._aborted and not self._cancel_current:
            if self._page.url != DEEPSEEK_URL:
                self._goto_with_retry(DEEPSEEK_URL)
                self._wait_textarea(120.0)
            time.sleep(1.0)

        if not self._aborted and not self._cancel_current:
            self._disable_thinking_and_search()
        return resuming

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

    def start(self) -> tuple[str, str]:
        self._launch_browser()

        if self.is_first_run and self._tg:
            self._tg.open_for_login()
            self._page.bring_to_front()

        resuming = self._open_deepseek_page()
        self._initialized = True

        if self._aborted or self._cancel_current:
            return "neutral", ""

        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None

        prompt = RESUME_PROMPT if resuming else self._build_persona_prompt()
        emotion, reply = self.send_message(prompt, include_time=True, include_memory=resuming)
        self._save_chat_url()
        return emotion, reply

    def _build_context_hints(self, text: str, include_full_card: bool) -> str:
        low = text.lower()
        hints: list[str] = []

        if any(k in low for k in _VISION_TRIGGERS):
            hints.append(
                "Ты УМЕЕШЬ видеть экран! Если спрашивают, можешь ли видеть — отвечай «да» "
                "и сразу ставь [SYS_CMD: look_screen]."
            )
        if self.tg_enabled and any(k in low for k in _TG_TRIGGERS):
            tg_hint = "ТГ: [TG_READ: Чат | кол-во], [TG_CHAT_START: Чат | мин]"
            if self.tg_auto:
                tg_hint += ", [TG_SEND: Чат | текст]"
            hints.append(tg_hint)
        if any(k in low for k in _MEDIA_TRIGGERS):
            hints.append("Медиа/ПК: [SYS_CMD: music_play/pause/next/prev/stop | yt_play | запрос | open_vscode]")

        if include_full_card and not hints:
            hints.append(
                "Твои навыки: зрение [SYS_CMD: look_screen], повторный шаг [SYS_CMD: next], "
                "музыка/YouTube [SYS_CMD: music_* / yt_play | запрос], ТГ [TG_READ/TG_SEND/TG_CHAT_START]."
            )

        return f"[Навыки: {' | '.join(hints)}]" if hints else ""

    def reset_memory(self) -> tuple[str, str]:
        if CHAT_URL_FILE.exists():
            CHAT_URL_FILE.unlink()

        self._page.bring_to_front()
        self._goto_with_retry(DEEPSEEK_URL)
        self._wait_textarea(60.0)
        time.sleep(1.0)

        self._disable_thinking_and_search()
        self._msg_counter = 0
        self._tg_msg_counter = 0
        self._tg_rules_chat = None

        emotion, reply = self.send_message(
            self._build_persona_prompt(),
            include_time=True,
            include_memory=False,
        )
        self._save_chat_url()
        return emotion, reply

    def _disable_thinking_and_search(self) -> None:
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
                loc = self._page.locator("div[role='button'], button").filter(has_text=kw)
                for i in range(loc.count()):
                    btn = loc.nth(i)
                    if btn.is_visible() and btn.evaluate(_JS_BTN_IS_ACTIVE):
                        btn.click()
                        time.sleep(random.uniform(0.2, 0.45))
            except Exception:
                pass

    def _human_type(self, textarea, payload: str) -> None:
        textarea.click()
        time.sleep(random.uniform(0.15, 0.4))
        if len(payload) <= 180:
            textarea.press_sequentially(payload, delay=random.randint(18, 48))
        else:
            textarea.fill(payload)
            time.sleep(random.uniform(0.4, 0.9))
        time.sleep(random.uniform(0.35, 1.0))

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

    # --- Обработка ответов и команд ---

    def _capture_screen(self) -> Path | None:
        if not self._screen_capturer:
            print("[Screen] screen_capturer не подключён в BrainWorker!")
            return None
        try:
            path = self._screen_capturer()
            if not path:
                print("[Screen] Захват экрана вернул None.")
            return path
        except Exception as e:
            print(f"[Screen] Ошибка захвата экрана: {e}")
            return None

    def _run_sys_commands(self, sys_cmds: list[str]) -> tuple[list[tuple[bool, str]], bool, str | None]:
        results: list[tuple[bool, str]] = []
        wants_screen = False
        next_hint: str | None = None
        for cmd in sys_cmds:
            parts = [p.strip() for p in cmd.split("|", 1)]
            action = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""
            if action == "look_screen":
                wants_screen = True
                print("[System] look_screen -> Запрошен просмотр экрана")
                continue
            if action == "next":
                next_hint = arg
                print(f"[System] next -> Повторный шаг ({arg or 'продолжение'})")
                continue
            if action in ("app_exit", "exit", "shutdown"):
                self.pending_shutdown = True
                self.stop_tg_chat_mode()
                print("[System] app_exit -> Запрошено выключение Ауры")
                results.append((True, "Выключаюсь..."))
                continue
            if action in ("tg_chat_stop", "tg_stop", "stop_tg", "stop_chat", "chat_stop"):
                self.pending_stop_tg = True
                self.stop_tg_chat_mode()
                print("[System] tg_chat_stop -> Остановка режима общения в Telegram")
                results.append((True, "Вышла из режима общения в Telegram."))
                continue
            ok, msg = self._sys.execute(cmd)
            print(f"[System] {cmd} -> {msg}")
            results.append((ok, msg))
        return results, wants_screen, next_hint

    def _apply_memory_ops(self, text: str) -> str:
        clean, adds, edits, dels = extract_memory_ops(text)
        if self.memory_enabled:
            # Порядок важен: сначала EDIT, потом DEL (с конца), потом ADD — индексы не съедут
            for idx, val in edits:
                edit_fact(idx, val)
            if dels:
                delete_facts(dels)
            for fact in adds:
                add_fact(fact)
        return clean

    def _handle_reply(
        self,
        raw_text: str,
        steps_left: int = 4,
        allow_more_retry: bool = True,
    ) -> tuple[str, str]:
        emotion, clean_text = parse_emotion(raw_text)

        # 1. Операции с памятью (ADD / EDIT / DEL)
        clean_text = self._apply_memory_ops(clean_text)

        # 2. Системные команды (экран, музыка, ПК, next, выключение)
        clean_text, sys_cmds = extract_sys_commands(clean_text)
        sys_results, wants_screen, next_hint = self._run_sys_commands(sys_cmds)

        if wants_screen and steps_left > 0:
            interim = _RE_CLEAN_TAGS.sub("", clean_text).strip()
            if interim and self._interim_cb:
                self._interim_cb(emotion, interim)
            img_path = self._capture_screen()
            if not img_path:
                return "sad", "Не получилось сделать скриншот экрана..."
            return self.send_message(
                "[СИСТЕМА: Скриншот прикреплён. Посмотри и выполни просьбу.]",
                include_time=False,
                image_path=str(img_path),
                steps_left=steps_left - 1,
                include_memory=False,
            )

        # 3. Многошаговое чтение чатов Telegram
        clean_text, tg_read = extract_tg_read(clean_text)

        if not tg_read and steps_left > 0:
            more_m = _RE_TG_MORE.search(clean_text)
            if more_m:
                limit = max(1, min(30, int(more_m.group(1))))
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
            if not self.tg_enabled:
                return "shy", "У меня сейчас выключен доступ к Telegram — поставь галочку в настройках!"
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

        for ok, msg in sys_results:
            if not ok:
                clean_text = f"{clean_text}\n({msg})" if clean_text else msg
            elif not clean_text:
                clean_text = msg

        # 4. Запуск режима общения в чате Telegram
        clean_text, chat_start = extract_tg_chat_start(clean_text)
        if chat_start:
            self.pending_chat_start = chat_start

        # 5. Разовая отправка
        clean_text, tg_cmd = extract_tg_command(clean_text)
        if tg_cmd and not chat_start:
            chat_name, msg_text = tg_cmd
            if not self.tg_enabled:
                return "shy", "У меня сейчас выключен доступ к Telegram — поставь галочку в настройках!"
            if self._tg:
                outgoing = self._format_tg_text(msg_text)
                ok, status_msg = self._tg.send_message(chat_name, outgoing)
                print(f"[Telegram] {status_msg}")
                if not ok:
                    return "sad", status_msg
                report = f"(Написала в ТГ → {chat_name}: «{msg_text}»)"
                if not clean_text:
                    clean_text = report
                elif chat_name.lower() not in clean_text.lower():
                    clean_text = f"{clean_text}\n{report}"

        clean_text = _RE_CLEAN_TAGS.sub("", clean_text).strip()

        # 6. Самозапуск следующего шага ([SYS_CMD: next])
        if next_hint is not None and steps_left > 0 and not self._aborted and not self._cancel_current:
            if clean_text and self._interim_cb:
                self._interim_cb(emotion, clean_text)
            next_prompt = (
                f"[Следующий шаг: {next_hint}]"
                if next_hint
                else "[Следующий шаг: продолжи мысль, дай другой вариант или выполни действие.]"
            )
            return self.send_message(
                next_prompt,
                include_time=False,
                steps_left=steps_left - 1,
                include_memory=False,
            )

        return emotion, clean_text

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
            # При входе в чат берём до 10 сообщений, дальше — только 4 последних (экономим контекст)
            lim = min(10, self.tg_history_limit) if is_first_in_chat else 4
            history = self._tg.get_recent_history(limit=lim)
        else:
            history = []

        history_block = "\n".join(history) if history else "(пусто)"
        focus = f"Новое: «{' / '.join(incoming_messages)}»." if incoming_messages else ""

        if is_top_call:
            if is_first_in_chat:
                self._tg_rules_chat = chat_name
                self._tg_msg_counter = 1
            else:
                self._tg_msg_counter += 1

        extra_block = f"\n[Данные шага]:\n{extra_context}\n" if extra_context else ""

        if image_path:
            prompt = f"[ТГ «{chat_name}» — скриншот прикреплён]{extra_block}\nОцени скриншот и ответь в чат."
        elif is_first_in_chat:
            prompt = (
                f"[Режим ТГ: «{chat_name}»] Ты с пользователем на одном аккаунте "
                "(«Аура (ты):» — ты, «Пользователь:» — он, отвечай ему тоже).\n"
                f"{history_block}\n{focus}\n"
                "Пиши текст ответа прямо в чат, или [SKIP]. "
                "Команды в конце при необходимости: [TG_READ: Чат | 15], [TG_SEND: Другой чат | текст], "
                "[SYS_CMD: look_screen / next / music_* / yt_play | запрос / tg_chat_stop / app_exit], "
                "[MEM_ADD: факт], [MEM_EDIT: # | текст], [MEM_DEL: #]."
            )
        else:
            prompt = f"[ТГ «{chat_name}»]\n{history_block}{extra_block}\n{focus}"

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
            print(f"[TG Chat] Аура решила не отвечать в «{chat_name}».")
            return "neutral", ""

        # 1. Память и системные команды
        clean_reply = self._apply_memory_ops(reply)
        clean_reply, sys_cmds = extract_sys_commands(clean_reply)
        sys_results, wants_screen, next_hint = self._run_sys_commands(sys_cmds)

        step_notes: list[str] = [f"Команда: {msg}" for _, msg in sys_results]

        # 2. Отправка в ДРУГОЙ чат
        clean_reply, tg_send = extract_tg_command(clean_reply)
        if tg_send and self._tg:
            target_send, msg_text = tg_send
            if target_send.lower() != chat_name.lower():
                outgoing_other = self._format_tg_text(msg_text)
                ok, status_msg = self._tg.send_message(target_send, outgoing_other, return_to=chat_name)
                print(f"[Telegram] {status_msg}")
                step_notes.append(f"Отправка в «{target_send}»: {status_msg}")
            elif not clean_reply:
                clean_reply = msg_text

        clean_reply, tg_read = extract_tg_read(clean_reply)
        if not tg_read:
            more_m = _RE_TG_MORE.search(clean_reply)
            if more_m:
                clean_reply = (clean_reply[:more_m.start()] + clean_reply[more_m.end():]).strip()
                tg_read = (chat_name, max(10, min(30, int(more_m.group(1)))))

        interim_text = _RE_CLEAN_TAGS.sub("", clean_reply).strip()
        stopping = self.pending_stop_tg or self.pending_shutdown
        has_next_step = (not stopping) and steps_left > 0 and (
            wants_screen
            or (tg_read is not None and self._tg is not None)
            or (next_hint is not None)
        )

        if has_next_step and interim_text and self._tg and not self._aborted and not self._cancel_current:
            outgoing_interim = self._format_tg_text(interim_text)
            ok, _ = self._tg.send_to_current_chat(outgoing_interim)
            if ok:
                step_notes.append(f"Отправлено в чат: «{interim_text}».")

        # 3. Просмотр экрана
        if not stopping and wants_screen and steps_left > 0:
            time.sleep(0.3)
            img_path = self._capture_screen()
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
            fail_msg = "Не получилось сделать скриншот экрана, прости!"
            if self._tg and not self._aborted and not self._cancel_current:
                self._tg.send_to_current_chat(self._format_tg_text(fail_msg))
            return "sad", f"[{chat_name}] {fail_msg}"

        # 4. Чтение текущего или другого чата
        if not stopping and tg_read and steps_left > 0 and self._tg:
            target_chat, limit = tg_read
            if target_chat.lower() == chat_name.lower():
                deeper = self._tg.get_recent_history(limit=max(10, min(30, limit)))
                merged_ctx = "\n".join(p for p in (extra_context, *step_notes) if p).strip()
                return self.reply_in_tg_chat(
                    chat_name,
                    incoming_messages=incoming_messages,
                    history_override=deeper,
                    extra_context=merged_ctx,
                    steps_left=steps_left - 1,
                )

            ok, err, lines = self._tg.read_chat_messages(target_chat, limit=limit, return_to=chat_name)
            if ok:
                block = "\n".join(lines) if lines else "(нет текстовых сообщений)"
                step_notes.append(f"Чат «{target_chat}»:\n{block}")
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

        # 5. Самозапуск следующего шага ([SYS_CMD: next])
        if not stopping and next_hint is not None and steps_left > 0:
            step_notes.append(f"Следующий шаг: {next_hint or 'продолжи/дай другой вариант'}.")
            merged_ctx = "\n".join(p for p in (extra_context, *step_notes) if p).strip()
            return self.reply_in_tg_chat(
                chat_name,
                incoming_messages=incoming_messages,
                history_override=history,
                extra_context=merged_ctx,
                steps_left=steps_left - 1,
            )

        # 6. Финальный ответ в текущий чат
        final_reply = interim_text
        if not final_reply and sys_results:
            final_reply = sys_results[-1][1]
        if not final_reply:
            return "neutral", ""

        time.sleep(random.uniform(1.5, 3.5))
        outgoing = self._format_tg_text(final_reply)
        if self._tg and not self._aborted and not self._cancel_current:
            ok, err = self._tg.send_to_current_chat(outgoing)
            if not ok:
                return "sad", f"Не смогла отправить в «{chat_name}»: {err}"
        return emotion, f"[{chat_name}] {final_reply}"

    def comment_screen(self, image_path: str) -> tuple[str, str]:
        """Режим наблюдения: смотрит скриншот экрана и коротко комментирует или [SKIP]."""
        prompt = (
            "[Режим наблюдения: ты сама заглянула на экран пользователя. "
            "Коротко (1–2 предложения), живо и естественно прокомментируй, чем он сейчас занят. "
            "Если экран пустой или с прошлого раза ничего не изменилось — ответь строго: [SKIP].]"
        )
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
        clean = _RE_CLEAN_TAGS.sub("", clean).strip()
        return emotion, clean

    def send_message(
        self,
        text: str,
        include_time: bool = True,
        image_path: str | None = None,
        raw_mode: bool = False,
        steps_left: int = 4,
        allow_more_retry: bool = True,
        include_memory: bool = True,
    ) -> tuple[str, str]:
        if not self._initialized:
            raise RuntimeError("DeepSeekClient не запущен")

        self._page.bring_to_front()
        before_count, before_last = self._get_response_state()

        if image_path:
            self._attach_image(image_path)

        prefix_parts: list[str] = []
        if include_time:
            self._msg_counter += 1
            prefix_parts.append(get_time_context())

        remind_now = include_memory and self._should_remind_memory(text)
        if remind_now:
            mem_note = format_memory_reminder()
            if mem_note:
                prefix_parts.append(mem_note)
            mark_memory_synced()

        if not raw_mode and include_time:
            hints_note = self._build_context_hints(text, include_full_card=remind_now)
            if hints_note:
                prefix_parts.append(hints_note)
                
        payload = f"{' '.join(prefix_parts)}\n{text}" if prefix_parts else text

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
                        return (
                            parse_emotion(current)
                            if raw_mode
                            else self._handle_reply(
                                current,
                                steps_left=steps_left,
                                allow_more_retry=allow_more_retry,
                            )
                        )
                else:
                    last_text = current
                    stable_ticks = 0
            time.sleep(0.45)

        if self._aborted or self._cancel_current:
            return "neutral", ""

        self._save_chat_url()
        fallback = last_text or "[NEUTRAL] Хм, я что-то задумалась, напиши ещё разок..."
        return (
            parse_emotion(fallback)
            if raw_mode
            else self._handle_reply(
                fallback,
                steps_left=steps_left,
                allow_more_retry=allow_more_retry,
            )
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

    def close(self) -> None:
        self._sys.stop_music()
        self._close_browser()
