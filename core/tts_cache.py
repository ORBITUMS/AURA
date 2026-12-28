"""Кэш аудиофраз AURA 5.7 (assets/models/tts_cache/): мгновенное воспроизведение повторяющихся реплик."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import threading

from config import TTS_CACHE_DIR

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


class TTSAudioCache:
    """Кэширует синтезированные WAV по хэшу (preset, rvc_pitch, emotion, text)."""

    def __init__(self, cache_dir: Path | None = None):
        self.cache_dir = Path(cache_dir or TTS_CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._ffplay = shutil.which("ffplay")

    def _cache_path(self, voice_engine, text: str, emotion: str) -> Path:
        preset = str(getattr(voice_engine, "preset", "raw"))
        pitch = str(getattr(voice_engine, "rvc_pitch", 0))
        fx = "1" if getattr(voice_engine, "emotion_fx_enabled", True) else "0"
        raw_key = f"{preset}|{pitch}|{fx}|{emotion}|{text.strip()}".encode("utf-8")
        digest = hashlib.sha1(raw_key).hexdigest()[:16]
        return self.cache_dir / f"{digest}.wav"

    def has_cached(self, voice_engine, text: str, emotion: str = "neutral") -> bool:
        return self._cache_path(voice_engine, text, emotion).is_file()

    def _play_wav_file(self, wav_path: Path, volume: int = 100, on_speaking=None) -> bool:
        if not wav_path.is_file():
            return False
        if not self._ffplay:
            self._ffplay = shutil.which("ffplay")

        if on_speaking:
            try:
                on_speaking(True)
            except Exception:
                pass
        try:
            if self._ffplay:
                kwargs = {
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                    "check": False,
                }
                if IS_WINDOWS:
                    kwargs["creationflags"] = _CREATE_NO_WINDOW
                subprocess.run(
                    [
                        self._ffplay,
                        "-nodisp",
                        "-autoexit",
                        "-loglevel",
                        "quiet",
                        "-volume",
                        str(max(0, min(100, int(volume)))),
                        str(wav_path),
                    ],
                    **kwargs,
                )
                return True
            if IS_WINDOWS:
                import winsound

                winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
                return True
        except Exception as e:
            print(f"[TTSCache] Ошибка воспроизведения {wav_path.name}: {e}")
        finally:
            if on_speaking:
                try:
                    on_speaking(False)
                except Exception:
                    pass
        return False

    def speak_cached(
        self,
        voice_engine,
        text: str,
        emotion: str = "neutral",
        on_speaking=None,
        wait: bool = False,
    ) -> bool:
        """
        Если фраза уже в кэше — играет мгновенно (0 мс).
        Иначе синтезирует через voice_engine.synthesize_to_wav(), сохраняет в кэш и играет.
        """
        clean = (text or "").strip()
        if not clean or voice_engine is None or getattr(voice_engine, "muted", False):
            return False

        target = self._cache_path(voice_engine, clean, emotion)
        vol = int(getattr(voice_engine, "volume", 100))

        def _worker() -> None:
            if target.is_file():
                self._play_wav_file(target, volume=vol, on_speaking=on_speaking)
                return

            synth_fn = getattr(voice_engine, "synthesize_to_wav", None)
            if not callable(synth_fn):
                voice_engine.speak(clean, emotion)
                return

            src_wav = None
            try:
                src_wav = synth_fn(clean, emotion)
                if src_wav and Path(src_wav).is_file():
                    with self._lock:
                        self.cache_dir.mkdir(parents=True, exist_ok=True)
                        tmp = target.with_suffix(".tmp.wav")
                        shutil.copy2(str(src_wav), str(tmp))
                        tmp.replace(target)
                    self._play_wav_file(target, volume=vol, on_speaking=on_speaking)
                else:
                    voice_engine.speak(clean, emotion)
            except Exception as e:
                print(f"[TTSCache] Фоллбэк на обычную озвучку: {e}")
                voice_engine.speak(clean, emotion)
            finally:
                if src_wav and Path(src_wav).exists():
                    try:
                        Path(src_wav).unlink()
                    except Exception:
                        pass

        if wait:
            _worker()
        else:
            threading.Thread(target=_worker, daemon=True).start()
        return True

    def clear_cache(self) -> int:
        removed = 0
        with self._lock:
            for f in self.cache_dir.glob("*.wav"):
                try:
                    f.unlink()
                    removed += 1
                except Exception:
                    pass
        return removed
