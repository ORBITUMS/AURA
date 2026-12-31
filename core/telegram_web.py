# AURA 5.9
import base64
import mimetypes
from pathlib import Path
import random
import time

try:
    from patchright.sync_api import BrowserContext, Page
except ImportError:
    from playwright.sync_api import BrowserContext, Page

from config import TELEGRAM_WEB_URL, TG_CHAT_HISTORY_LIMIT, TG_PREFIX_STYLES, TG_PREFIX_TEXT
from core.module_manager import get_assistant_name
from core.settings import get_aura_tag, get_owner_aliases, load_settings

_MSG_BOX_SELECTORS = (
    ".chat.active .input-message-container .input-message-input[contenteditable='true']:not(.input-field-input-fake)",
    ".input-message-container .input-message-input[contenteditable='true']:not(.input-field-input-fake)",
    ".input-message-container [contenteditable='true']",
    "div.input-message-input[contenteditable='true']",
)

_ALLOWED_INLINE_BOTS = ("@gif", "@pic", "@vid", "@sticker", "@wiki")

_INLINE_RESULT_SELECTORS = (
    ".inline-helper .inline-helper-result",
    ".inline-helper .media-sticker-wrapper",
    ".inline-helper .gif-item",
    ".autocomplete-helper .inline-helper-result",
    ".autocomplete-helper .autocomplete-peer-helper-list-element",
    ".autocomplete-helper .super-sticker",
)

# Точечный мьют ТОЛЬКО для web.telegram.org — звук SoundCloud в соседней вкладке Chromium остаётся нетронутым!
JS_MUTE_TELEGRAM_ONLY = """
(() => {
    try {
        if (!location.hostname || !location.hostname.includes('telegram.org')) return;
        if (window.__auraTgMuted) return;
        window.__auraTgMuted = true;

        const origPlay = HTMLMediaElement.prototype.play;
        HTMLMediaElement.prototype.play = function(...args) {
            try { this.muted = true; this.volume = 0; } catch (e) {}
            return Promise.resolve();
        };

        const OrigAudio = window.Audio;
        if (OrigAudio) {
            window.Audio = function(...args) {
                const a = new OrigAudio(...args);
                try { a.muted = true; a.volume = 0; } catch (e) {}
                return a;
            };
            window.Audio.prototype = OrigAudio.prototype;
        }

        const silenceAll = () => {
            document.querySelectorAll('audio, video').forEach(el => {
                try { el.muted = true; el.volume = 0; } catch (e) {}
            });
        };
        silenceAll();
        const obs = new MutationObserver(silenceAll);
        if (document.documentElement) {
            obs.observe(document.documentElement, { childList: true, subtree: true });
        }
    } catch (e) {}
})();
"""

_JS_READ_HISTORY = """
(limit) => {
    const root =
        document.querySelector('.chat.tabs-tab.active') ||
        document.querySelector('#column-center .chat.active') ||
        document.querySelector('.chat.active') ||
        document;

    const bubbles = Array.from(root.querySelectorAll('.bubble[data-mid]'));
    bubbles.sort((a, b) =>
        parseInt(a.getAttribute('data-mid') || '0', 10) -
        parseInt(b.getAttribute('data-mid') || '0', 10)
    );
    const out = [];
    let lastSender = 'Собеседник';
    for (const b of bubbles) {
        const isIn = b.classList.contains('is-in');
        const isOut = b.classList.contains('is-out');
        if (!isIn && !isOut) continue;
        const mid = parseInt(b.getAttribute('data-mid') || '0', 10);
        if (!mid) continue;

        let sender = isOut ? 'Пользователь' : lastSender;
        if (isIn) {
            const nameEl = b.querySelector('.name .peer-title, .bubble-name .peer-title, .colored-name, .peer-title');
            if (nameEl && nameEl.innerText.trim()) {
                sender = nameEl.innerText.trim();
                lastSender = sender;
            }
        }

        const msgEl = b.querySelector('.message');
        if (!msgEl) continue;
        const clone = msgEl.cloneNode(true);
        clone.querySelectorAll('.time, .reactions, .reply, .translatable-message-button').forEach(e => e.remove());
        const text = (clone.innerText || '').trim();
        if (text) out.push([mid, isIn ? 'in' : 'out', sender, text]);
    }
    return out.slice(-limit);
}
"""


class TelegramWebClient:
    def __init__(self, context: BrowserContext):
        self._context = context
        self._aura_mids: set[int] = set()
        self._page: Page | None = None
        self._last_seen_mid: int = 0
        self._reply_target_mid: int = 0
        self._active_chat: str | None = None
        self.last_poll_from_owner: bool = True

        # Регистрируем перехватчик звука на уровне контекста (срабатывает ТОЛЬКО на telegram.org)
        if bool(load_settings().get("tg_mute_audio", True)):
            try:
                self._context.add_init_script(JS_MUTE_TELEGRAM_ONLY)
            except Exception:
                pass

    def _apply_mute_if_needed(self, page: Page) -> None:
        if not bool(load_settings().get("tg_mute_audio", True)):
            return
        try:
            if "telegram.org" in (page.url or ""):
                page.evaluate(JS_MUTE_TELEGRAM_ONLY)
        except Exception:
            pass

    def _default_limit(self) -> int:
        saved = load_settings().get("tg_history_limit", TG_CHAT_HISTORY_LIMIT)
        try:
            return max(5, min(30, int(saved)))
        except Exception:
            return TG_CHAT_HISTORY_LIMIT

    def _is_aura_message(self, raw_text: str) -> bool:
        """Определяет по верхней подписи (общему тегу), что сообщение отправила сама помощница."""
        first_line = raw_text.splitlines()[0].strip() if raw_text else ""
        if not first_line:
            return False

        name_low = get_assistant_name().lower()
        cur_tag = get_aura_tag().strip()
        prefixes = {cur_tag, TG_PREFIX_TEXT, *TG_PREFIX_STYLES}

        if first_line.lower().startswith(("аура:", f"{name_low}:")):
            return True
        for p in prefixes:
            if p and (first_line == p or first_line.startswith(p)):
                return True
        return False

    @staticmethod
    def _is_owner_sender(side: str, sender: str) -> bool:
        if side == "out":
            return True
        aliases = get_owner_aliases()
        if not aliases:
            return False
        low_sender = sender.strip().lower()
        return any(a == low_sender or a in low_sender for a in aliases)

    def _ensure_page(self) -> Page:
        if self._page is None or self._page.is_closed():
            for p in self._context.pages:
                if "web.telegram.org" in p.url:
                    self._page = p
                    break
            if self._page is None:
                self._page = self._context.new_page()
                self._page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")
        self._apply_mute_if_needed(self._page)
        return self._page

    def open_for_login(self) -> None:
        page = self._ensure_page()
        if "web.telegram.org" not in page.url:
            page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")
        self._apply_mute_if_needed(page)
        page.bring_to_front()

    def _get_open_chat_title(self, page: Page) -> str:
        for sel in (
            ".chat.tabs-tab.active .chat-info .peer-title",
            ".chat.active .chat-info .peer-title",
            ".chat.active .top .peer-title",
            ".chat-info .peer-title",
        ):
            try:
                title_el = page.locator(sel).first
                if title_el.is_visible():
                    return title_el.inner_text().strip()
            except Exception:
                pass
        return ""

    def _open_forum_topic_if_needed(self, page: Page) -> None:
        """Если открыта группа-форум (список тем), заходит в основную/первую тему, чтобы появилось поле ввода."""
        try:
            if self._find_visible_msg_box(page) is not None:
                return
            topics = page.locator(".forum-topic, .chatlist-chat[data-thread-id], .topic-item")
            if topics.count() > 0 and topics.first.is_visible():
                topics.first.click()
                time.sleep(0.6)
        except Exception:
            pass

    def _wait_chat_loaded(self, page: Page, expected_name: str, timeout: float = 4.0) -> None:
        deadline = time.time() + timeout
        needle = expected_name.lower()
        while time.time() < deadline:
            title = self._get_open_chat_title(page)
            has_bubbles = False
            try:
                has_bubbles = page.locator(".chat.active .bubble[data-mid], .bubble[data-mid]").count() > 0
            except Exception:
                pass
            if title and needle in title.lower() and has_bubbles:
                time.sleep(0.25)
                self._open_forum_topic_if_needed(page)
                return
            time.sleep(0.2)
        self._open_forum_topic_if_needed(page)

    def _find_visible_msg_box(self, page: Page):
        for sel in _MSG_BOX_SELECTORS:
            loc = page.locator(sel)
            for i in range(loc.count()):
                el = loc.nth(i)
                try:
                    if el.is_visible():
                        return el
                except Exception:
                    pass
        return None

    def _select_chat(self, page: Page, chat_name: str) -> tuple[bool, str]:
        clean_name = chat_name.strip().strip("«»\"'")
        if not clean_name:
            return False, "Не указано название чата."

        if "web.telegram.org" not in page.url:
            page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")
        self._apply_mute_if_needed(page)

        current_title = self._get_open_chat_title(page)
        if current_title and clean_name.lower() in current_title.lower():
            return True, "OK"

        search_input = page.locator("input.input-search-input").first
        try:
            search_input.wait_for(state="visible", timeout=8000)
        except Exception:
            return False, "Сначала войди в Telegram Web (включи показ браузера и отсканируй QR)."

        title_filter = page.locator(".peer-title", has_text=clean_name)
        local_chat = (
            page.locator("#folders-container .chatlist-chat, .chatlist-top .chatlist-chat")
            .filter(has=title_filter)
            .first
        )
        if local_chat.count() > 0:
            try:
                if local_chat.is_visible():
                    local_chat.click()
                    self._wait_chat_loaded(page, clean_name)
                    print(f"[Telegram] Открыт из списка: «{self._get_open_chat_title(page)}»")
                    return True, "OK"
            except Exception:
                pass

        search_input.click()
        search_input.fill("")
        search_input.press_sequentially(clean_name, delay=random.randint(30, 65))
        time.sleep(1.5)

        candidates = page.locator(
            "#search-container .search-group-contacts .chatlist-chat, "
            "#search-container .chatlist-chat"
        )
        target = candidates.filter(has=page.locator(".peer-title", has_text=clean_name)).first
        if target.count() == 0:
            target = candidates.first

        if target.count() == 0:
            try:
                search_input.fill("")
                page.keyboard.press("Escape")
            except Exception:
                pass
            return False, f"Не нашла чат «{clean_name}» в Telegram."

        target.click()
        self._wait_chat_loaded(page, clean_name)

        try:
            search_input.fill("")
            page.keyboard.press("Escape")
        except Exception:
            pass

        print(f"[Telegram] Открыт через поиск: «{self._get_open_chat_title(page)}»")
        return True, "OK"

    def _read_history_dom(self, page: Page, limit: int | None = None) -> list[tuple[int, str, str]]:
        lim = limit if limit is not None else self._default_limit()
        try:
            items = page.evaluate(_JS_READ_HISTORY, lim)
        except Exception:
            return []

        bot_name = get_assistant_name()
        result: list[tuple[int, str, str]] = []
        for mid, side, sender, raw_text in items:
            mid_int = int(mid)
            txt = str(raw_text).strip()
            if side == "out":
                if mid_int in self._aura_mids or self._is_aura_message(txt):
                    result.append((mid_int, "aura", f"{bot_name} (ты): {txt}"))
                else:
                    result.append((mid_int, "user", f"Пользователь: {txt}"))
            else:
                if self._is_owner_sender(side, sender):
                    result.append((mid_int, "user", f"Пользователь: {txt}"))
                else:
                    result.append((mid_int, "in", f"{sender}: {txt}"))
        return result

    def _mark_latest_as_aura(self, page: Page) -> None:
        history = self._read_history_dom(page, limit=5)
        if history:
            latest_mid = max(mid for mid, _, _ in history)
            self._aura_mids.add(latest_mid)
            self._last_seen_mid = max(self._last_seen_mid, latest_mid)

    def get_recent_history(self, limit: int | None = None) -> list[str]:
        if not self._page or self._page.is_closed():
            return []
        history = self._read_history_dom(self._page, limit=limit)
        return [txt for _, _, txt in history]

    def read_chat_messages(
        self,
        chat_name: str,
        limit: int = 10,
        return_to: str | None = None,
    ) -> tuple[bool, str, list[str]]:
        limit = max(1, min(2500, int(limit)))
        if limit > 30:
            return self.read_full_chat_history(
                chat_name,
                limit=limit,
                return_to=return_to,
                scroll_back_to_bottom=True,
            )

        page = self._ensure_page()
        page.bring_to_front()

        ok, err = self._select_chat(page, chat_name)
        if not ok:
            return False, err, []

        history = self._read_history_dom(page, limit=limit)
        lines = [txt for _, _, txt in history]
        if len(lines) < limit and limit > 15:
            return self.read_full_chat_history(
                chat_name,
                limit=limit,
                return_to=return_to,
                scroll_back_to_bottom=True,
            )

        print(f"[Telegram] Прочитано {len(lines)} сообщ. из «{chat_name}» (запрошено {limit})")

        if return_to and return_to.lower() != chat_name.lower():
            self._select_chat(page, return_to)

        return True, "OK", lines

    def stop_chat_mode(self) -> None:
        self._active_chat = None
        self._last_seen_mid = 0
        self._reply_target_mid = 0
        self.last_poll_from_owner = True

    def open_chat_for_mode(self, chat_name: str) -> tuple[bool, str, list[str], bool]:
        page = self._ensure_page()
        page.bring_to_front()
        ok, err = self._select_chat(page, chat_name)
        if not ok:
            return False, err, [], False

        history = self._read_history_dom(page, limit=self._default_limit())
        self._last_seen_mid = max((mid for mid, _, _ in history), default=0)
        self._active_chat = chat_name
        self._reply_target_mid = 0

        lines = [txt for _, _, txt in history]
        last_needs_reply = bool(history) and history[-1][1] != "aura"
        self.last_poll_from_owner = bool(history) and history[-1][1] == "user"
        if last_needs_reply and history:
            self._reply_target_mid = history[-1][0]

        print(
            f"[TG Chat] Открыт «{chat_name}», сообщений в контексте: {len(lines)}, "
            f"нужен ответ: {last_needs_reply}, от хозяина: {self.last_poll_from_owner}"
        )
        status_txt = (
            f"Открыла «{chat_name}», читаю переписку…"
            if last_needs_reply
            else f"Зашла в «{chat_name}» — новых сообщений пока нет, жду!"
        )
        return True, status_txt, lines, last_needs_reply

    @staticmethod
    def _is_dot_consent(txt: str) -> bool:
        body = txt.split(":", 1)[1].strip() if ":" in txt else txt.strip()
        return body in (".", "…", "..")

    def _delete_message_by_mid(self, page: Page, mid: int) -> bool:
        """Удаляет сообщение по data-mid (например точку-согласие '.') через контекстное меню Telegram Web K."""
        if not mid:
            return False
        try:
            bub = page.locator(f".chat.active .bubble[data-mid='{mid}'], .bubble[data-mid='{mid}']").first
            if bub.count() == 0 or not bub.is_visible():
                return False
            bub.click(button="right")
            time.sleep(0.25)
            del_item = page.locator(
                ".btn-menu-item:has-text('Удалить'), .btn-menu-item:has-text('Delete')"
            ).first
            if del_item.count() == 0 or not del_item.is_visible():
                page.keyboard.press("Escape")
                return False
            del_item.click()
            time.sleep(0.25)
            confirm = page.locator(
                ".popup-delete-message .btn.danger, .popup .btn.danger, "
                "button:has-text('Удалить'), button:has-text('Delete')"
            ).last
            if confirm.count() > 0 and confirm.is_visible():
                confirm.click()
                time.sleep(0.25)
            print(f"[TG Chat] Удалена точка-согласие (mid={mid}).")
            return True
        except Exception as e:
            print(f"[TG Chat] Не удалось удалить точку (mid={mid}): {e}")
            return False

    def _select_reply_to_mid(self, page: Page, mid: int) -> bool:
        """Выбирает «Ответить» (native Reply) на конкретное сообщение data-mid внутри Telegram Web K."""
        if not mid:
            return False
        try:
            bub = page.locator(f".chat.active .bubble[data-mid='{mid}'], .bubble[data-mid='{mid}']").first
            if bub.count() == 0 or not bub.is_visible():
                return False
            bub.click(button="right")
            time.sleep(0.2)
            rep_item = page.locator(
                ".btn-menu-item:has-text('Ответить'), .btn-menu-item:has-text('Reply')"
            ).first
            if rep_item.count() > 0 and rep_item.is_visible():
                rep_item.click()
                time.sleep(0.2)
                return True
            page.keyboard.press("Escape")
            # Фоллбэк: двойной клик по пузырю сообщения в Telegram Web K включает Reply
            bub.dblclick()
            time.sleep(0.2)
            return True
        except Exception as e:
            print(f"[TG Chat] Не удалось выбрать Reply на mid={mid}: {e}")
            return False

    def poll_new_messages(self) -> list[str]:
        if not self._page or self._page.is_closed() or not self._active_chat:
            return []
        history = self._read_history_dom(self._page, limit=self._default_limit())
        new_texts: list[str] = []
        has_owner = False
        max_mid = self._last_seen_mid
        target_mid = 0

        for idx_h, (mid, role, txt) in enumerate(history):
            if mid > self._last_seen_mid:
                if mid > max_mid:
                    max_mid = mid
                if role == "user" and self._is_dot_consent(txt):
                    # Точка '.' от хозяина: 1) удаляем точку, 2) принимаем как согласие ответить на предыдущее сообщение!
                    self._delete_message_by_mid(self._page, mid)
                    prev_msg = ""
                    for p_mid, p_role, p_txt in reversed(history[:idx_h]):
                        if p_role != "aura" and not self._is_dot_consent(p_txt):
                            target_mid = p_mid
                            prev_msg = p_txt
                            break
                    has_owner = True
                    new_texts.append(
                        f"Пользователь: [Согласие точкой — ответь на сообщение: «{prev_msg}»]"
                        if prev_msg
                        else "Пользователь: [Согласие точкой — ответь в чат]"
                    )
                elif role != "aura":
                    new_texts.append(txt)
                    target_mid = mid
                    if role == "user":
                        has_owner = True
        self._last_seen_mid = max_mid
        if new_texts:
            self.last_poll_from_owner = has_owner
            if target_mid:
                self._reply_target_mid = target_mid
        return new_texts

    def send_to_current_chat(
        self,
        text: str,
        human_typing: bool = False,
        reply_to_mid: int = 0,
    ) -> tuple[bool, str]:
        page = self._ensure_page()
        if reply_to_mid:
            self._select_reply_to_mid(page, reply_to_mid)

        msg_box = None
        deadline = time.time() + 5.0
        while time.time() < deadline:
            msg_box = self._find_visible_msg_box(page)
            if msg_box is not None:
                break
            time.sleep(0.25)

        if msg_box is None:
            return False, "Поле ввода в чате недоступно (возможно, открыт канал или не выбран чат)."

        msg_box.click()
        time.sleep(random.uniform(0.3, 0.7) if human_typing else random.uniform(0.15, 0.35))

        parts = text.splitlines()
        for idx, line in enumerate(parts):
            if line:
                if human_typing:
                    page.keyboard.type(line, delay=random.randint(45, 95))
                else:
                    page.keyboard.insert_text(line)
            if idx < len(parts) - 1:
                page.keyboard.press("Shift+Enter")

        time.sleep(random.uniform(0.45, 1.05) if human_typing else random.uniform(0.2, 0.45))
        page.keyboard.press("Enter")
        time.sleep(0.6)

        self._mark_latest_as_aura(page)
        return True, "OK"

    def send_inline_query(self, inline_cmd: str) -> tuple[bool, str]:
        clean = " ".join(inline_cmd.strip().split())
        parts = clean.split(" ", 1)
        bot_tag = parts[0].lower() if parts else ""
        query = parts[1].strip() if len(parts) > 1 else ""

        if bot_tag not in _ALLOWED_INLINE_BOTS or not query:
            return False, f"Поддерживаются только inline-запросы {', '.join(_ALLOWED_INLINE_BOTS)} с текстом."

        page = self._ensure_page()
        msg_box = self._find_visible_msg_box(page)
        if msg_box is None:
            return False, "Поле ввода в Telegram недоступно."

        try:
            msg_box.click()
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            time.sleep(0.15)

            page.keyboard.insert_text(f"{bot_tag} {query}")
            time.sleep(0.4)

            deadline = time.time() + 5.5
            chosen = None
            while time.time() < deadline and chosen is None:
                for sel in _INLINE_RESULT_SELECTORS:
                    loc = page.locator(sel)
                    cnt = loc.count()
                    if cnt > 0:
                        visible_indices: list[int] = []
                        for idx in range(min(cnt, 6)):
                            try:
                                if loc.nth(idx).is_visible():
                                    visible_indices.append(idx)
                            except Exception:
                                pass
                        if visible_indices:
                            chosen = loc.nth(random.choice(visible_indices))
                            break
                if chosen is None:
                    time.sleep(0.3)

            if chosen is None:
                msg_box.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                return False, f"Бот {bot_tag} не вернул результатов по запросу «{query}»."

            chosen.click()
            time.sleep(0.8)
            self._mark_latest_as_aura(page)
            print(f"[Telegram Inline] Отправлено через {bot_tag} «{query}»")
            return True, f"Отправила через {bot_tag} ({query})."
        except Exception as e:
            print(f"[Telegram Inline] Ошибка ({bot_tag}): {e}")
            return False, f"Не удалось отправить через {bot_tag}: {e}"

    def send_message(
        self,
        chat_name: str,
        text: str,
        return_to: str | None = None,
        human_typing: bool = False,
    ) -> tuple[bool, str]:
        page = self._ensure_page()
        page.bring_to_front()
        ok, err = self._select_chat(page, chat_name)
        if not ok:
            return False, err
        ok, err = self.send_to_current_chat(text, human_typing=human_typing)
        if return_to and return_to.lower() != chat_name.lower():
            self._select_chat(page, return_to)
        if not ok:
            return False, f"Открыла «{chat_name}», но {err.lower()}"
        return True, f"Отправлено в «{chat_name}»."

    def _get_latest_mid(self, page: Page) -> int:
        history = self._read_history_dom(page, limit=5)
        return max((mid for mid, _, _ in history), default=0)

    def _drop_file_into_chat(self, page: Page, path: Path, mime_type: str = "application/octet-stream") -> bool:
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        return bool(
            page.evaluate(
                """
                ([b64, filename, mimeType]) => {
                    const bin = atob(b64);
                    const bytes = new Uint8Array(bin.length);
                    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
                    const file = new File([bytes], filename, { type: mimeType || "application/octet-stream" });
                    const dt = new DataTransfer();
                    dt.items.add(file);

                    const target =
                        document.querySelector(".chat.tabs-tab.active .bubbles") ||
                        document.querySelector(".chat.active .bubbles") ||
                        document.querySelector(".chat.active") ||
                        document.body;

                    for (const evName of ["dragenter", "dragover", "drop"]) {
                        const ev = new DragEvent(evName, {
                            bubbles: true,
                            cancelable: true,
                            dataTransfer: dt,
                        });
                        target.dispatchEvent(ev);
                    }
                    return true;
                }
                """,
                [b64, path.name, mime_type],
            )
        )

    def _wait_and_confirm_media_popup(self, page: Page, timeout: float = 6.0) -> bool:
        popup_btn_selectors = (
            ".popup-new-media button.btn-primary.btn-color-primary",
            ".popup-new-media .btn-primary",
            ".popup-send-photo .btn-primary",
            ".popup-container .popup-footer .btn-primary",
            ".popup-container .popup-header .btn-primary",
            "button.btn-primary:has-text('Send')",
            "button.btn-primary:has-text('Отправить')",
            ".popup .btn-primary",
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            for sel in popup_btn_selectors:
                loc = page.locator(sel)
                for idx in range(loc.count()):
                    btn = loc.nth(idx)
                    try:
                        if btn.is_visible():
                            # Даём Telegram Web полсекунды на рендер превью картинки перед кликом Send
                            time.sleep(0.45)
                            btn.click()
                            time.sleep(0.45)
                            # Если попап всё ещё открыт — дублируем Enter / повторный клик
                            if btn.is_visible():
                                try:
                                    page.keyboard.press("Enter")
                                    time.sleep(0.35)
                                except Exception:
                                    pass
                            if btn.is_visible():
                                try:
                                    btn.click(force=True)
                                except Exception:
                                    pass
                            return True
                    except Exception:
                        pass
            time.sleep(0.2)
        return False

    def send_audio_file(
        self,
        file_path: Path,
        chat_name: str | None = None,
        return_to: str | None = None,
    ) -> tuple[bool, str]:
        path = Path(file_path).resolve()
        if not path.is_file():
            return False, "Аудиофайл не найден."

        page = self._ensure_page()
        page.bring_to_front()

        if chat_name:
            ok, err = self._select_chat(page, chat_name)
            if not ok:
                return False, err

        before_mid = self._get_latest_mid(page)

        try:
            self._drop_file_into_chat(page, path, mime_type="audio/mpeg")
            confirmed = self._wait_and_confirm_media_popup(page, timeout=4.5)

            if not confirmed:
                attach_btn = page.locator(
                    ".chat.active .attach-file, .chat.active .btn-icon.tgico-attach, .chat.active button[class*='attach']"
                ).first
                if attach_btn.count() > 0 and attach_btn.is_visible():
                    attach_btn.click()
                    time.sleep(0.4)
                    doc_item = page.locator(
                        ".btn-menu-item:has-text('Document'), .btn-menu-item:has-text('Файл'), .btn-menu-item:has-text('Документ')"
                    ).first
                    if doc_item.count() > 0 and doc_item.is_visible():
                        with page.expect_file_chooser(timeout=4000) as fc_info:
                            doc_item.click()
                        fc_info.value.set_files(str(path))
                        confirmed = self._wait_and_confirm_media_popup(page, timeout=4.5)

            if not confirmed:
                return False, "Не появилось окно отправки файла в Telegram Web."

            sent_ok = False
            deadline = time.time() + 6.0
            while time.time() < deadline:
                if self._get_latest_mid(page) > before_mid:
                    sent_ok = True
                    break
                time.sleep(0.35)

            if sent_ok:
                self._mark_latest_as_aura(page)

            if chat_name and return_to and return_to.lower() != chat_name.lower():
                self._select_chat(page, return_to)

            target_lbl = f"в «{chat_name}»" if chat_name else "в текущий чат"
            if not sent_ok:
                return False, f"Файл не появился в чате {target_lbl} — проверь окно Telegram Web."

            print(f"[Telegram Voice] Отправлен MP3 {target_lbl}: {path.name}")
            return True, f"Отправила голосовое (MP3) {target_lbl}."
        except Exception as e:
            print(f"[Telegram Voice] Ошибка отправки MP3: {e}")
            return False, f"Не удалось отправить MP3 в Telegram: {e}"

    def send_file(
        self,
        file_path: Path,
        chat_name: str | None = None,
        return_to: str | None = None,
    ) -> tuple[bool, str]:
        path = Path(file_path).resolve()
        if not path.is_file():
            return False, f"Файл не найден: {file_path}"

        size_bytes = path.stat().st_size
        if size_bytes > 50 * 1024 * 1024:
            return False, f"Файл «{path.name}» слишком большой для быстрой отправки через Telegram Web (>50 МБ)."

        mime_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        page = self._ensure_page()
        page.bring_to_front()

        if chat_name:
            ok, err = self._select_chat(page, chat_name)
            if not ok:
                return False, err

        before_mid = self._get_latest_mid(page)

        try:
            confirmed = False
            if size_bytes <= 20 * 1024 * 1024:
                self._drop_file_into_chat(page, path, mime_type=mime_type)
                confirmed = self._wait_and_confirm_media_popup(page, timeout=5.0)

            if not confirmed:
                attach_btn = page.locator(
                    ".chat.active .attach-file, .chat.active .btn-icon.tgico-attach, .chat.active button[class*='attach']"
                ).first
                if attach_btn.count() > 0 and attach_btn.is_visible():
                    attach_btn.click()
                    time.sleep(0.4)
                    doc_item = page.locator(
                        ".btn-menu-item:has-text('Photo'), .btn-menu-item:has-text('Фото'), "
                        ".btn-menu-item:has-text('Document'), .btn-menu-item:has-text('Файл'), "
                        ".btn-menu-item:has-text('Документ')"
                    ).first if mime_type.startswith("image/") else page.locator(
                        ".btn-menu-item:has-text('Document'), .btn-menu-item:has-text('Файл'), "
                        ".btn-menu-item:has-text('Документ'), .btn-menu-item:has-text('Photo')"
                    ).first
                    if doc_item.count() > 0 and doc_item.is_visible():
                        with page.expect_file_chooser(timeout=4500) as fc_info:
                            doc_item.click()
                        fc_info.value.set_files(str(path))
                        confirmed = self._wait_and_confirm_media_popup(page, timeout=5.0)

            if not confirmed:
                return False, f"Не появилось окно отправки файла «{path.name}» в Telegram Web."

            sent_ok = False
            deadline = time.time() + 15.0
            while time.time() < deadline:
                if self._get_latest_mid(page) > before_mid:
                    sent_ok = True
                    break
                time.sleep(0.35)

            if sent_ok:
                self._mark_latest_as_aura(page)

            if chat_name and return_to and return_to.lower() != chat_name.lower():
                self._select_chat(page, return_to)

            target_lbl = f"в «{chat_name}»" if chat_name else "в текущий чат"
            if not sent_ok:
                return False, f"Файл «{path.name}» не появился {target_lbl} — проверь окно Telegram Web."

            print(f"[Telegram File] Отправлен файл {target_lbl}: {path.name}")
            return True, f"Отправила файл «{path.name}» {target_lbl}."
        except Exception as e:
            print(f"[Telegram File] Ошибка отправки {path.name}: {e}")
            return False, f"Не удалось отправить файл «{path.name}» в Telegram: {e}"

    def read_full_chat_history(
        self,
        chat_name: str,
        limit: int = 0,
        max_scrolls: int = 30,
        return_to: str | None = None,
        scroll_back_to_bottom: bool = True,
        cancel_check=None,
        max_duration_sec: float = 22.0,
    ) -> tuple[bool, str, list[str]]:
        page = self._ensure_page()
        page.bring_to_front()

        ok, err = self._select_chat(page, chat_name)
        if not ok:
            return False, err, []

        target = 2500 if limit <= 0 else max(10, min(2500, int(limit)))
        collected: dict[int, str] = {}
        stagnant = 0
        prev_count = 0

        t_start = time.monotonic()
        for step in range(max_scrolls):
            if (cancel_check and cancel_check()) or (time.monotonic() - t_start) >= max_duration_sec:
                print(f"[Telegram FullHistory] Прервано по отмене/таймауту на шаге {step}.")
                break
            batch = self._read_history_dom(page, limit=max(200, target))
            for mid, _role, txt in batch:
                if txt:
                    collected[mid] = txt

            if len(collected) >= target:
                break

            if len(collected) == prev_count:
                stagnant += 1
                if stagnant >= 5:
                    break
            else:
                stagnant = 0
                prev_count = len(collected)

            try:
                box = page.evaluate(
                    """
                    (wiggle) => {
                        const root =
                            document.querySelector('.chat.tabs-tab.active') ||
                            document.querySelector('#column-center .chat.active') ||
                            document.querySelector('.chat.active') ||
                            document;

                        let sc = null;
                        const firstBubble = root.querySelector('.bubble[data-mid]');
                        if (firstBubble) {
                            let cur = firstBubble.parentElement;
                            while (cur && cur !== document.body) {
                                const st = window.getComputedStyle(cur);
                                if (
                                    (st.overflowY === 'auto' || st.overflowY === 'scroll' || st.overflowY === 'overlay') &&
                                    cur.scrollHeight > cur.clientHeight + 20
                                ) {
                                    sc = cur;
                                    break;
                                }
                                cur = cur.parentElement;
                            }
                        }
                        if (!sc) {
                            sc =
                                root.querySelector('.bubbles .scrollable.scrollable-y') ||
                                root.querySelector('.bubbles .scrollable') ||
                                root.querySelector('.scrollable-y');
                        }
                        if (!sc) return null;

                        if (wiggle) {
                            sc.scrollTop = Math.min(sc.scrollHeight, 320);
                            sc.dispatchEvent(new Event('scroll', { bubbles: true }));
                        }
                        sc.scrollTop = 0;
                        sc.dispatchEvent(new Event('scroll', { bubbles: true }));

                        const r = sc.getBoundingClientRect();
                        return { x: r.left + r.width * 0.5, y: r.top + r.height * 0.5 };
                    }
                    """,
                    stagnant >= 1,
                )
                if box and box.get("x") and box.get("y"):
                    page.mouse.move(float(box["x"]), float(box["y"]))
                    page.mouse.wheel(0, -2400)
            except Exception as e:
                print(f"[Telegram FullHistory] Предупреждение прокрутки (шаг {step}): {e}")
                break

            time.sleep(0.75 if stagnant == 0 else 1.1)

        if scroll_back_to_bottom:
            try:
                page.evaluate(
                    """
                    () => {
                        const root =
                            document.querySelector('.chat.tabs-tab.active') ||
                            document.querySelector('.chat.active') ||
                            document;
                        const firstBubble = root.querySelector('.bubble[data-mid]');
                        let cur = firstBubble ? firstBubble.parentElement : null;
                        while (cur && cur !== document.body) {
                            const st = window.getComputedStyle(cur);
                            if (
                                (st.overflowY === 'auto' || st.overflowY === 'scroll' || st.overflowY === 'overlay') &&
                                cur.scrollHeight > cur.clientHeight + 20
                            ) {
                                cur.scrollTop = cur.scrollHeight;
                                cur.dispatchEvent(new Event('scroll', { bubbles: true }));
                                break;
                            }
                            cur = cur.parentElement;
                        }
                    }
                    """
                )
                time.sleep(0.25)
            except Exception:
                pass

        if return_to and return_to.lower() != chat_name.lower():
            self._select_chat(page, return_to)

        ordered = [collected[m] for m in sorted(collected.keys())]
        if limit > 0 and len(ordered) > limit:
            ordered = ordered[-limit:]

        print(f"[Telegram FullHistory] «{chat_name}»: выгружено {len(ordered)} текстовых сообщ.")
        return True, "OK", ordered

    def poll_unread_chats(self) -> list[tuple[str, int]]:
        if self._page is None or self._page.is_closed():
            for p in self._context.pages:
                if "web.telegram.org" in p.url:
                    self._page = p
                    break
        if self._page is None or self._page.is_closed() or "web.telegram.org" not in self._page.url:
            return []
        self._apply_mute_if_needed(self._page)
        try:
            items = self._page.evaluate(
                """
                () => {
                    const out = [];
                    const chats = document.querySelectorAll('#folders-container .chatlist-chat, .chatlist-top .chatlist-chat');
                    for (const ch of chats) {
                        const badge = ch.querySelector('.dialog-subtitle-badge.unread, .badge.unread, .dialog-badge, .dialog-subtitle-badge-mention');
                        const mention = ch.querySelector('.dialog-subtitle-badge-mention, .mention-badge');
                        if (!badge && !mention) continue;
                        const isMuted = (badge && badge.classList.contains('is-muted')) || ch.classList.contains('is-muted');
                        if (isMuted && !mention) continue;
                        const raw = badge ? (badge.innerText || '').trim() : '1';
                        const cnt = parseInt(raw, 10) || 1;
                        const titleEl = ch.querySelector('.peer-title');
                        const title = titleEl ? (titleEl.innerText || '').trim() : '';
                        if (title) out.push([title, cnt]);
                    }
                    return out.slice(0, 10);
                }
                """
            )
            return [(str(t), int(c)) for t, c in (items or []) if t]
        except Exception:
            return []
