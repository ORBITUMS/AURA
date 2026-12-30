"""[Модуль] Распознавание речи (микрофон) с 3 режимами (Умная пауза / Ручной toggle / Быстрый),
выключением по повторному клику на микрофон и фоновым откликом по имени."""

import ctypes
import math
import re
import struct
import sys
import threading
import time
from typing import Callable

from config import STT_LANGUAGE
from core.module_manager import get_assistant_name, is_module_enabled
from core.settings import load_settings

try:
    import speech_recognition as sr
except ImportError:
    sr = None

MODULE_META = {
    "id": "voice_input",
    "title": "Голосовой ввод (микрофон)",
    "description": "Кнопка микрофона рядом с полем ввода — надиктовка голосом (Умная пауза, Ручной вкл/выкл, Быстрые команды).",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Голосовой ввод (микрофон)",
    "guide_body": (
        "Нажми кнопку микрофона под строкой ввода — она загорится красным. Повторное нажатие сразу останавливает запись "
        "(и отправляет сказанное, если ты уже успел что-то сказать). В Настройки → Микрофон можно выбрать режим:\n"
        "• Умная пауза — сглаженный детектор речи, не обрывает на полуслове и не залипает на шуме.\n"
        "• Ручной (нажал → говоришь → нажал ещё раз) — вообще не обрывает по паузам.\n"
        "• Быстрые команды — быстрая отправка через 0.9 сек тишины."
    ),
    "settings": [
        {
            "key": "stt_mode",
            "label": "Режим голосового ввода",
            "type": "choice",
            "default": "auto_smart",
            "options": [
                ("auto_smart", "Умная пауза (стабильный, рекомендуется)"),
                ("toggle", "Ручной (нажал → говоришь → нажал снова)"),
                ("fast", "Быстрые команды (пауза 0.9 сек)"),
            ],
        },
        {
            "key": "stt_pause_sec",
            "label": "Пауза до отправки речи",
            "type": "choice",
            "default": 1.6,
            "options": [(1.0, "1.0 сек"), (1.6, "1.6 сек"), (2.4, "2.4 сек"), (3.5, "3.5 сек")],
        },
    ],
}

_alsa_handler_ref = None


def _silence_linux_alsa_spam() -> None:
    """Глушит безобидный C-спам ALSA/JACK (pcm_oss, jack server is not running) в консоли Linux."""
    global _alsa_handler_ref
    if not sys.platform.startswith("linux") or _alsa_handler_ref is not None:
        return
    try:
        err_func_t = ctypes.CFUNCTYPE(
            None, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p
        )
        _alsa_handler_ref = err_func_t(lambda *_args: None)
        asound = ctypes.cdll.LoadLibrary("libasound.so.2")
        asound.snd_lib_error_set_handler(_alsa_handler_ref)
    except Exception:
        pass


def _diagnose_mic_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "no default input device" in msg or "invalid input device" in msg:
        return (
            "Микрофон не найден по умолчанию. Проверь в настройках звука ОС, "
            "выбрано ли устройство ввода (PipeWire / PulseAudio / Windows)."
        )
    if "pyaudio" in msg:
        return "Не установлен PyAudio (на Linux: sudo apt install portaudio19-dev && pip install PyAudio)."
    if "busy" in msg or "device unavailable" in msg:
        return "Микрофон сейчас занят другим приложением."
    return f"Ошибка микрофона: {exc}"


def _calc_pcm16_rms(chunk: bytes) -> float:
    """Вычисляет RMS громкость 16-bit PCM фрейма без устаревшего audioop (совместимо с Python 3.12/3.13)."""
    n = len(chunk) // 2
    if n <= 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", chunk[: n * 2])
    acc = sum(s * s for s in samples)
    return math.sqrt(acc / n)


def is_stt_available() -> bool:
    return sr is not None


class VoiceInputController:
    def __init__(self):
        _silence_linux_alsa_spam()
        self._lock = threading.Lock()
        self._listening_once = False
        self._stop_once = threading.Event()
        self._commit_on_stop = True
        self._wake_stop = threading.Event()
        self._wake_thread: threading.Thread | None = None
        self._recognizer = sr.Recognizer() if sr else None

    def is_listening(self) -> bool:
        with self._lock:
            return self._listening_once

    def stop_listening(self, commit: bool = True) -> bool:
        """Мгновенно останавливает активную запись (повторный клик по микрофону)."""
        with self._lock:
            if not self._listening_once:
                return False
            self._commit_on_stop = bool(commit)
            self._stop_once.set()
            return True

    @staticmethod
    def _get_stt_params() -> dict:
        s = load_settings()
        mode = str(s.get("stt_mode", "auto_smart") or "auto_smart").strip().lower()
        if mode not in ("auto_smart", "toggle", "fast"):
            mode = "auto_smart"
        try:
            pause_sec = max(0.8, min(6.0, float(s.get("stt_pause_sec", 2.2))))
        except Exception:
            pause_sec = 2.2
        try:
            max_sec = max(8.0, min(90.0, float(s.get("stt_max_sec", 25.0))))
        except Exception:
            max_sec = 25.0
        sens = str(s.get("stt_sensitivity", "auto") or "auto").strip().lower()
        if sens not in ("auto", "high", "medium", "low"):
            sens = "auto"

        if mode == "fast":
            pause_sec = min(pause_sec, 0.95)
            max_sec = min(max_sec, 12.0)
        elif mode == "auto_smart":
            # В «Умной паузе» не позволяем слишком короткий обрыв речи
            pause_sec = max(1.8, pause_sec)
        elif mode == "toggle":
            max_sec = max(max_sec, 60.0)
        return {
            "mode": mode,
            "pause_sec": pause_sec,
            "max_sec": max_sec,
            "sensitivity": sens,
        }

    def _recognize_audio(self, audio) -> str:
        if not self._recognizer or not sr:
            return ""
        lang = str(load_settings().get("stt_language", STT_LANGUAGE) or STT_LANGUAGE)
        try:
            return self._recognizer.recognize_google(audio, language=lang).strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as e:
            print(f"[STT] Ошибка сервиса распознавания: {e}")
            return ""

    def _record_chunked(
        self,
        source,
        mode: str,
        pause_sec: float,
        max_sec: float,
        sensitivity: str,
        start_timeout: float = 10.0,
    ) -> tuple[bytes | None, bool]:
        """Чанковая запись ~50мс с адаптивным порогом шума и мгновенной реакцией на кнопку стоп.
        Возвращает (pcm_bytes_or_none, cancelled_empty)."""
        sample_rate = int(getattr(source, "SAMPLE_RATE", 16000) or 16000)
        chunk_size = int(getattr(source, "CHUNK", 1024) or 1024)
        sec_per_chunk = max(0.01, chunk_size / float(sample_rate))

        calib_frames = max(4, int(round(0.32 / sec_per_chunk)))
        noise_samples: list[float] = []
        for _ in range(calib_frames):
            if self._stop_once.is_set():
                return None, True
            raw = source.stream.read(chunk_size)
            noise_samples.append(_calc_pcm16_rms(raw))

        # Медиана шума (устойчива к случайному щелчку мыши при клике по микрофону!)
        noise_samples.sort()
        median_noise = noise_samples[len(noise_samples) // 2] if noise_samples else 120.0

        sens_map = {
            "high": (1.45, 95.0),
            "auto": (1.85, 160.0),
            "medium": (2.25, 240.0),
            "low": (2.90, 380.0),
        }
        mult, floor_rms = sens_map.get(sensitivity, (1.85, 160.0))
        start_thresh = max(floor_rms, median_noise * mult)
        # Усиленный гистерезис: удерживать речь заметно легче, чем стартовать (не обрывает на тихих слогах и вздохах!)
        keep_thresh = max(floor_rms * 0.58, start_thresh * 0.58)

        pre_roll_max = max(4, int(round(0.40 / sec_per_chunk)))
        pre_roll: list[bytes] = []
        recorded: list[bytes] = []

        t0 = time.monotonic()
        speech_started = (mode == "toggle")
        speech_chunks = 0
        speech_confirm_chunks = max(3, int(round(0.24 / sec_per_chunk)))
        silent_sec = 0.0
        speech_start_ts = t0 if speech_started else 0.0

        while True:
            if self._stop_once.is_set():
                if not self._commit_on_stop:
                    return None, True
                if mode == "toggle":
                    return (b"".join(recorded) if len(recorded) >= 3 else None), (len(recorded) < 3)
                if speech_started and len(recorded) >= 4:
                    return b"".join(recorded), False
                return None, True

            raw = source.stream.read(chunk_size)
            rms = _calc_pcm16_rms(raw)
            now = time.monotonic()

            if mode == "toggle":
                recorded.append(raw)
                if (now - t0) >= max_sec:
                    break
                continue

            if not speech_started:
                pre_roll.append(raw)
                if len(pre_roll) > pre_roll_max:
                    pre_roll.pop(0)

                if rms >= start_thresh:
                    speech_chunks += 1
                    if speech_chunks >= speech_confirm_chunks:
                        speech_started = True
                        speech_start_ts = now
                        recorded.extend(pre_roll)
                        pre_roll.clear()
                        silent_sec = 0.0
                else:
                    speech_chunks = 0
                    median_noise = median_noise * 0.96 + rms * 0.04
                    start_thresh = max(floor_rms, min(2800.0, median_noise * mult))
                    keep_thresh = max(floor_rms * 0.58, start_thresh * 0.58)

                if (now - t0) >= start_timeout:
                    return None, False
            else:
                recorded.append(raw)
                if rms >= keep_thresh:
                    silent_sec = 0.0
                else:
                    silent_sec += sec_per_chunk

                if silent_sec >= pause_sec and (now - speech_start_ts) >= 0.75:
                    break
                if (now - speech_start_ts) >= max_sec:
                    break

        return (b"".join(recorded) if recorded else None), False

    def listen_once(
        self,
        on_result: Callable[[str], None],
        on_status: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_state: Callable[[bool], None] | None = None,
        timeout: float = 10.0,
        phrase_time_limit: float = 45.0,
    ) -> bool:
        if not sr or not self._recognizer:
            if on_error:
                on_error("Установи SpeechRecognition и PyAudio для голосового ввода.")
            return False

        with self._lock:
            if self._listening_once:
                return False
            self._listening_once = True
            self._commit_on_stop = True
            self._stop_once.clear()

        def worker() -> None:
            _silence_linux_alsa_spam()
            if on_state:
                on_state(True)
            try:
                params = self._get_stt_params()
                mode = params["mode"]
                pause_sec = params["pause_sec"]
                max_sec = min(float(phrase_time_limit), params["max_sec"]) if mode != "toggle" else params["max_sec"]

                if on_status:
                    if mode == "toggle":
                        on_status("Слушаю… (нажми на микрофон ещё раз, чтобы отправить)")
                    else:
                        on_status("Слушаю… (нажми на микрофон, чтобы остановить)")

                with sr.Microphone() as source:
                    pcm_data, cancelled_empty = self._record_chunked(
                        source,
                        mode=mode,
                        pause_sec=pause_sec,
                        max_sec=max_sec,
                        sensitivity=params["sensitivity"],
                        start_timeout=timeout,
                    )
                    sample_rate = int(getattr(source, "SAMPLE_RATE", 16000) or 16000)
                    sample_width = int(getattr(source, "SAMPLE_WIDTH", 2) or 2)

                if cancelled_empty:
                    if on_status:
                        on_status("Голосовой ввод выключен.")
                    return

                if not pcm_data:
                    if on_error:
                        on_error("Тишина — я ничего не услышала.")
                    return

                audio = sr.AudioData(pcm_data, sample_rate, sample_width)
                if on_status:
                    on_status("Распознаю речь...")
                text = self._recognize_audio(audio)
                if text:
                    print(f"[STT/{mode}] Распознано: {text}")
                    on_result(text)
                elif on_error:
                    on_error("Не расслышала, попробуй ещё раз.")
            except Exception as e:
                hint = _diagnose_mic_error(e)
                print(f"[STT] {hint}")
                if on_error:
                    on_error(hint)
            finally:
                with self._lock:
                    self._listening_once = False
                if on_state:
                    on_state(False)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _extract_after_wake_word(self, text: str) -> tuple[bool, str]:
        name = get_assistant_name().strip()
        if not name:
            return False, ""

        stem = name[:-1] if len(name) >= 4 and name.lower().endswith(("а", "я")) else name
        pattern = re.compile(rf"\b{re.escape(stem)}[а-яё]*\b[,!?\s:-]*", flags=re.IGNORECASE)
        m = pattern.search(text)
        if not m:
            return False, ""

        remainder = text[m.end():].strip()
        return True, remainder

    def start_wake_word(
        self,
        on_command: Callable[[str], None],
        on_wake_only: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_barge_in: Callable[[], None] | None = None,
    ) -> bool:
        if not sr or not self._recognizer:
            print("[WakeWord] SpeechRecognition не установлен.")
            return False
        if self._wake_thread and self._wake_thread.is_alive():
            return True

        self._wake_stop.clear()

        def loop() -> None:
            _silence_linux_alsa_spam()
            print(f"[WakeWord] Фоновое прослушивание запущено (имя: {get_assistant_name()}).")
            wake_rec = sr.Recognizer()
            wake_rec.dynamic_energy_threshold = False
            wake_rec.pause_threshold = 0.85
            notified_err = False

            while not self._wake_stop.is_set():
                if not is_module_enabled("wake_word"):
                    time.sleep(1.5)
                    continue
                if self.is_listening():
                    time.sleep(0.35)
                    continue
                try:
                    with sr.Microphone() as source:
                        wake_rec.adjust_for_ambient_noise(source, duration=0.35)
                        wake_rec.energy_threshold = max(160, wake_rec.energy_threshold)
                        notified_err = False
                        while not self._wake_stop.is_set() and is_module_enabled("wake_word") and not self.is_listening():
                            try:
                                audio = wake_rec.listen(source, timeout=2.0, phrase_time_limit=5.5)
                            except sr.WaitTimeoutError:
                                continue
                            if self._wake_stop.is_set():
                                break
                            text = self._recognize_audio(audio)
                            if not text:
                                continue
                            triggered, remainder = self._extract_after_wake_word(text)
                            if triggered:
                                print(f"[WakeWord] Отклик! Текст: «{text}»")
                                if on_barge_in:
                                    on_barge_in()
                                if remainder:
                                    on_command(remainder)
                                elif on_wake_only:
                                    on_wake_only()
                except Exception as e:
                    hint = _diagnose_mic_error(e)
                    print(f"[WakeWord] {hint}")
                    if on_error and not notified_err:
                        notified_err = True
                        on_error(hint)
                    time.sleep(4.0)
            print("[WakeWord] Остановлено.")

        self._wake_thread = threading.Thread(target=loop, daemon=True)
        self._wake_thread.start()
        return True

    def stop_wake_word(self) -> None:
        self._wake_stop.set()
