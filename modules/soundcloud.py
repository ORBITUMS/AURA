"""[Модуль] Поиск и воспроизведение музыки с SoundCloud."""

import re
import subprocess
import sys
import urllib.parse
import urllib.request

MODULE_META = {
    "id": "soundcloud",
    "title": "SoundCloud",
    "description": "Поиск и воспроизведение треков с SoundCloud с автопереходом по очереди подборки.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Музыка: SoundCloud и YouTube",
    "guide_body": (
        "Попроси «включи на саундклауд ...» — подберётся очередь до 12 треков через yt-dlp, "
        "и после окончания трека автоматически запустится следующий. "
        "Команды «следующий трек» / «предыдущий трек» переключают очередь SoundCloud, "
        "а громкость меняется на лету фразой вроде «сделай звук 25»."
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
    """Быстро находит реальную страницу трека https://soundcloud.com/<user>/<track> через HTML."""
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
            html = resp.read().decode("utf-8", errors="ignore")

        m_perm = _RE_SC_PERMALINK.search(html)
        if m_perm and _is_valid_track_url(m_perm.group(1)):
            track_url = m_perm.group(1)
            chunk = html[max(0, m_perm.start() - 400):m_perm.end() + 400]
            tm = _RE_SC_TITLE.search(chunk)
            title = tm.group(1).replace('\\"', '"') if tm else query
            return title, track_url

        for m in _RE_SC_TRACK_HREF.finditer(html):
            candidate = f"https://soundcloud.com/{m.group(1)}"
            if _is_valid_track_url(candidate):
                slug = m.group(1).split("/", 1)[1].replace("-", " ").strip()
                return slug or query, candidate
    except Exception as e:
        print(f"[SoundCloud HTTP] Ошибка поиска: {e}")
    return None, None


def search_soundcloud(query: str) -> tuple[str | None, str | None, str | None]:
    """
    Ищет первый трек на SoundCloud.
    Возвращает (title, webpage_url, stream_url).
    webpage_url гарантированно указывает на soundcloud.com, а не на api.soundcloud.com.
    """
    q = query.strip()
    if not q:
        return None, None, None

    # 1. Пробуем получить прямую ссылку потока через yt-dlp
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

    # 2. Быстрый HTTP-поиск реальной страницы трека (без api.soundcloud.com и без Rate Limit)
    http_title, http_url = _search_soundcloud_http(q)
    if http_url:
        return http_title or q, http_url, None

    return None, None, None
