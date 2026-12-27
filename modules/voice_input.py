"""[Модуль] Распознавание речи (микрофон) и активация по имени (wake-word)."""

import re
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


def is_stt_available() -> bool:
    return sr is not None


class VoiceInputController:
    def __init__(self):
        self._lock = threading.Lock()
        self._listening_once = False
        self._cancel_once = threading.Event()
        self._wake_stop = threading.Event()
        self._wake_thread: threading.Thread | None = None
        self._recognizer = sr.Recognizer() if sr else None
        if self._recognizer:
            self._recognizer.dynamic_energy_threshold = True
            self._recognizer.pause_threshold = 1.8
            self._recognizer.non_speaking_duration = 0.6

    def is_listening(self) -> bool:
        with self._lock:
            return self._listening_once

    def _get_pause_threshold(self) -> float:
        saved = load_settings().get("stt_pause_sec", 1.8)
        try:
            return max(0.8, min(4.0, float(saved)))
        except Exception:
            return 1.8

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

    def listen_once(
        self,
        on_result: Callable[[str], None],
        on_status: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_state: Callable[[bool], None] | None = None,
        timeout: float = 10.0,
        phrase_time_limit: float = 45.0,
    ) -> bool:
        """
        Разовое распознавание голоса по кнопке микрофона или после отклика по имени.
        Поддерживает длинные фразы (до 45 сек) с естественными паузами до 1.8–4 сек.
        """
        if not sr or not self._recognizer:
            if on_error:
                on_error("Установи SpeechRecognition и PyAudio для голосового ввода.")
            return False

        with self._lock:
            if self._listening_once:
                return False
            self._listening_once = True
            self._cancel_once.clear()

        def worker() -> None:
            if on_state:
                on_state(True)
            try:
                pause_sec = self._get_pause_threshold()
                self._recognizer.pause_threshold = pause_sec
                self._recognizer.non_speaking_duration = min(0.6, pause_sec * 0.4)

                if on_status:
                    on_status("Слушаю... (говори спокойно, паузы разрешены)")
                with sr.Microphone() as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.35)
                    audio = self._recognizer.listen(
                        source,
                        timeout=timeout,
                        phrase_time_limit=phrase_time_limit,
                    )
                if self._cancel_once.is_set():
                    return
                if on_status:
                    on_status("Распознаю речь...")
                text = self._recognize_audio(audio)
                if text:
                    print(f"[STT] Распознано: {text}")
                    on_result(text)
                elif on_error:
                    on_error("Не расслышала, попробуй ещё раз.")
            except sr.WaitTimeoutError:
                if on_error:
                    on_error("Тишина — я ничего не услышала.")
            except Exception as e:
                print(f"[STT] Ошибка микрофона: {e}")
                if on_error:
                    on_error(f"Ошибка микрофона: {e}")
            finally:
                with self._lock:
                    self._listening_once = False
                if on_state:
                    on_state(False)

        threading.Thread(target=worker, daemon=True).start()
        return True

    # --- Фоновый отклик на имя (отдельный модуль wake_word) ---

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
    ) -> bool:
        if not sr or not self._recognizer:
            print("[WakeWord] SpeechRecognition не установлен.")
            return False
        if self._wake_thread and self._wake_thread.is_alive():
            return True

        self._wake_stop.clear()

        def loop() -> None:
            print(f"[WakeWord] Фоновое прослушивание запущено (имя: {get_assistant_name()}).")
            wake_rec = sr.Recognizer()
            wake_rec.dynamic_energy_threshold = True
            wake_rec.pause_threshold = 0.9

            while not self._wake_stop.is_set():
                if not is_module_enabled("wake_word"):
                    time.sleep(1.5)
                    continue
                if self.is_listening():
                    time.sleep(0.35)
                    continue
                try:
                    with sr.Microphone() as source:
                        wake_rec.adjust_for_ambient_noise(source, duration=0.25)
                        audio = wake_rec.listen(source, timeout=3.0, phrase_time_limit=7.0)
                    if self._wake_stop.is_set():
                        break
                    text = self._recognize_audio(audio)
                    if not text:
                        continue
                    triggered, remainder = self._extract_after_wake_word(text)
                    if triggered:
                        print(f"[WakeWord] Отклик! Текст: «{text}»")
                        if remainder:
                            on_command(remainder)
                        elif on_wake_only:
                            on_wake_only()
                except sr.WaitTimeoutError:
                    continue
                except Exception as e:
                    print(f"[WakeWord] Пауза из-за ошибки микрофона: {e}")
                    time.sleep(3.0)
            print("[WakeWord] Остановлено.")

        self._wake_thread = threading.Thread(target=loop, daemon=True)
        self._wake_thread.start()
        return True

    def stop_wake_word(self) -> None:
        self._wake_stop.set()
