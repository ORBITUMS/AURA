"""[Модуль] Поиск и воспроизведение музыки с SoundCloud."""

import subprocess
import sys
import urllib.parse

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def _run_kwargs() -> dict:
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "check": False,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return kwargs


def build_search_url(query: str) -> str:
    encoded = urllib.parse.quote_plus(query.strip())
    return f"https://soundcloud.com/search/sounds?q={encoded}"


def search_soundcloud(query: str) -> tuple[str | None, str | None, str | None]:
    """
    Ищет первый трек на SoundCloud через yt-dlp.
    Возвращает (title, webpage_url, stream_url).
    """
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
            if not stream_url.startswith("http"):
                stream_url = None
            return title, webpage_url, stream_url
        if res.stderr.strip():
            print(f"[SoundCloud] yt-dlp: {res.stderr.strip()}")
    except Exception as e:
        print(f"[SoundCloud] Ошибка поиска: {e}")

    # Резервный быстрый поиск без получения потока (только название и ссылка для браузера)
    fallback_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--no-warnings",
        "--print",
        "title",
        "--print",
        "url",
        f"scsearch1:{q}",
    ]
    try:
        res = subprocess.run(fallback_cmd, timeout=15, **_run_kwargs())
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        if res.returncode == 0 and len(lines) >= 2:
            return lines[0], lines[1], None
    except Exception as e:
        print(f"[SoundCloud] Ошибка резервного поиска: {e}")

    return None, None, None