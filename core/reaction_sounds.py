"""Звуковые реакции AURA (assets/reactions/):
подставляет реальные аудиофайлы вместо синтеза на «хи-хи / хе-хе / ха-ха», «ня», «мяу / мур», «ара-ара» и «бака»."""

from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import threading

from config import REACTIONS_DIR

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}

_REACTION_DEFS: dict[str, tuple[tuple[str, ...], re.Pattern[str]]] = {
    "laugh": (
        ("laugh", "haha", "hihi", "смех"),
        re.compile(
            r"\b(?:хи+[- ]?хи+(?:[- ]?хи+)?|хе+[- ]?хе+(?:[- ]?хе+)?|ха+[- ]?ха+(?:[- ]?ха+)?|аха+х\w*|хихик\w*)\b[!?.~…]*",
            flags=re.IGNORECASE,
        ),
    ),
    "nya": (
        ("nya", "ня"),
        re.compile(r"\bня+(?:[\s,!-]+ня+)*\b[!?.~…]*", flags=re.IGNORECASE),
    ),
    "meow": (
        ("meow", "мяу", "purr", "мур"),
        re.compile(r"\b(?:мя+у+(?:[\s,!-]+мя+у+)*|му+р{2,}\w*)\b[!?.~…]*", flags=re.IGNORECASE),
    ),
    "ara": (
        ("ara", "ара"),
        re.compile(r"\bара+[-,\s]+ара+\b[!?.~…]*", flags=re.IGNORECASE),
    ),
    "baka": (
        ("baka", "бака"),
        re.compile(r"\bба+ка+\b[!?.~…]*", flags=re.IGNORECASE),
    ),
}

_RE_TOKEN = re.compile(
    "(" + "|".join(pat.pattern for _pref, pat in _REACTION_DEFS.values()) + ")",
    flags=re.IGNORECASE,
)


def ensure_reactions_dir() -> Path:
    """Создаёт папку assets/reactions/ и памятку по именам файлов реакций."""
    REACTIONS_DIR.mkdir(parents=True, exist_ok=True)
    readme = REACTIONS_DIR / "README.txt"
    if not readme.exists():
        readme.write_text(
            "Положи сюда аудиофайлы реакций (.wav / .mp3 / .ogg) — поддерживаются и паки из VOXRA (.auravoice):\n"
            "  laugh_1.mp3, laugh_2.mp3, laugh_3.mp3 — смех («хи-хи / хе-хе / ха-ха»)\n"
            "  nya.mp3     — звук «ня»\n"
            "  meow.mp3    — звук «мяу / мурр»\n"
            "  ara.mp3     — звук «ара-ара»\n"
            "  baka.mp3    — звук «бака»\n\n"
            "Когда помощница пишет эти слова, они не синтезируются голосом, "
            "а вместо них мгновенно проигрывается локальный файл отсюда.\n",
            encoding="utf-8",
        )
    return REACTIONS_DIR


def _find_reaction_files(kind: str) -> list[Path]:
    ensure_reactions_dir()
    entry = _REACTION_DEFS.get(kind)
    if not entry:
        return []
    prefixes = entry[0]
    found: list[Path] = []
    for f in sorted(REACTIONS_DIR.iterdir()):
        if not f.is_file() or f.suffix.lower() not in _AUDIO_EXTS:
            continue
        stem = f.stem.lower()
        if any(stem.startswith(p) for p in prefixes):
            found.append(f)
    return found


def pick_reaction_sound(kind: str) -> Path | None:
    files = _find_reaction_files(kind)
    return random.choice(files) if files else None


def _classify_token(token: str) -> str | None:
    clean = token.strip()
    for kind, (_prefs, pat) in _REACTION_DEFS.items():
        if pat.fullmatch(clean):
            return kind
    return None


def split_speech_and_reactions(text: str) -> list[tuple[str, str]]:
    """
    Разбивает текст на последовательные сегменты:
      [("text", "..."), ("sound", "laugh"), ("text", "..."), ("sound", "nya")]
    Если аудиофайлов для данного типа в assets/reactions/ нет — оставляет слово в тексте.
    """
    if not text:
        return []

    available = {kind for kind in _REACTION_DEFS if _find_reaction_files(kind)}
    if not available:
        return [("text", text)]

    segments: list[tuple[str, str]] = []
    pos = 0
    for m in _RE_TOKEN.finditer(text):
        token = m.group(0)
        kind = _classify_token(token)
        if not kind or kind not in available:
            continue

        before = text[pos:m.start()].strip(" ,;:-")
        if before:
            segments.append(("text", before))
        if not (segments and segments[-1] == ("sound", kind)):
            segments.append(("sound", kind))
        pos = m.end()

    tail = text[pos:].strip(" ,;:-")
    if tail:
        segments.append(("text", tail))

    return segments if segments else [("text", text)]


def play_reaction_sound(
    kind: str,
    volume: int = 100,
    stop_event: threading.Event | None = None,
) -> bool:
    """Синхронно проигрывает случайный файл реакции из assets/reactions/ (с поддержкой прерывания)."""
    if stop_event is not None and stop_event.is_set():
        return False
    path = pick_reaction_sound(kind)
    if not path:
        return False
    ffplay = shutil.which("ffplay")
    try:
        if ffplay:
            kwargs: dict = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            proc = subprocess.Popen(
                [
                    ffplay,
                    "-nodisp",
                    "-autoexit",
                    "-loglevel",
                    "quiet",
                    "-volume",
                    str(max(0, min(100, int(volume)))),
                    str(path),
                ],
                **kwargs,
            )
            while proc.poll() is None:
                if stop_event is not None and stop_event.is_set():
                    try:
                        proc.terminate()
                        proc.wait(timeout=0.4)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    return False
                if stop_event is not None:
                    stop_event.wait(0.04)
                else:
                    proc.wait()
            return True
        if IS_WINDOWS and path.suffix.lower() == ".wav":
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME)
            return True
    except Exception as e:
        print(f"[Reactions] Ошибка воспроизведения {path.name}: {e}")
    return False
