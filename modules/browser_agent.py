"""[Модуль] Управление браузером и сайтами AURA 6.0.1:
- Открытие любых сайтов и популярных сервисов по русскому/английскому названию или URL.
- Для неизвестных сайтов (напр. «открой сайт МГКЦТ») находит первую реальную ссылку и либо
  сразу открывает её, либо спрашивает «Перейти? (да / нет)» (настраивается в Настройках).
- Прямой поиск на сайтах (YouTube, GitHub, Википедия, Яндекс, Google, Ozon, WB, Кинопоиск, Reddit).
- Управление вкладками и чтение текста веб-страниц."""

import html
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

from core.module_manager import is_module_enabled
from core.settings import load_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "browser_agent",
    "title": "Браузер и сайты",
    "description": "Открытие любых сайтов по названию или URL (с переходом на первую ссылку), поиск на сайтах, управление вкладками и чтение веб-страниц.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Браузер и сайты",
    "guide_body": (
        "• Открыть сайт: «открой ютуб», «открой гитхаб», «открой сайт МГКЦТ», «открой сайт example.com».\n"
        "• Переход по первой ссылке: если сайт не в списке популярных, Аура найдёт первую реальную ссылку и либо спросит «Перейти? (да / нет)», либо сразу откроет её (режим выбирается в Настройках → Браузер и сайты).\n"
        "• Поиск на конкретном сайте: «найди на ютубе lo-fi», «найди на гитхабе pyqt6», «найди на википедии квантовая физика».\n"
        "• Вкладки: «новая вкладка», «закрой вкладку», «верни вкладку», «следующая вкладка», «обнови страницу», «назад в браузере».\n"
        "• Чтение страницы: «прочитай сайт https://... и кратко расскажи, что там»."
    ),
    "prompt_hint": (
        "Модуль браузера: открыть сайт/URL — [SYS_CMD: browser_open | название_или_url], "
        "поиск на сайте — [SYS_CMD: browser_search | youtube/github/wiki/yandex/google/ozon/wb/kinopoisk/reddit | запрос], "
        "вкладки — [SYS_CMD: browser_tab | new/close/reopen/next/prev/back/forward/reload/downloads/history], "
        "прочитать текст страницы — [SYS_CMD: browser_read | url]."
    ),
    "settings": [
        {
            "key": "browser_preferred",
            "label": "Предпочитаемый браузер",
            "type": "choice",
            "default": "auto",
            "options": [
                ("auto", "Браузер по умолчанию ОС"),
                ("firefox", "Firefox"),
                ("chrome", "Google Chrome"),
                ("chromium", "Chromium"),
                ("edge", "Microsoft Edge"),
                ("brave", "Brave"),
                ("opera", "Opera"),
            ],
        },
        {
            "key": "browser_first_link_mode",
            "label": "Неизвестный сайт: переход по первой ссылке",
            "type": "choice",
            "default": "ask",
            "options": [
                ("ask", "Спрашивать перед переходом (да / нет)"),
                ("auto", "Сразу открывать первую найденную ссылку"),
            ],
        },
    ],
}

_POPULAR_SITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "ютуб": "https://www.youtube.com",
    "ютюб": "https://www.youtube.com",
    "twitch": "https://www.twitch.tv",
    "твич": "https://www.twitch.tv",
    "github": "https://github.com",
    "гитхаб": "https://github.com",
    "гит": "https://github.com",
    "google": "https://www.google.com",
    "гугл": "https://www.google.com",
    "yandex": "https://ya.ru",
    "яндекс": "https://ya.ru",
    "vk": "https://vk.com",
    "вк": "https://vk.com",
    "вконтакте": "https://vk.com",
    "telegram": "https://web.telegram.org/k/",
    "телеграм": "https://web.telegram.org/k/",
    "tiktok": "https://www.tiktok.com",
    "тикток": "https://www.tiktok.com",
    "тик ток": "https://www.tiktok.com",
    "instagram": "https://www.instagram.com",
    "инстаграм": "https://www.instagram.com",
    "инста": "https://www.instagram.com",
    "gmail": "https://mail.google.com",
    "почта": "https://mail.google.com",
    "почту": "https://mail.google.com",
    "wikipedia": "https://ru.wikipedia.org",
    "википедия": "https://ru.wikipedia.org",
    "википедию": "https://ru.wikipedia.org",
    "вики": "https://ru.wikipedia.org",
    "reddit": "https://www.reddit.com",
    "реддит": "https://www.reddit.com",
    "soundcloud": "https://soundcloud.com",
    "саундклауд": "https://soundcloud.com",
    "spotify": "https://open.spotify.com",
    "спотифай": "https://open.spotify.com",
    "chatgpt": "https://chatgpt.com",
    "чатгпт": "https://chatgpt.com",
    "deepseek": "https://chat.deepseek.com",
    "дипсик": "https://chat.deepseek.com",
    "ozon": "https://www.ozon.ru",
    "озон": "https://www.ozon.ru",
    "wildberries": "https://www.wildberries.ru",
    "вайлдберриз": "https://www.wildberries.ru",
    "вб": "https://www.wildberries.ru",
    "wb": "https://www.wildberries.ru",
    "kinopoisk": "https://www.kinopoisk.ru",
    "кинопоиск": "https://www.kinopoisk.ru",
    "habr": "https://habr.com",
    "хабр": "https://habr.com",
    "stackoverflow": "https://stackoverflow.com",
    "pinterest": "https://www.pinterest.com",
    "пинтерест": "https://www.pinterest.com",
    "steam": "https://store.steampowered.com",
    "стим": "https://store.steampowered.com",
    "notion": "https://www.notion.so",
    "ноушн": "https://www.notion.so",
    "drive": "https://drive.google.com",
    "гугл диск": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "гугл докс": "https://docs.google.com",
    "translate": "https://translate.google.com",
    "переводчик": "https://translate.google.com",
    "onliner": "https://www.onliner.by",
    "онлайнер": "https://www.onliner.by",
    "kufar": "https://www.kufar.by",
    "куфар": "https://www.kufar.by",
    "avito": "https://www.avito.ru",
    "авито": "https://www.avito.ru",
    "aiai": "https://aiai.by",
}

_SITE_SEARCH_TEMPLATES: dict[str, tuple[str, str]] = {
    "youtube": ("YouTube", "https://www.youtube.com/results?search_query={q}"),
    "ютуб": ("YouTube", "https://www.youtube.com/results?search_query={q}"),
    "ютубе": ("YouTube", "https://www.youtube.com/results?search_query={q}"),
    "github": ("GitHub", "https://github.com/search?q={q}"),
    "гитхаб": ("GitHub", "https://github.com/search?q={q}"),
    "гитхабе": ("GitHub", "https://github.com/search?q={q}"),
    "wiki": ("Википедия", "https://ru.wikipedia.org/w/index.php?search={q}"),
    "вики": ("Википедия", "https://ru.wikipedia.org/w/index.php?search={q}"),
    "википедия": ("Википедия", "https://ru.wikipedia.org/w/index.php?search={q}"),
    "википедии": ("Википедия", "https://ru.wikipedia.org/w/index.php?search={q}"),
    "yandex": ("Яндекс", "https://ya.ru/search/?text={q}"),
    "яндекс": ("Яндекс", "https://ya.ru/search/?text={q}"),
    "яндексе": ("Яндекс", "https://ya.ru/search/?text={q}"),
    "google": ("Google", "https://www.google.com/search?q={q}"),
    "гугл": ("Google", "https://www.google.com/search?q={q}"),
    "гугле": ("Google", "https://www.google.com/search?q={q}"),
    "ozon": ("Ozon", "https://www.ozon.ru/search/?text={q}"),
    "озон": ("Ozon", "https://www.ozon.ru/search/?text={q}"),
    "озоне": ("Ozon", "https://www.ozon.ru/search/?text={q}"),
    "wb": ("Wildberries", "https://www.wildberries.ru/catalog/0/search.aspx?search={q}"),
    "вб": ("Wildberries", "https://www.wildberries.ru/catalog/0/search.aspx?search={q}"),
    "wildberries": ("Wildberries", "https://www.wildberries.ru/catalog/0/search.aspx?search={q}"),
    "kinopoisk": ("Кинопоиск", "https://www.kinopoisk.ru/index.php?kp_query={q}"),
    "кинопоиск": ("Кинопоиск", "https://www.kinopoisk.ru/index.php?kp_query={q}"),
    "кинопоиске": ("Кинопоиск", "https://www.kinopoisk.ru/index.php?kp_query={q}"),
    "reddit": ("Reddit", "https://www.reddit.com/search/?q={q}"),
    "реддит": ("Reddit", "https://www.reddit.com/search/?q={q}"),
    "реддите": ("Reddit", "https://www.reddit.com/search/?q={q}"),
    "twitch": ("Twitch", "https://www.twitch.tv/search?term={q}"),
    "твич": ("Twitch", "https://www.twitch.tv/search?term={q}"),
    "твиче": ("Twitch", "https://www.twitch.tv/search?term={q}"),
    "habr": ("Habr", "https://habr.com/ru/search/?q={q}"),
    "хабр": ("Habr", "https://habr.com/ru/search/?q={q}"),
    "хабре": ("Habr", "https://habr.com/ru/search/?q={q}"),
    "soundcloud": ("SoundCloud", "https://soundcloud.com/search?q={q}"),
    "pinterest": ("Pinterest", "https://www.pinterest.com/search/pins/?q={q}"),
    "пинтерест": ("Pinterest", "https://www.pinterest.com/search/pins/?q={q}"),
    "пинтересте": ("Pinterest", "https://www.pinterest.com/search/pins/?q={q}"),
}

_BROWSER_BINS: dict[str, tuple[str, ...]] = {
    "firefox": ("firefox",),
    "chrome": ("google-chrome", "google-chrome-stable", "chrome"),
    "chromium": ("chromium", "chromium-browser"),
    "edge": ("microsoft-edge", "msedge"),
    "brave": ("brave-browser", "brave"),
    "opera": ("opera",),
}

_RE_DOMAIN = re.compile(r"^[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?:/.*)?$")
_RE_DDG_LINK = re.compile(
    r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    flags=re.IGNORECASE | re.DOTALL,
)

_pending_lock = threading.Lock()
_pending_link: tuple[str, str, float] | None = None  # (title, url, monotonic_ts)


def _strip_site_prefix(target: str) -> str:
    raw = (target or "").strip().strip("«»\"'<>")
    low = raw.lower()
    if low.startswith("сайт "):
        return raw[5:].strip()
    return raw


def _is_direct_or_popular(target: str) -> tuple[bool, str]:
    """Проверяет, является ли target известным алиасом или прямым URL/доменом."""
    raw = _strip_site_prefix(target)
    if not raw:
        return False, ""
    low = raw.lower()
    if low in _POPULAR_SITES:
        return True, _POPULAR_SITES[low]
    if low.startswith(("http://", "https://")):
        return True, raw
    if _RE_DOMAIN.match(raw):
        return True, f"https://{raw}"
    for k, url in _POPULAR_SITES.items():
        if len(k) >= 4 and k == low.rstrip("аяуоеи"):
            return True, url
    return False, raw


def _resolve_url(target: str) -> str:
    is_direct, val = _is_direct_or_popular(target)
    if not val:
        return ""
    if is_direct:
        return val
    return f"https://www.google.com/search?q={urllib.parse.quote_plus(val)}"


def find_first_search_result(query: str, timeout: float = 6.0) -> tuple[str | None, str | None]:
    """Находит первую реальную органическую ссылку по поисковому запросу (через DuckDuckGo HTML без API-ключей)."""
    q = (query or "").strip()
    if not q:
        return None, None
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(q)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/134.0.0.0 Safari/537.36",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            page_html = resp.read(300_000).decode("utf-8", errors="ignore")
        for m in _RE_DDG_LINK.finditer(page_html):
            href = html.unescape(m.group(1)).strip()
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            if "uddg=" in href:
                parsed = urllib.parse.urlparse(href)
                qs = urllib.parse.parse_qs(parsed.query)
                real = (qs.get("uddg") or [""])[0]
                if real.startswith(("http://", "https://")):
                    href = real
            if not href.startswith(("http://", "https://")):
                continue
            if "duckduckgo.com" in href.lower():
                continue
            return (title[:70] or href), href
    except Exception as e:
        print(f"[BrowserAgent] Не удалось получить первую ссылку для «{q}»: {e}")
    return None, None


def _launch_url(url: str) -> bool:
    pref = str(load_settings().get("browser_preferred", "auto") or "auto").strip().lower()
    if pref != "auto" and pref in _BROWSER_BINS:
        for b in _BROWSER_BINS[pref]:
            exe = shutil.which(b)
            if exe:
                kwargs: dict = {
                    "stdin": subprocess.DEVNULL,
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                }
                if IS_WINDOWS:
                    kwargs["creationflags"] = _CREATE_NO_WINDOW
                else:
                    kwargs["start_new_session"] = True
                subprocess.Popen([exe, url], **kwargs)
                return True
    return bool(webbrowser.open_new_tab(url))


def handle_browser_link_confirmation(user_text: str) -> tuple[bool, str] | None:
    """Мгновенный перехват ответа «да / перейди / нет» на предложение открыть первую найденную ссылку (без LLM)."""
    global _pending_link
    with _pending_lock:
        if _pending_link is None:
            return None
        title, url, ts = _pending_link
        if (time.monotonic() - ts) > 75.0:
            _pending_link = None
            return None

    low = " ".join((user_text or "").strip().lower().rstrip("!.?").split())
    if len(low.split()) > 4:
        return None

    yes_words = {
        "да", "давай", "перейди", "открой", "открывай", "го", "ага", "ок", "окей", "yes",
        "перейди по ссылке", "открой первую ссылку", "перейди по первой ссылке",
    }
    no_words = {"нет", "неа", "не надо", "отмена", "оставь", "no"}

    if low in no_words:
        with _pending_lock:
            _pending_link = None
        return True, "Хорошо, оставляю страницу поиска как есть ♡"

    if low in yes_words:
        with _pending_lock:
            _pending_link = None
        try:
            _launch_url(url)
            domain = urllib.parse.urlparse(url).netloc or url[:50]
            return True, f"Перешла на «{title}» ({domain})!"
        except Exception as e:
            return False, f"Не удалось открыть ссылку: {e}"

    return None


def open_url_or_site(target: str) -> tuple[bool, str]:
    global _pending_link
    if not is_module_enabled("browser_agent"):
        return False, "Модуль «Браузер и сайты» выключен в Настройках → Модули."

    is_direct, val = _is_direct_or_popular(target)
    if not val:
        return False, "Укажи сайт или ссылку, которую нужно открыть."

    if is_direct:
        try:
            _launch_url(val)
            short = val.replace("https://", "").replace("http://", "").rstrip("/")
            return True, f"Открыла в браузере: {short[:60]}"
        except Exception as e:
            return False, f"Не удалось открыть браузер: {e}"

    # Неизвестный сайт по названию — ищем первую реальную ссылку
    mode = str(load_settings().get("browser_first_link_mode", "ask") or "ask").strip().lower()
    first_title, first_url = find_first_search_result(val)
    if first_url:
        domain = urllib.parse.urlparse(first_url).netloc or first_url[:50]
        if mode == "auto":
            try:
                _launch_url(first_url)
                return True, f"Нашла и сразу открыла «{first_title}» ({domain})!"
            except Exception as e:
                return False, f"Не удалось открыть ссылку: {e}"
        # Режим «ask»: открываем поиск и сразу предлагаем перейти на первую найденную ссылку
        search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(val)}"
        try:
            _launch_url(search_url)
        except Exception:
            pass
        with _pending_lock:
            _pending_link = (first_title or domain, first_url, time.monotonic())
        return (
            True,
            f"Открыла поиск по «{val}». Первая ссылка — «{first_title}» ({domain}). Перейти на неё? (да / нет)",
        )

    # Фоллбэк: если не удалось извлечь первую ссылку, просто открываем Google поиск
    url = _resolve_url(target)
    try:
        _launch_url(url)
        return True, f"Открыла поиск в браузере: {val[:60]}"
    except Exception as e:
        return False, f"Не удалось открыть браузер: {e}"


def search_on_site(site: str, query: str) -> tuple[bool, str]:
    if not is_module_enabled("browser_agent"):
        return False, "Модуль «Браузер и сайты» выключен в Настройках → Модули."
    clean_q = (query or "").strip()
    if not clean_q:
        return open_url_or_site(site)
    s_low = (site or "google").strip().lower()
    label, tpl = _SITE_SEARCH_TEMPLATES.get(
        s_low,
        ("Google", "https://www.google.com/search?q={q}"),
    )
    url = tpl.format(q=urllib.parse.quote_plus(clean_q))
    try:
        _launch_url(url)
        return True, f"Ищу «{clean_q}» на {label}!"
    except Exception as e:
        return False, f"Ошибка поиска на {label}: {e}"


def _send_hotkey(keys: tuple[str, ...]) -> tuple[bool, str]:
    try:
        import pyautogui
        pyautogui.hotkey(*keys)
        return True, "OK"
    except Exception:
        pass
    if not IS_WINDOWS and shutil.which("xdotool"):
        xmap = {"ctrl": "ctrl", "shift": "shift", "alt": "alt", "tab": "Tab", "left": "Left", "right": "Right"}
        combo = "+".join(xmap.get(k.lower(), k) for k in keys)
        res = subprocess.run(
            ["xdotool", "key", "--clearmodifiers", combo],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        if res.returncode == 0:
            return True, "OK"
    return False, "Для управления вкладками нужен pyautogui (pip install pyautogui) или xdotool."


def browser_tab_action(action: str) -> tuple[bool, str]:
    if not is_module_enabled("browser_agent"):
        return False, "Модуль «Браузер и сайты» выключен в Настройках → Модули."
    act = (action or "").strip().lower()
    mapping: dict[str, tuple[tuple[str, ...], str]] = {
        "new": (("ctrl", "t"), "Открыла новую вкладку!"),
        "новая": (("ctrl", "t"), "Открыла новую вкладку!"),
        "close": (("ctrl", "w"), "Закрыла текущую вкладку."),
        "закрыть": (("ctrl", "w"), "Закрыла текущую вкладку."),
        "reopen": (("ctrl", "shift", "t"), "Вернула закрытую вкладку!"),
        "вернуть": (("ctrl", "shift", "t"), "Вернула закрытую вкладку!"),
        "next": (("ctrl", "tab"), "Переключила на следующую вкладку."),
        "следующая": (("ctrl", "tab"), "Переключила на следующую вкладку."),
        "prev": (("ctrl", "shift", "tab"), "Переключила на предыдущую вкладку."),
        "предыдущая": (("ctrl", "shift", "tab"), "Переключила на предыдущую вкладку."),
        "back": (("alt", "left"), "Вернулась на прошлую страницу."),
        "назад": (("alt", "left"), "Вернулась на прошлую страницу."),
        "forward": (("alt", "right"), "Перешла вперёд по истории."),
        "вперёд": (("alt", "right"), "Перешла вперёд по истории."),
        "reload": (("ctrl", "r"), "Обновила страницу!"),
        "обновить": (("ctrl", "r"), "Обновила страницу!"),
        "address": (("ctrl", "l"), "Выделила адресную строку."),
        "downloads": (("ctrl", "j"), "Открыла загрузки браузера."),
        "history": (("ctrl", "h"), "Открыла историю браузера."),
        "bookmark": (("ctrl", "d"), "Добавила страницу в закладки!"),
    }
    if act not in mapping:
        return False, f"Неизвестное действие со вкладкой: {action}"
    keys, msg = mapping[act]
    ok, err = _send_hotkey(keys)
    return (True, msg) if ok else (False, err)


def read_webpage_text(target: str, max_chars: int = 8000) -> tuple[bool, str]:
    if not is_module_enabled("browser_agent"):
        return False, "Модуль «Браузер и сайты» выключен в Настройках → Модули."
    url = _resolve_url(target)
    if not url.startswith(("http://", "https://")):
        return False, "Укажи корректную ссылку (https://...)."
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/134.0.0.0 Safari/537.36",
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            raw = resp.read(450_000).decode("utf-8", errors="ignore")
        cleaned = re.sub(
            r"<(script|style|noscript|svg|header|footer|nav)\b[^>]*>.*?</\1>",
            " ",
            raw,
            flags=re.DOTALL | re.IGNORECASE,
        )
        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.DOTALL | re.IGNORECASE)
        title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else url
        text = re.sub(r"<[^>]+>", " ", cleaned)
        text = html.unescape(text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if not text:
            return False, f"Страница «{title}» пуста или требует JavaScript."
        if len(text) > max_chars:
            text = text[:max_chars] + "\n...[обрезано]"
        return True, f"Страница: {title} ({url})\n\n{text}"
    except Exception as e:
        return False, f"Не удалось загрузить страницу {url}: {e}"


def execute_browser_command(action: str, arg: str) -> tuple[bool, str]:
    act = (action or "").strip().lower()
    if act == "browser_open":
        return open_url_or_site(arg)
    if act == "browser_search":
        if "|" in arg:
            site, q = [p.strip() for p in arg.split("|", 1)]
        else:
            site, q = "google", arg.strip()
        return search_on_site(site, q)
    if act == "browser_tab":
        return browser_tab_action(arg)
    if act == "browser_read":
        return read_webpage_text(arg)
    return False, f"Неизвестная команда браузера: {action}"
