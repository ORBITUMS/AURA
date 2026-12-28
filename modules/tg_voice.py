"""[Модуль] Синтез голосовых сообщений (MP3) текущим голосом помощницы для отправки в Telegram."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

MODULE_META = {
    "id": "tg_voice",
    "title": "Голосовые в Telegram (MP3)",
    "description": "Синтезирует речь текущим голосом (Silero / RVC) в MP3 и отправляет в чаты Telegram.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Голосовые в Telegram (MP3)",
    "guide_body": (
        "Напиши «отправь голосовое в чат ... со словами ...» — помощница озвучит текст твоим текущим голосом "
        "(Silero или RVC v2), сконвертирует в MP3 через ffmpeg и отправит прямо в выбранный диалог."
    ),
}

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def _to_mp3(src_audio: Path, mp3_path: Path) -> bool:
    if src_audio.suffix.lower() == ".mp3":
        shutil.copy2(src_audio, mp3_path)
        return mp3_path.is_file()

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("[TG Voice] Не найден ffmpeg для конвертации WAV -> MP3.")
        return False

    cmd = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(src_audio),
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "128k",
        str(mp3_path),
    ]
    kwargs = {"capture_output": True, "text": True, "check": False}
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    res = subprocess.run(cmd, **kwargs)
    if res.returncode != 0 or not mp3_path.is_file():
        print(f"[TG Voice] Ошибка ffmpeg: {res.stderr.strip()}")
        return False
    return True


def synthesize_voice_mp3(
    text: str,
    emotion: str = "neutral",
    voice_engine=None,
) -> tuple[Path | None, str]:
    """
    Синтезирует текст текущим выбранным голосом VoiceEngine (RVC / Silero / облачный TTS + FX)
    и сохраняет в MP3. Возвращает (mp3_path | None, error_or_status).
    """
    clean = (text or "").strip()
    if not clean:
        return None, "Пустой текст для голосового сообщения."
    if voice_engine is None:
        return None, "Голосовой движок не инициализирован."

    ts = int(time.time() * 1000)
    tmp_dir = Path(tempfile.gettempdir())
    src_path: Path | None = None

    try:
        synth_fn = getattr(voice_engine, "synthesize_to_wav", None)
        if not callable(synth_fn):
            return None, "В core/tts.py отсутствует метод synthesize_to_wav()."

        src_path = synth_fn(clean, emotion)
        if not src_path or not Path(src_path).is_file():
            return None, "Не удалось синтезировать аудио текущим голосом."

        src_path = Path(src_path)
        mp3_path = tmp_dir / f"aura_voice_{ts}.mp3"
        if not _to_mp3(src_path, mp3_path):
            return None, "Не удалось конвертировать голос в MP3 (проверь ffmpeg)."

        print(
            f"[TG Voice] Сгенерирован MP3 ({getattr(voice_engine, 'preset', '?')}): "
            f"{mp3_path.name} ({mp3_path.stat().st_size // 1024} КБ)"
        )
        return mp3_path, "OK"
    except Exception as e:
        print(f"[TG Voice] Ошибка синтеза: {e}")
        return None, f"Ошибка синтеза голоса: {e}"
    finally:
        if src_path and src_path.exists():
            try:
                src_path.unlink()
            except Exception:
                pass
