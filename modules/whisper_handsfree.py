"""[Модуль] Локальный Whisper STT, Hands-Free Voice Call и Авто-тихий режим при созвонах — AURA 5.9.1:
Объединяет 3 голосовых/аудио-функции в одном модуле:
- п. 17: Локальный офлайн STT на базе faster-whisper (tiny/base/small, CPU int8) с авто-фоллбэком на Google STT.
- п. 20: Hands-Free Voice Call — непрерывный разговорный режим без кликов по микрофону (VAD + мгновенное перебивание VOXRA/TTS).
- п. 21: Аудио-реакция на системный звук — автопереход в тихий текстовый режим во время звонков (Discord, Zoom, Meet, Teams) или занятого микрофона."""

import io
import math
import shutil
import struct
import subprocess
import sys
import threading
import time
from typing import Callable
import wave

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import psutil
except ImportError:
    psutil = None

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "whisper_handsfree",
    "title": "Локальный Whisper, Hands-Free и Авто-мьют",
    "description": "Офлайн распознавание речи faster-whisper, непрерывный голосовой режим (как с Джарвисом) и авто-тишина во время звонков/видео.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Whisper STT, Hands-Free и Авто-мьют",
    "guide_body": (
        "• Локальный Whisper (faster-whisper): работает полностью офлайн на CPU, точнее распознаёт русскую речь и техтермины. "
        "Если пакет faster-whisper не установлен (`pip install faster-whisper`), автоматически используется Google STT.\n"
        "• Hands-Free Voice Call: скажи «включи голосовой звонок» (или «режим разговора») — можно общаться без кликов по микрофону "
        "с мгновенным перебиванием. Выход — фраза «выключи голосовой звонок».\n"
        "• Авто-мьют при созвонах: если запущен звонок в Discord/Zoom/Teams/Meet или другое приложение использует микрофон, "
        "Аура сама переходит в беззвучный текстовый режим, чтобы не перебивать собеседников."
    ),
    "prompt_hint": (
        "Голосовой режим: [SYS_CMD: handsfree_start] — включить непрерывный голосовой разговор, "
        "[SYS_CMD: handsfree_stop] — выключить его."
    ),
    "settings": [
        {
            "key": "stt_engine",
            "label": "Движок распознавания речи (STT)",
            "type": "choice",
            "default": "auto",
            "options": [
                ("auto", "Авто (faster-whisper если есть → Google STT)"),
                ("whisper", "Локальный faster-whisper (офлайн)"),
                ("google", "Google Speech Recognition (онлайн)"),
            ],
        },
        {
            "key": "whisper_model_size",
            "label": "Размер модели faster-whisper (CPU)",
            "type": "choice",
            "default": "base",
            "options": [
                ("tiny", "tiny (~75 МБ, максимально быстро)"),
                ("base", "base (~145 МБ, баланс — рекомендуется)"),
                ("small", "small (~460 МБ, высокая точность)"),
            ],
        },
        {
            "key": "auto_mute_on_call",
            "label": "Авто-тихий режим во время звонков и созвонов",
            "type": "bool",
            "default": True,
            "hint": "Если микрофон занят другим приложением или идёт звонок в Discord/Zoom/Meet — отвечает только текстом.",
        },
    ],
}

# ============================================================
# п. 17: Локальный faster-whisper STT
# ============================================================

_whisper_lock = threading.Lock()
_whisper_model = None
_whisper_loaded_size = ""


def is_faster_whisper_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        return False


def _get_whisper_model():
    global _whisper_model, _whisper_loaded_size
    size = str(load_settings().get("whisper_model_size", "base") or "base").strip().lower()
    if size not in ("tiny", "base", "small", "medium"):
        size = "base"

    with _whisper_lock:
        if _whisper_model is not None and _whisper_loaded_size == size:
            return _whisper_model
        try:
            from faster_whisper import WhisperModel  # type: ignore

            print(f"[Whisper] Загружаю локальную модель faster-whisper ({size}, CPU int8)...")
            _whisper_model = WhisperModel(size, device="cpu", compute_type="int8")
            _whisper_loaded_size = size
            print(f"[Whisper] Модель {size} готова.")
            return _whisper_model
        except Exception as e:
            print(f"[Whisper] Не удалось загрузить faster-whisper: {e}")
            return None


def pcm16_to_wav_bytes(pcm_data: bytes, sample_rate: int = 16000, sample_width: int = 2) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return buf.getvalue()


def transcribe_pcm16_whisper(pcm_data: bytes, sample_rate: int = 16000, language: str = "ru") -> str | None:
    """Распознаёт 16-bit mono PCM через локальный faster-whisper. Возвращает текст или None при недоступности."""
    if not pcm_data or not is_faster_whisper_available():
        return None
    model = _get_whisper_model()
    if model is None:
        return None
    try:
        wav_io = io.BytesIO(pcm16_to_wav_bytes(pcm_data, sample_rate=sample_rate))
        lang_code = (language or "ru").split("-")[0].strip().lower() or "ru"
        segments, _info = model.transcribe(
            wav_io,
            language=lang_code,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text and seg.text.strip()).strip()
        return text
    except Exception as e:
        print(f"[Whisper] Ошибка транскрибации: {e}")
        return None


def should_use_whisper() -> bool:
    if not is_module_enabled("whisper_handsfree"):
        return False
    eng = str(load_settings().get("stt_engine", "auto") or "auto").strip().lower()
    if eng == "google":
        return False
    return is_faster_whisper_available()


# ============================================================
# п. 21: Аудио-реакция на системный звук (авто-мьют при созвонах)
# ============================================================

_CALL_WINDOW_KEYWORDS = (
    "zoom meeting", "zoom workplace", "google meet", "microsoft teams", "skype",
    "discord", "голосовой канал", "voice connected", "звонок", "telegram call", "jitsi",
)


def is_external_call_or_mic_busy(active_window_title: str = "") -> tuple[bool, str]:
    """Проверяет, идёт ли сейчас созвон или используется ли микрофон другим приложением.
    Возвращает (should_be_quiet, reason)."""
    if not is_module_enabled("whisper_handsfree"):
        return False, ""
    if not bool(load_settings().get("auto_mute_on_call", True)):
        return False, ""

    # 1. На Linux проверяем pactl list source-outputs (кто прямо сейчас пишет с микрофона, кроме python/AURA)
    if not IS_WINDOWS and shutil.which("pactl"):
        try:
            res = subprocess.run(
                ["pactl", "list", "source-outputs"],
                capture_output=True,
                text=True,
                timeout=1.2,
                check=False,
            )
            if res.returncode == 0 and "Source Output #" in res.stdout:
                for block in res.stdout.split("Source Output #")[1:]:
                    low = block.lower()
                    if "corked: yes" in low:
                        continue
                    if any(own in low for own in ("python", "aura", "pulseaudio", "pavucontrol")):
                        continue
                    if any(app in low for app in ("discord", "zoom", "teams", "webrtc", "chromium", "firefox", "telegram", "obs", "skype")):
                        return True, "активный созвон / запись микрофона"
        except Exception:
            pass

    # 2. Проверка по заголовку активного окна (кроссплатформенно: Windows + Linux)
    low_title = (active_window_title or "").lower()
    if low_title and any(k in low_title for k in _CALL_WINDOW_KEYWORDS):
        # Для Discord считаем созвоном только если не просто текстовый чат, или если реально запущен голосовой процесс
        if "discord" not in low_title or "voice" in low_title or "звонок" in low_title:
            return True, f"активное окно созвона ({active_window_title[:40]})"

    # 3. Проверка запущенных процессов Zoom / Teams
    if psutil is not None:
        try:
            for proc in psutil.process_iter(["name"]):
                pname = str(proc.info.get("name") or "").lower()
                if pname in ("zoom.exe", "zoom", "ms-teams.exe", "teams.exe", "teams"):
                    return True, f"активное приложение созвонов ({pname})"
        except Exception:
            pass

    return False, ""


# ============================================================
# п. 20: Hands-Free Voice Call (непрерывный VAD + перебивание)
# ============================================================

def _calc_rms(chunk: bytes) -> float:
    n = len(chunk) // 2
    if n <= 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", chunk[: n * 2])
    return math.sqrt(sum(s * s for s in samples) / n)


class HandsFreeCallController:
    """Непрерывный голосовой режим (JARVIS Voice Call):
    слушает микрофон по VAD, мгновенно перебивает озвучку при начале речи и отправляет фразу после паузы."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None

    def is_active(self) -> bool:
        with self._lock:
            return self._active

    def start(
        self,
        on_utterance: Callable[[str], None],
        on_barge_in: Callable[[], None] | None = None,
        on_state: Callable[[bool], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> tuple[bool, str]:
        if not is_module_enabled("whisper_handsfree"):
            return False, "Включи модуль «Локальный Whisper, Hands-Free и Авто-мьют» в Настройках."
        if sr is None:
            return False, "Установи SpeechRecognition и PyAudio для Hands-Free режима."

        with self._lock:
            if self._active:
                return True, "Голосовой режим Hands-Free уже активен!"
            self._active = True
            self._stop_ev.clear()

        def _loop() -> None:
            rec = sr.Recognizer()
            if on_state:
                on_state(True)
            if on_status:
                on_status("Hands-Free режим включён — говори свободно, можно перебивать!")

            try:
                with sr.Microphone() as source:
                    sample_rate = int(getattr(source, "SAMPLE_RATE", 16000) or 16000)
                    sample_width = int(getattr(source, "SAMPLE_WIDTH", 2) or 2)
                    chunk_size = int(getattr(source, "CHUNK", 1024) or 1024)
                    sec_per_chunk = max(0.01, chunk_size / float(sample_rate))

                    # Калибровка шума
                    noise_samples = [_calc_rms(source.stream.read(chunk_size)) for _ in range(8)]
                    noise_samples.sort()
                    med_noise = noise_samples[len(noise_samples) // 2] if noise_samples else 160.0
                    start_thr = max(210.0, med_noise * 2.1)
                    keep_thr = max(130.0, start_thr * 0.58)

                    pre_roll: list[bytes] = []
                    pre_max = max(4, int(round(0.35 / sec_per_chunk)))
                    recorded: list[bytes] = []
                    speaking = False
                    confirm_cnt = 0
                    silent_sec = 0.0
                    speech_t0 = 0.0
                    pause_limit = 1.65

                    while not self._stop_ev.is_set():
                        raw = source.stream.read(chunk_size)
                        rms = _calc_rms(raw)
                        now = time.monotonic()

                        if not speaking:
                            pre_roll.append(raw)
                            if len(pre_roll) > pre_max:
                                pre_roll.pop(0)
                            if rms >= start_thr:
                                confirm_cnt += 1
                                if confirm_cnt >= 3:
                                    speaking = True
                                    speech_t0 = now
                                    silent_sec = 0.0
                                    recorded = list(pre_roll)
                                    pre_roll.clear()
                                    if on_barge_in:
                                        on_barge_in()
                            else:
                                confirm_cnt = 0
                                med_noise = med_noise * 0.97 + rms * 0.03
                                start_thr = max(210.0, min(2600.0, med_noise * 2.1))
                                keep_thr = max(130.0, start_thr * 0.58)
                        else:
                            recorded.append(raw)
                            if rms >= keep_thr:
                                silent_sec = 0.0
                            else:
                                silent_sec += sec_per_chunk

                            if (silent_sec >= pause_limit and (now - speech_t0) >= 0.6) or (now - speech_t0) >= 22.0:
                                pcm = b"".join(recorded)
                                recorded.clear()
                                speaking = False
                                confirm_cnt = 0

                                text = ""
                                if should_use_whisper():
                                    text = transcribe_pcm16_whisper(pcm, sample_rate=sample_rate) or ""
                                if not text:
                                    try:
                                        audio = sr.AudioData(pcm, sample_rate, sample_width)
                                        text = rec.recognize_google(audio, language="ru-RU").strip()
                                    except Exception:
                                        text = ""

                                if text:
                                    low_t = text.lower()
                                    if any(k in low_t for k in ("выключи голосовой звонок", "выключи hands-free", "стоп звонок", "закончи разговор")):
                                        self._stop_ev.set()
                                        if on_status:
                                            on_status("Голосовой режим Hands-Free выключен.")
                                        break
                                    on_utterance(text)
            except Exception as e:
                print(f"[HandsFree] Ошибка: {e}")
                if on_status:
                    on_status(f"Hands-Free остановлен: {e}")
            finally:
                with self._lock:
                    self._active = False
                if on_state:
                    on_state(False)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()
        return True, "Hands-Free голосовой звонок запущен! Говори свободно, я слушаю ♡"

    def stop(self) -> tuple[bool, str]:
        with self._lock:
            was = self._active
            self._stop_ev.set()
            self._active = False
        return True, ("Остановила Hands-Free голосовой режим." if was else "Hands-Free режим уже выключен.")


handsfree_call = HandsFreeCallController()
