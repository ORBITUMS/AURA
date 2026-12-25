import time
from playwright.sync_api import BrowserContext, Page

from config import TELEGRAM_WEB_URL


class TelegramWebClient:
    def __init__(self, context: BrowserContext):
        self._context = context
        self._page: Page | None = None

    def _ensure_page(self) -> Page:
        if self._page is None or self._page.is_closed():
            # Ищем уже открытую вкладку Telegram или создаём новую
            for p in self._context.pages:
                if "web.telegram.org" in p.url:
                    self._page = p
                    break
            if self._page is None:
                self._page = self._context.new_page()
                self._page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")
        return self._page

    def open_for_login(self) -> None:
        """Открывает вкладку Telegram Web на переднем плане для входа по QR-коду."""
        page = self._ensure_page()
        if "web.telegram.org" not in page.url:
            page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")
        page.bring_to_front()

    def send_message(self, chat_name: str, text: str) -> tuple[bool, str]:
        """Ищет чат по названию в Telegram Web K и отправляет туда сообщение."""
        page = self._ensure_page()
        page.bring_to_front()

        if "web.telegram.org" not in page.url:
            page.goto(TELEGRAM_WEB_URL, wait_until="domcontentloaded")

        # 1. Ждём строку поиска (если её нет — значит, пользователь не авторизован)
        search_input = page.locator("input.input-search-input").first
        try:
            search_input.wait_for(state="visible", timeout=8000)
        except Exception:
            return False, "Сначала войди в Telegram Web (поставь HEADLESS = False и отсканируй QR)."

        # 2. Вбиваем название чата в поиск
        search_input.click()
        search_input.fill("")
        search_input.fill(chat_name)
        time.sleep(1.3)

        # 3. Ищем подходящий чат в результатах поиска (или в общем списке)
        candidates = page.locator("#search-container .chatlist-chat, .search-super .chatlist-chat")
        target = candidates.filter(has_text=chat_name).first

        if target.count() == 0:
            # Фоллбек: берём самый первый результат поиска, если регистр/формат чуть отличается
            target = candidates.first

        if target.count() == 0:
            # Второй фоллбек: поиск прямо по левому списку чатов
            target = page.locator(".chatlist-chat").filter(has_text=chat_name).first

        if target.count() == 0:
            page.keyboard.press("Escape")
            return False, f"Не нашла чат «{chat_name}» в Telegram."

        target.click()
        time.sleep(0.5)

        # 4. Вводим текст в поле сообщения и отправляем
        msg_box = page.locator(
            ".input-message-container .input-message-input[contenteditable='true']"
        ).first
        try:
            msg_box.wait_for(state="visible", timeout=5000)
        except Exception:
            return False, f"Открыла «{chat_name}», но поле ввода недоступно (возможно, это канал)."

        msg_box.click()
        page.keyboard.insert_text(text)
        time.sleep(0.25)
        page.keyboard.press("Enter")
        time.sleep(0.4)

        # Сбрасываем поиск, чтобы список чатов остался чистым
        try:
            search_input.fill("")
            page.keyboard.press("Escape")
        except Exception:
            pass

        return True, f"Отправлено в «{chat_name}»."