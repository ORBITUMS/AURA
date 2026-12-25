from datetime import datetime
from pathlib import Path
import re
import time
from playwright.sync_api import sync_playwright

from config import (
    BROWSER_PROFILE_DIR,
    CHAT_URL_FILE,
    DEEPSEEK_URL,
    HEADLESS,
    PERSONA_PROMPT,
    RESUME_PROMPT,
    VALID_EMOTIONS,
)
from core.settings import load_settings, update_settings
from core.telegram_web import TelegramWebClient


def parse_emotion(raw_text: str) -> tuple[str, str]:
    match = re.match(r"^\s*\[([A-Za-z]+)\]\s*(.*)", raw_text, flags=re.DOTALL)
    if match:
        tag = match.group(1).lower()
        clean_text = match.group(2).strip()
        if tag in VALID_EMOTIONS:
            return tag, clean_text
    if "❤" in raw_text or "<3" in raw_text:
        return "love", raw_text.strip()
    return "neutral", raw_text.strip()


def extract_tg_command(text: str) -> tuple[str, tuple[str, str] | None]:
    """Извлекает [TG_SEND: Чат | Сообщение] и возвращает очищенный текст + команду."""
    match = re.search(r"\[TG_SEND:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]", text, flags=re.DOTALL)
    if not match:
        return text, None
    chat_name = match.group(1).strip()
    msg_text = match.group(2).strip()
    clean = (text[:match.start()] + text[match.end():]).strip()
    return clean, (chat_name, msg_text)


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
    def __init__(self):
        self._pw = None
        self._context = None
        self._page = None
        self._tg: TelegramWebClient | None = None
        self._initialized = False
        self._aborted = False

        settings = load_settings()
        self.is_first_run = not CHAT_URL_FILE.exists() and "show_browser" not in settings
        self.tg_enabled = bool(settings.get("tg_enabled", True))
        self.tg_auto = bool(settings.get("tg_auto", False))
        show_browser = True if self.is_first_run else bool(settings.get("show_browser", not HEADLESS))
        self._headless = not show_browser

    def abort(self) -> None:
        self._aborted = True

    def set_tg_enabled(self, enabled: bool) -> None:
        self.tg_enabled = bool(enabled)
        update_settings(tg_enabled=self.tg_enabled)
        print(f"[Telegram] Отправка сообщений: {'включена' if self.tg_enabled else 'выключена'}")

    def set_tg_auto(self, enabled: bool) -> None:
        self.tg_auto = bool(enabled)
        update_settings(tg_auto=self.tg_auto)
        print(f"[Telegram] Автономная отправка без спроса: {'включена' if self.tg_auto else 'выключена'}")

    def open_telegram(self) -> None:
        if self._tg:
            self._tg.open_for_login()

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

    def _wait_for_history(self, timeout: float = 5.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline and not self._aborted:
            if len(self._get_responses()) > 0:
                return True
            time.sleep(0.3)
        return False

    def _goto_with_retry(self, url: str, retries: int = 4) -> None:
        last_err = None
        for attempt in range(retries):
            if self._aborted:
                return
            try:
                self._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                return
            except Exception as e:
                last_err = e
                msg = str(e)
                if any(
                    k in msg
                    for k in (
                        "ERR_NETWORK_CHANGED",
                        "ERR_INTERNET_DISCONNECTED",
                        "ERR_CONNECTION",
                        "ERR_NAME_NOT_RESOLVED",
                    )
                ):
                    print(f"[Network] Моргнула сеть ({attempt + 1}/{retries}), пробую снова...")
                    time.sleep(2.0)
                else:
                    raise
        if last_err:
            raise last_err

    def _launch_browser(self) -> None:
        self._pw = sync_playwright().start()
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_PROFILE_DIR),
            headless=self._headless,
            viewport={"width": 1100, "height": 800},
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        self._tg = TelegramWebClient(self._context)

    def _open_deepseek_page(self) -> bool:
        saved_url = self._load_saved_url()
        resuming = False

        if saved_url:
            self._goto_with_retry(saved_url)
            self._page.wait_for_selector("textarea", timeout=120_000)
            resuming = self._wait_for_history(timeout=5.0)

        if not resuming:
            if self._page.url != DEEPSEEK_URL:
                self._goto_with_retry(DEEPSEEK_URL)
                self._page.wait_for_selector("textarea", timeout=120_000)
            time.sleep(1.0)

        self._disable_thinking_and_search()
        return resuming

    def set_headless(self, headless: bool) -> None:
        update_settings(show_browser=not headless)
        if self._headless == headless and self._context is not None:
            return

        self._save_chat_url()
        self.close()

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

        prompt = RESUME_PROMPT if resuming else PERSONA_PROMPT
        emotion, reply = self.send_message(prompt, include_time=True)
        self._save_chat_url()
        return emotion, reply

    def reset_memory(self) -> tuple[str, str]:
        if CHAT_URL_FILE.exists():
            CHAT_URL_FILE.unlink()

        self._page.bring_to_front()
        self._goto_with_retry(DEEPSEEK_URL)
        self._page.wait_for_selector("textarea", timeout=60_000)
        time.sleep(1.0)

        self._disable_thinking_and_search()
        emotion, reply = self.send_message(PERSONA_PROMPT, include_time=True)
        self._save_chat_url()
        return emotion, reply

    def _disable_thinking_and_search(self) -> None:
        keywords = [
            "DeepThink",
            "Глубокое мышление",
            "Рассуждение",
            "Умный поиск",
            "Search",
            "Поиск",
        ]
        js_is_active = """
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
                const colors = [st.color, st.backgroundColor, st.borderColor];
                for (const c of colors) {
                    const m = c.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
                    if (m) {
                        const r = parseInt(m[1]), g = parseInt(m[2]), b = parseInt(m[3]);
                        if (b > 150 && b > r + 35) return true;
                    }
                }
            }
            return false;
        }
        """
        for kw in keywords:
            try:
                loc = self._page.locator("div[role='button'], button").filter(has_text=kw)
                count = loc.count()
                for i in range(count):
                    btn = loc.nth(i)
                    if btn.is_visible() and btn.evaluate(js_is_active):
                        btn.click()
                        time.sleep(0.25)
            except Exception:
                pass

    def _attach_image(self, image_path: str) -> None:
        path = str(Path(image_path).resolve())
        file_inputs = self._page.locator("input[type='file']")
        if file_inputs.count() > 0:
            file_inputs.first.set_input_files(path)
        else:
            with self._page.expect_file_chooser(timeout=5000) as fc_info:
                self._page.locator("div[role='button']:has(svg), button:has(svg)").nth(-2).click()
            fc_info.value.set_files(path)

        time.sleep(2.0)

    def _get_responses(self) -> list[str]:
        for selector in [".ds-markdown", "[class*='markdown']"]:
            elements = self._page.locator(selector).all()
            if elements:
                return [el.inner_text().strip() for el in elements if el.inner_text().strip()]
        return []

    def _handle_reply(self, raw_text: str, is_live: bool = False) -> tuple[str, str]:
        if re.match(r"^\s*(?:\[[A-Za-z]+\]\s*)?\[?SKIP\]?\s*$", raw_text, flags=re.IGNORECASE):
            return "skip", ""

        emotion, clean_text = parse_emotion(raw_text)
        clean_text, tg_cmd = extract_tg_command(clean_text)

        if tg_cmd:
            chat_name, msg_text = tg_cmd
            if not self.tg_enabled:
                print("[Telegram] Отправка заблокирована (выключено в настройках).")
                if is_live:
                    return emotion, clean_text
                return "shy", "У меня сейчас выключен доступ к Telegram — поставь галочку в настройках!"

            if is_live and not self.tg_auto:
                print("[Telegram] Автономная отправка заблокирована (галочка «без спроса» выключена).")
                return emotion, clean_text

            if self._tg:
                ok, status_msg = self._tg.send_message(chat_name, msg_text)
                print(f"[Telegram] {status_msg}")
                if not ok:
                    return "sad", status_msg

                report = f"(Написала в ТГ → {chat_name}: «{msg_text}»)"
                if not clean_text:
                    clean_text = report
                elif chat_name.lower() not in clean_text.lower():
                    clean_text = f"{clean_text}\n{report}"

        return emotion, clean_text

    def send_live_check(self, image_path: str) -> tuple[str, str]:
        """Автономная проверка экрана в режиме «Живая»."""
        if self.tg_enabled and self.tg_auto:
            tg_hint = (
                "Тебе разрешено писать в Telegram без спроса: если видишь повод написать кому-то, "
                "добавь в конце [TG_SEND: Имя чата | Текст] и обязательно скажи пользователю, кому и что написала."
            )
        else:
            tg_hint = "В Telegram сейчас ничего не отправляй."

        prompt = (
            "[АВТОПРОВЕРКА ЭКРАНА] Посмотри на скриншот. "
            "Если на экране происходит что-то важное, интересное или нужно что-то сделать/подсказать — "
            f"коротко отреагируй в характере. {tg_hint} "
            "Если ничего нового не произошло и вмешиваться не нужно — ответь строго: [SKIP]"
        )
        return self.send_message(prompt, include_time=True, image_path=image_path, is_live=True)

    def send_message(
        self,
        text: str,
        include_time: bool = True,
        image_path: str | None = None,
        is_live: bool = False,
    ) -> tuple[str, str]:
        if not self._initialized:
            raise RuntimeError("DeepSeekClient не запущен")

        self._page.bring_to_front()

        before_responses = self._get_responses()
        before_count = len(before_responses)
        before_last = before_responses[-1] if before_responses else ""

        if image_path:
            self._attach_image(image_path)

        # Подсказываем модели, если включена автономная отправка в ТГ при обычном общении
        auto_note = ""
        if not is_live and self.tg_enabled and self.tg_auto:
            auto_note = (
                "[Разрешено писать в ТГ без спроса через [TG_SEND: Чат | Текст]; "
                "если напишешь — в конце ответа обязательно скажи, кому написала] "
            )

        payload = f"{get_time_context()} {auto_note}{text}" if include_time else text

        textarea = self._page.locator("textarea").first
        textarea.click()
        textarea.fill(payload)
        time.sleep(0.2)
        textarea.press("Enter")

        retry_deadline = time.time() + (10.0 if image_path else 1.5)
        while time.time() < retry_deadline and not self._aborted:
            time.sleep(0.45)
            try:
                if not textarea.input_value().strip():
                    break
                textarea.press("Enter")
            except Exception:
                break

        deadline = time.time() + (60 if image_path else 45)
        last_text = ""
        stable_ticks = 0

        while time.time() < deadline and not self._aborted:
            responses = self._get_responses()
            has_new = (len(responses) > before_count) or (
                bool(responses) and responses[-1] != before_last
            )
            if has_new:
                current = responses[-1]
                if current and current == last_text:
                    stable_ticks += 1
                    if stable_ticks >= 3:
                        self._save_chat_url()
                        return self._handle_reply(current, is_live=is_live)
                else:
                    last_text = current
                    stable_ticks = 0
            time.sleep(0.4)

        if self._aborted:
            return "neutral", ""

        self._save_chat_url()
        if is_live and not last_text:
            return "skip", ""
        return self._handle_reply(
            last_text or "[NEUTRAL] Хм, я что-то задумалась, напиши ещё разок...",
            is_live=is_live,
        )

    def close(self) -> None:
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