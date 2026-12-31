"""[Модуль] Поиск, воспроизведение, избранное (лайки), чтение текущего трека и Chromium-вкладка SoundCloud."""

import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

from config import SOUNDCLOUD_URL

MODULE_META = {
    "id": "soundcloud",
    "title": "SoundCloud",
    "description": "Поиск, очередь треков, определение текущего трека, избранное/лайки через yt-dlp (по нику) или через вкладку Chromium с аккаунтом.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Музыка: SoundCloud (yt-dlp и Chromium)",
    "guide_body": (
        "Поддерживает два способа работы с SoundCloud (переключается в Настройках → SoundCloud или самой Аурой):\n"
        "• Через mpv / ffplay (yt-dlp) — лёгкий фон + чтение публичного Избранного по твоему нику.\n"
        "• Через вкладку Chromium — полноценный вход в аккаунт SoundCloud, доступ к приватному Избранному (Likes) и определение текущего трека прямо из плеера."
    ),
    "settings": [
        {
            "key": "music_volume",
            "label": "Громкость SoundCloud (общая с музыкой)",
            "type": "choice",
            "default": 40,
            "options": [
                (10, "10%"),
                (20, "20%"),
                (30, "30%"),
                (40, "40%"),
                (60, "60%"),
                (80, "80%"),
                (100, "100%"),
            ],
        }
    ],
}

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

_RE_SC_TRACK_HREF = re.compile(
    r'href="/([a-zA-Z0-9_-]{2,60}/[a-zA-Z0-9_-]{2,120})"',
    flags=re.IGNORECASE,
)
_RE_SC_PERMALINK = re.compile(
    r'"permalink_url"\s*:\s*"(https://soundcloud\.com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+)"',
    flags=re.IGNORECASE,
)
_RE_SC_TITLE = re.compile(r'"title"\s*:\s*"([^"]{2,140})"')

_RESERVED_PATHS = {
    "search", "discover", "stream", "upload", "you", "charts",
    "stations", "people", "pages", "terms-of-use", "imprint",
    "jobs", "mobile", "signin", "signup", "popular", "sets",
}


def _run_kwargs() -> dict:
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "text": True,
        "check": False,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return kwargs


def _is_valid_track_url(url: str | None) -> bool:
    if not url:
        return False
    low = url.strip().lower()
    if not low.startswith("https://soundcloud.com/"):
        return False
    if "api.soundcloud.com" in low or "/search" in low:
        return False
    path = low.removeprefix("https://soundcloud.com/").strip("/")
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        return False
    if parts[0] in _RESERVED_PATHS or parts[1] in _RESERVED_PATHS:
        return False
    return True


def build_search_url(query: str) -> str:
    encoded = urllib.parse.quote_plus(query.strip())
    return f"https://soundcloud.com/search/sounds?q={encoded}"


def _search_soundcloud_http(query: str) -> tuple[str | None, str | None]:
    url = build_search_url(query)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            html_body = resp.read().decode("utf-8", errors="ignore")

        m_perm = _RE_SC_PERMALINK.search(html_body)
        if m_perm and _is_valid_track_url(m_perm.group(1)):
            track_url = m_perm.group(1)
            chunk = html_body[max(0, m_perm.start() - 400):m_perm.end() + 400]
            tm = _RE_SC_TITLE.search(chunk)
            title = tm.group(1).replace('\\"', '"') if tm else query
            return title, track_url

        for m in _RE_SC_TRACK_HREF.finditer(html_body):
            candidate = f"https://soundcloud.com/{m.group(1)}"
            if _is_valid_track_url(candidate):
                slug = m.group(1).split("/", 1)[1].replace("-", " ").strip()
                return slug or query, candidate
    except Exception as e:
        print(f"[SoundCloud HTTP] Ошибка поиска: {e}")
    return None, None


def search_soundcloud(query: str) -> tuple[str | None, str | None, str | None]:
    q = query.strip()
    if not q:
        return None, None, None

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "-f",
        "bestaudio/best",
        "--print",
        "title",
        "--print",
        "webpage_url",
        "--print",
        "url",
        f"scsearch1:{q}",
    ]
    try:
        res = subprocess.run(cmd, timeout=20, **_run_kwargs())
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        if res.returncode == 0 and len(lines) >= 3:
            title, webpage_url, stream_url = lines[0], lines[1], lines[2]
            if not _is_valid_track_url(webpage_url):
                webpage_url = None
            if not stream_url.startswith("http") or "api.soundcloud.com/tracks/" in stream_url:
                stream_url = None
            if webpage_url or stream_url:
                return title, webpage_url, stream_url
        if res.stderr.strip():
            print(f"[SoundCloud] yt-dlp: {res.stderr.strip()}")
    except Exception as e:
        print(f"[SoundCloud] Ошибка yt-dlp: {e}")

    http_title, http_url = _search_soundcloud_http(q)
    if http_url:
        return http_title or q, http_url, None

    return None, None, None


def fetch_public_likes(username_or_url: str, limit: int = 30) -> tuple[bool, str, list[tuple[str, str]]]:
    raw = (username_or_url or "").strip().strip("/")
    if not raw:
        return False, "Не указан ник или ссылка профиля SoundCloud в Настройках → SoundCloud.", []

    if raw.startswith("http://") or raw.startswith("https://"):
        url = raw if raw.rstrip("/").endswith("/likes") else raw.rstrip("/") + "/likes"
    else:
        nick = raw.lstrip("@").split("/")[0]
        url = f"https://soundcloud.com/{nick}/likes"

    lim = max(1, min(100, int(limit)))
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--playlist-end",
        str(lim),
        "--no-warnings",
        "--print",
        "%(title)s\t%(webpage_url)s",
        url,
    ]
    tracks: list[tuple[str, str]] = []
    seen: set[str] = set()
    try:
        res = subprocess.run(cmd, timeout=25, **_run_kwargs())
        if res.returncode == 0:
            for ln in res.stdout.splitlines():
                if "\t" not in ln:
                    continue
                t, u = ln.split("\t", 1)
                t, u = t.strip(), u.strip()
                if u.startswith("http") and u not in seen:
                    seen.add(u)
                    tracks.append((t or u.rsplit("/", 1)[-1], u))
        if tracks:
            print(f"[SoundCloud Likes/yt-dlp] Найдено треков: {len(tracks)} ({url})")
            return True, "OK", tracks
        err = (res.stderr or "").strip()
        return False, f"Не удалось получить публичные лайки с {url}. {err[:120]}".strip(), []
    except Exception as e:
        return False, f"Ошибка чтения избранного SoundCloud: {e}", []


class SoundCloudWebClient:
    """Управление SoundCloud во вкладке встроенного Chromium (вход в аккаунт, избранное, воспроизведение, текущий трек)."""

    def __init__(self, context):
        self._context = context
        self._page = None

    def _find_existing_page(self):
        if self._page is not None and not self._page.is_closed():
            return self._page
        for p in self._context.pages:
            if "soundcloud.com" in (p.url or ""):
                self._page = p
                return self._page
        return None

    def _ensure_page(self):
        existing = self._find_existing_page()
        if existing is not None:
            return existing
        self._page = self._context.new_page()
        self._page.goto(SOUNDCLOUD_URL, wait_until="domcontentloaded", timeout=30_000)
        return self._page

    def open_for_login(self) -> tuple[bool, str]:
        try:
            page = self._ensure_page()
            if "soundcloud.com" not in (page.url or ""):
                page.goto(SOUNDCLOUD_URL, wait_until="domcontentloaded", timeout=30_000)
            page.bring_to_front()
            return True, "Открыла SoundCloud во встроенном Chromium — можно войти в аккаунт!"
        except Exception as e:
            return False, f"Не удалось открыть SoundCloud в Chromium: {e}"

    def get_current_track(self) -> tuple[bool, str]:
        """Читает название, исполнителя и статус (играет / на паузе) из нижней панели SoundCloud в Chromium."""
        page = self._find_existing_page()
        if page is None or "soundcloud.com" not in (page.url or ""):
            return False, ""
        try:
            info = page.evaluate(
                r"""
                () => {
                    const titleEl = document.querySelector(
                        '.playbackSoundBadge__titleLink span[aria-hidden="true"], .playbackSoundBadge__titleLink, .playbackSoundBadge__title a'
                    );
                    const artistEl = document.querySelector(
                        '.playbackSoundBadge__lightLink, .playbackSoundBadge__titleContextContainer a'
                    );
                    const playBtn = document.querySelector('button.playControl');
                    const title = titleEl ? (titleEl.getAttribute('title') || titleEl.innerText || '').trim() : '';
                    const artist = artistEl ? (artistEl.getAttribute('title') || artistEl.innerText || '').trim() : '';
                    const playing = !!(playBtn && playBtn.classList.contains('playing'));
                    return { title, artist, playing };
                }
                """
            )
            if not isinstance(info, dict):
                return False, ""
            title = str(info.get("title") or "").strip()
            artist = str(info.get("artist") or "").strip()
            playing = bool(info.get("playing"))
            if not title:
                return False, ""
            full = f"{artist} — {title}" if (artist and artist.lower() not in title.lower()) else title
            prefix = "Сейчас играет в SoundCloud (Chromium):" if playing else "На паузе в SoundCloud (Chromium):"
            return True, f"{prefix} {full}"
        except Exception:
            return False, ""

    def read_likes(self, limit: int = 30, bring_to_front: bool = False) -> tuple[bool, str, list[tuple[str, str]]]:
        try:
            page = self._ensure_page()
            if bring_to_front:
                page.bring_to_front()
            if "/you/likes" not in (page.url or ""):
                page.goto("https://soundcloud.com/you/likes", wait_until="domcontentloaded", timeout=30_000)
            time.sleep(2.2)

            if "signin" in (page.url or "").lower():
                return False, "В Chromium ещё не выполнен вход в SoundCloud — включи показ браузера и войди в аккаунт.", []

            try:
                page.evaluate("window.scrollBy(0, 700)")
                time.sleep(0.6)
                page.evaluate("window.scrollTo(0, 0)")
            except Exception:
                pass

            items = page.evaluate(
                r"""
                (lim) => {
                    const out = [];
                    const seen = new Set();
                    const selectors = [
                        'a.soundTitle__title',
                        '.playableTile__mainHeading',
                        '.soundList__item a[href*="/"][class*="title"]',
                        '.lazyLoadingList__item a[href]'
                    ];
                    const anchors = document.querySelectorAll(selectors.join(', '));
                    for (const a of anchors) {
                        const href = a.href || '';
                        const txt = (a.innerText || a.textContent || '').trim();
                        if (!href.startsWith('https://soundcloud.com/') || !txt) continue;
                        const path = href.replace('https://soundcloud.com/', '').split('?')[0].replace(/^\/+|\/+$/g, '');
                        const parts = path.split('/').filter(Boolean);
                        if (parts.length < 2) continue;
                        if (['you', 'discover', 'stream', 'search', 'charts', 'upload'].includes(parts[0])) continue;
                        if (seen.has(href)) continue;
                        seen.add(href);
                        out.push([txt, href]);
                        if (out.length >= lim) break;
                    }
                    return out;
                }
                """,
                max(1, min(100, int(limit))),
            )
            tracks = [(str(t), str(u)) for t, u in (items or []) if t and u]
            if not tracks:
                return (
                    False,
                    "Не вижу треков в Избранном Chromium (возможно, нужно войти в аккаунт SoundCloud в браузере).",
                    [],
                )
            print(f"[SoundCloud Chromium] Прочитано из Избранного: {len(tracks)} треков")
            return True, "OK", tracks
        except Exception as e:
            return False, f"Ошибка чтения Избранного SoundCloud в Chromium: {e}", []

    def play_url(self, url: str, title: str = "") -> tuple[bool, str]:
        try:
            page = self._ensure_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            time.sleep(1.6)
            clicked = False
            for sel in (
                "button.playButton:visible",
                ".listenEngagement__playButton button:visible",
                ".soundTitle__playButton button:visible",
                ".playableTile__playButton:visible",
                "button.playControl:visible",
            ):
                try:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        loc.click()
                        clicked = True
                        break
                except Exception:
                    pass
            if not clicked:
                try:
                    page.keyboard.press("Space")
                except Exception:
                    pass
            return True, f"Включила в Chromium SoundCloud: {title or url}"
        except Exception as e:
            return False, f"Не удалось запустить трек в Chromium SoundCloud: {e}"

    def control_playback(self, action: str) -> tuple[bool, str]:
        page = self._find_existing_page()
        if page is None:
            return False, "Вкладка SoundCloud в Chromium не открыта."
        try:
            sel_map = {
                "pause": "button.playControl.playing, button.playControl",
                "play": "button.playControl",
                "next": "button.skipControl__next",
                "prev": "button.skipControl__previous",
            }
            if action == "stop":
                btn = page.locator("button.playControl.playing").first
                if btn.count() > 0:
                    btn.click()
                return True, "Остановила SoundCloud в Chromium."
            sel = sel_map.get(action)
            if sel:
                btn = page.locator(sel).first
                if btn.count() > 0:
                    btn.click()
                    return True, f"SoundCloud Chromium: {action}."
            return False, "Кнопка управления плеером SoundCloud не найдена."
        except Exception as e:
            return False, f"Ошибка управления SoundCloud в Chromium: {e}"
