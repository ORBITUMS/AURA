"""[Модуль] Суммаризатор YouTube-видео и веб-статей — AURA 5.9.1 (п. 22):
- YouTube: вытаскивает субтитры (ручные или авто-субтитры, ru -> en) через yt-dlp --skip-download,
  очищает VTT/SRT таймкоды и повторяющиеся строки без скачивания видео.
- Веб-статьи: загружает страницу, вырезает script/style/nav/footer, декодирует HTML-сущности
  и отдаёт чистый текст + заголовок для мгновенной выжимки тезисов в LLM."""

from html import unescape
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

from core.module_manager import is_module_enabled

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "web_summarizer",
    "title": "Суммаризатор YouTube и статей",
    "description": "Вытаскивает субтитры YouTube через yt-dlp или текст веб-статьи и делает краткую выжимку главных тезисов за пару секунд.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Суммаризатор YouTube и статей",
    "guide_body": (
        "• Кинь ссылку на YouTube-видео или статью и напиши «перескажи видео https://...» или «выжимка статьи https://...».\n"
        "• Вместе с Clipboard Sense достаточно просто скопировать ссылку на YouTube и ответить «да» на предложение Ауры.\n"
        "• Видео не скачивается — берутся только текстовые субтитры (ru/en)."
    ),
    "prompt_hint": (
        "Суммаризация YouTube и веб-страниц: [SYS_CMD: summarize_url | https://...]."
    ),
}

_RE_YOUTUBE = re.compile(r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)", re.IGNORECASE)
_RE_VTT_TIME = re.compile(r"^\d{2}:\d{2}:\d{2}[.,]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[.,]\d{3}.*$")
_RE_HTML_TAGS = re.compile(r"<[^>]+>")
_RE_STRIP_BLOCKS = re.compile(
    r"<(script|style|noscript|svg|nav|footer|header|aside|iframe)\b[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)
_RE_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def clean_vtt_subtitles(raw_vtt: str) -> str:
    """Очищает VTT/SRT субтитры от таймкодов, тегов <c> и дублирующихся бегущих строк."""
    lines_out: list[str] = []
    prev_norm = ""
    for raw_line in (raw_vtt or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or line.isdigit():
            continue
        if _RE_VTT_TIME.match(line):
            continue
        clean = unescape(_RE_HTML_TAGS.sub("", line))
        clean = re.sub(r"\s+", " ", clean).strip()
        if not clean:
            continue
        norm = clean.lower()
        if norm == prev_norm or (prev_norm and norm in prev_norm):
            continue
        if prev_norm and prev_norm in norm and lines_out:
            lines_out[-1] = clean
        else:
            lines_out.append(clean)
        prev_norm = norm
    return " ".join(lines_out)


def fetch_youtube_transcript(url: str, max_chars: int = 12000) -> tuple[bool, str, str]:
    """Возвращает (ok, title, transcript_text) через yt-dlp --write-auto-subs --skip-download."""
    with tempfile.TemporaryDirectory(prefix="aura_ytsub_") as td:
        tdir = Path(td)
        out_tpl = str(tdir / "sub.%(ext)s")
        kwargs: dict = {"capture_output": True, "text": True, "timeout": 30, "check": False}
        if IS_WINDOWS:
            kwargs["creationflags"] = _CREATE_NO_WINDOW

        # Сначала получаем название видео и пробуем выгрузить субтитры (ru -> en)
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--skip-download",
            "--no-playlist",
            "--no-warnings",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs", "ru,ru-RU,en,en-US",
            "--sub-format", "vtt/srt/best",
            "--print", "title",
            "-o", out_tpl,
            url.strip(),
        ]
        try:
            res = subprocess.run(cmd, **kwargs)
        except Exception as e:
            return False, "", f"Ошибка запуска yt-dlp для субтитров: {e}"

        title = next((ln.strip() for ln in res.stdout.splitlines() if ln.strip()), url)
        sub_files = sorted(list(tdir.glob("*.vtt")) + list(tdir.glob("*.srt")))
        # Предпочитаем русские субтитры, если есть
        ru_files = [f for f in sub_files if ".ru" in f.name.lower()]
        chosen = ru_files[0] if ru_files else (sub_files[0] if sub_files else None)
        if chosen is None:
            return False, title, f"У видео «{title}» нет доступных субтитров (ru/en)."

        raw = chosen.read_text(encoding="utf-8", errors="ignore")
        transcript = clean_vtt_subtitles(raw)
        if not transcript:
            return False, title, f"Субтитры видео «{title}» оказались пустыми."

        if len(transcript) > max_chars:
            transcript = transcript[:max_chars] + f" ...[обрезано, всего {len(transcript)} симв.]"
        return True, title, transcript


def fetch_web_article_text(url: str, max_chars: int = 12000) -> tuple[bool, str, str]:
    """Загружает веб-страницу и извлекает заголовок + чистый текст статьи."""
    req = urllib.request.Request(
        url.strip(),
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            raw_bytes = resp.read(1_500_000)
            html = raw_bytes.decode("utf-8", errors="ignore")
    except Exception as e:
        return False, "", f"Не удалось загрузить страницу: {e}"

    m_t = _RE_TITLE.search(html)
    title = unescape(re.sub(r"\s+", " ", m_t.group(1))).strip() if m_t else url

    cleaned = _RE_STRIP_BLOCKS.sub(" ", html)
    cleaned = re.sub(r"<(?:p|br|div|li|h[1-6]|tr)[^>]*>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = unescape(_RE_HTML_TAGS.sub(" ", cleaned))
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 25]
    text = "\n".join(lines)
    if not text:
        return False, title, "Не удалось извлечь текст статьи (возможно, сайт требует JavaScript)."

    if len(text) > max_chars:
        text = text[:max_chars] + f"\n...[обрезано, всего {len(text)} симв.]"
    return True, title, text


def extract_url_content_for_summary(url: str) -> tuple[bool, str]:
    """Готовит текст YouTube-видео или веб-статьи для суммаризации в LLM."""
    if not is_module_enabled("web_summarizer"):
        return False, "Модуль «Суммаризатор YouTube и статей» выключен в Настройках."
    clean_url = (url or "").strip().strip("<>\"'«»")
    if not clean_url.startswith(("http://", "https://")):
        return False, "Укажи полную ссылку (начинается с https://)."

    if _RE_YOUTUBE.search(clean_url):
        ok, title, body = fetch_youtube_transcript(clean_url)
        if not ok:
            return False, body
        return True, f"__SUMMARY_READY__YouTube «{title}»:\n{body}"

    ok, title, body = fetch_web_article_text(clean_url)
    if not ok:
        return False, body
    return True, f"__SUMMARY_READY__Статья «{title}»:\n{body}"
