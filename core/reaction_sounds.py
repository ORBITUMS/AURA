"""Звуковые реакции AURA 5.7 (assets/reactions/):
подставляет реальные аудиофайлы вместо синтеза на «хи-хи / хе-хе / ха-ха» и «ня»."""

from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

from config import REACTIONS_DIR

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}

_RE_LAUGH = re.compile(
    r"\b(?:хи+[- ]?хи+(?:[- ]?хи+)?|хе+[- ]?хе+(?:[- ]?хе+)?|ха+[- ]?ха+(?:[- ]?ха+)?|аха+х\w*|хихик\w*)\b[!?.~…]*",
    flags=re.IGNORECASE,
)
_RE_NYA = re.compile(
    r"\bня+(?:[\s,!-]+ня+)*\b[!?.~…]*",
    flags=re.IGNORECASE,
)
_RE_TOKEN = re.compile(
    r"(\b(?:хи+[- ]?хи+(?:[- ]?хи+)?|хе+[- ]?хе+(?:[- ]?хе+)?|ха+[- ]?ха+(?:[- ]?ха+)?|аха+х\w*|хихик\w*)\b[!?.~…]*|\bня+(?:[\s,!-]+ня+)*\b[!?.~…]*)",
    flags=re.IGNORECASE,
)


def ensure_reactions_dir() -> Path:
    """Создаёт папку assets/reactions/ и короткую памятку по именам 4 файлов."""
    REACTIONS_DIR.mkdir(parents=True, exist_ok=True)
    readme = REACTIONS_DIR / "README.txt"
    if not readme.exists():
        readme.write_text(
            "Положи сюда 4 аудиофайла (.wav / .mp3 / .ogg):\n"
            "  laugh_1.mp3 (или .wav) — смех вариант 1\n"
            "  laugh_2.mp3 (или .wav) — смех вариант 2\n"
            "  laugh_3.mp3 (или .wav) — смех вариант 3\n"
            "  nya.mp3     (или .wav) — звук «ня»\n\n"
            "Когда помощница пишет «хи-хи / хе-хе / ха-ха» или «ня», "
            "эти слова не синтезируются голосом, а вместо них проигрывается файл отсюда.\n",
            encoding="utf-8",
        )
    return REACTIONS_DIR


def _find_reaction_files(kind: str) -> list[Path]:
    ensure_reactions_dir()
    prefixes = ("laugh", "haha", "hihi", "смех") if kind == "laugh" else ("nya", "ня")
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


def split_speech_and_reactions(text: str) -> list[tuple[str, str]]:
    """
    Разбивает текст на последовательные сегменты:
      [("text", "..."), ("sound", "laugh"), ("text", "..."), ("sound", "nya")]
    Если аудиофайлов для данного типа в assets/reactions/ нет — оставляет слово в тексте.
    """
    if not text:
        return []

    has_laugh = bool(_find_reaction_files("laugh"))
    has_nya = bool(_find_reaction_files("nya"))
    if not has_laugh and not has_nya:
        return [("text", text)]

    segments: list[tuple[str, str]] = []
    pos = 0
    for m in _RE_TOKEN.finditer(text):
        token = m.group(0)
        kind = "nya" if _RE_NYA.fullmatch(token.strip()) else "laugh"
        if (kind == "laugh" and not has_laugh) or (kind == "nya" and not has_nya):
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


def play_reaction_sound(kind: str, volume: int = 100) -> bool:
    """Синхронно проигрывает случайный файл реакции из assets/reactions/."""
    path = pick_reaction_sound(kind)
    if not path:
        return False
    ffplay = shutil.which("ffplay")
    try:
        if ffplay:
            kwargs = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "check": False,
            }
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            subprocess.run(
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
            return True
        if IS_WINDOWS and path.suffix.lower() == ".wav":
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME)
            return True
    except Exception as e:
        print(f"[Reactions] Ошибка воспроизведения {path.name}: {e}")
    return False
