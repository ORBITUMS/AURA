"""Выделенный рабочий поток BrainWorker AURA 6.0.

Золотое правило потоков v6.0:
- Весь Playwright (DeepSeek Web, TelegramWebClient, SoundCloudWebClient) живёт СТРОГО здесь.
- Связь с PyQt6 UI — только через сигналы (pyqtSignal).
- Конечный автомат состояний (WorkerStateMachine): IDLE -> BUSY -> WAITING_NEXT -> TG_CHAT -> IDLE
  с гарантированным сбросом в finally, чтобы красная лампочка и временные статусы никогда не зависали.
"""

import os
from pathlib import Path
import queue
import re
import threading
import traceback

from PyQt6.QtCore import QThread, pyqtSignal

from core.deepseek_client import DeepSeekClient
from core.logger import log_error, log_info, log_quick, log_tg, log_warn
from core.mock_client import MockDeepSeekClient
from core.quick_router import QuickCommandRouter
from core.reaction_sounds import ensure_reactions_dir, play_reaction_sound, split_speech_and_reactions
from core.settings import load_settings
from core.tts import VoiceEngine
from core.tts_cache import TTSAudioCache
from modules.api_llm import CustomVoiceApiEngine, load_custom_api_config
from modules.tg_voice import synthesize_voice_mp3
from modules.window_watcher import window_watcher

_RE_TTS_HEARTS = re.compile(r"(?:<\s*3+|[♡♥❤❤️💖💕💗💓💞💘💝]+)", flags=re.IGNORECASE)
_RE_TTS_SQUEAL = re.compile(r"(?:,\s*)?\bу+и{3,}\b[!.,?\s]*", flags=re.IGNORECASE)


def clean_for_tts(text: str) -> str:
    """Убирает <3, сердечки и визг «уиииииииии» перед озвучкой, оставляя их в тексте баббла."""
    if not text:
        return ""
    out = _RE_TTS_HEARTS.sub("", text)
    out = _RE_TTS_SQUEAL.sub("", out)
    out = re.sub(r"\s+([.,!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


class WorkerStateMachine:
    """Конечный автомат состояний BrainWorker: IDLE -> BUSY -> WAITING_NEXT -> TG_CHAT -> IDLE."""

    IDLE = "IDLE"
    BUSY = "BUSY"
    WAITING_NEXT = "WAITING_NEXT"
    TG_CHAT = "TG_CHAT"

    _LAMP_MAP = {
        IDLE: "idle",
        BUSY: "red",
        WAITING_NEXT: "yellow",
        TG_CHAT: "tg_chat",
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: str = self.IDLE
        self._tg_chat_active: bool = False

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def lamp(self) -> str:
        with self._lock:
            if self._state == self.IDLE and self._tg_chat_active:
                return "tg_chat"
            return self._LAMP_MAP.get(self._state, "idle")

    def set_tg_chat_active(self, active: bool) -> tuple[str, str]:
        with self._lock:
            self._tg_chat_active = bool(active)
            if self._state in (self.IDLE, self.TG_CHAT):
                self._state = self.TG_CHAT if self._tg_chat_active else self.IDLE
            return self._state, self._lamp_unlocked()

    def transition(self, new_state: str) -> tuple[str, str]:
        with self._lock:
            if new_state == self.IDLE and self._tg_chat_active:
                self._state = self.TG_CHAT
            elif new_state in self._LAMP_MAP:
                self._state = new_state
            else:
                self._state = self.IDLE
            return self._state, self._lamp_unlocked()

    def reset_to_rest(self) -> tuple[str, str]:
        with self._lock:
            self._state = self.TG_CHAT if self._tg_chat_active else self.IDLE
            return self._state, self._lamp_unlocked()

    def _lamp_unlocked(self) -> str:
        if self._state == self.IDLE and self._tg_chat_active:
            return "tg_chat"
        return self._LAMP_MAP.get(self._state, "idle")


class BrainWorker(QThread):
    screen_capture_requested = pyqtSignal(bool)
    reply_ready = pyqtSignal(str, str)
    status_changed = pyqtSignal(str)
    temp_status_changed = pyqtSignal(str)  # "" означает: убрать временный статус и вернуть последнюю реплику
    state_changed = pyqtSignal(str)
    tg_chat_requested = pyqtSignal(str, int)
    tg_chat_stop_requested = pyqtSignal()
    shutdown_requested = pyqtSignal()
    restart_requested = pyqtSignal(str)
    tg_messages_polled = pyqtSignal(list)
    speaking_changed = pyqtSignal(bool)
    setting_changed = pyqtSignal(str, object)
    error_action_requested = pyqtSignal(str, str)
    queue_size_changed = pyqtSignal(int)
    status_lamp_changed = pyqtSignal(str)
    tg_unread_polled = pyqtSignal(list)
    ui_action_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._queue_lock = threading.Lock()
        self._user_tasks_queued = 0
        self._fsm = WorkerStateMachine()
        self._tts = VoiceEngine(on_speaking_changed=self.speaking_changed.emit)
        self._tts_cache = TTSAudioCache()
        self._voice_api = CustomVoiceApiEngine()
        ensure_reactions_dir()
        self._quick_router: QuickCommandRouter | None = None
        self._client: DeepSeekClient | None = None
        self._busy = True
        self._pending_show_browser: bool | None = None
        self._screen_event = threading.Event()
        self._screen_result: Path | None = None

    def is_busy(self) -> bool:
        return self._busy or not self._queue.empty()

    def current_state(self) -> str:
        return self._fsm.state

    def _emit_fsm(self, state: str, lamp: str) -> None:
        self.state_changed.emit(state)
        self.status_lamp_changed.emit(lamp)

    def _set_state(self, new_state: str) -> None:
        st, lamp = self._fsm.transition(new_state)
        self._emit_fsm(st, lamp)

    def _reset_state(self) -> None:
        st, lamp = self._fsm.reset_to_rest()
        self._emit_fsm(st, lamp)

    def _on_client_lamp(self, lamp_name: str) -> None:
        if lamp_name == "yellow":
            self._set_state(WorkerStateMachine.WAITING_NEXT)
        elif lamp_name == "red":
            self._set_state(WorkerStateMachine.BUSY)
        elif lamp_name == "tg_chat":
            st, lamp = self._fsm.set_tg_chat_active(True)
            self._emit_fsm(st, lamp)
        else:
            self._reset_state()

    def _emit_temp_status(self, text: str) -> None:
        self.temp_status_changed.emit(text)

    def _change_user_queue(self, delta: int) -> None:
        with self._queue_lock:
            self._user_tasks_queued = max(0, self._user_tasks_queued + delta)
            val = self._user_tasks_queued
        self.queue_size_changed.emit(val)

    def _request_screen_capture(self, hide_self: bool = True, silent: bool = False) -> Path | None:
        self._screen_result = None
        self._screen_event.clear()
        if not silent:
            self._emit_temp_status("Смотрит экран...")
        self.screen_capture_requested.emit(bool(hide_self))
        if not self._screen_event.wait(timeout=10.0):
            log_warn("Screen", "Таймаут ожидания скриншота из UI-потока.")
        return self._screen_result

    def provide_screen_capture(self, path: Path | None, geo: tuple[int, int, int, int] | None = None) -> None:
        if geo and self._client and hasattr(self._client, "set_screen_geometry"):
            self._client.set_screen_geometry(*geo)
        self._screen_result = path
        self._screen_event.set()

    def _on_interim_reply(self, emotion: str, text: str) -> None:
        if text and not (self._client and self._client._aborted):
            self.reply_ready.emit(emotion, text)
            self._speak(text, emotion)

    def _on_setting_changed(self, key: str, value: object) -> None:
        self.setting_changed.emit(key, value)

    def _speak_segments(self, cleaned: str, emotion: str = "neutral", cached: bool = False) -> None:
        if not cleaned or getattr(self._tts, "muted", False):
            return
        try:
            from modules.whisper_handsfree import is_external_call_or_mic_busy
            cur_win = window_watcher.get_active_window_title() if hasattr(window_watcher, "get_active_window_title") else ""
            quiet_call, _reason = is_external_call_or_mic_busy(cur_win)
            if quiet_call:
                return
        except Exception:
            pass

        raw_vmode = str(load_settings().get("voice_engine_mode") or load_custom_api_config().voice_mode or "local").strip().lower()
        segments = split_speech_and_reactions(cleaned)
        vol = int(getattr(self._tts, "volume", 100))

        if raw_vmode in ("api", "voxra") and self._voice_api.is_configured():
            threading.Thread(
                target=self._voice_api.speak_pipeline,
                kwargs={
                    "segments": segments,
                    "volume": vol,
                    "on_speaking": self.speaking_changed.emit,
                    "emotion": emotion,
                    "play_reaction_fn": play_reaction_sound,
                },
                daemon=True,
            ).start()
            return

        has_reactions = any(kind == "sound" for kind, _ in segments)
        if not has_reactions:
            if cached:
                self._tts_cache.speak_cached(
                    self._tts, cleaned, emotion=emotion, on_speaking=self.speaking_changed.emit
                )
            else:
                self._tts.speak(cleaned, emotion)
            return

        def _seq_worker() -> None:
            for seg_type, payload in segments:
                if self._client and self._client._aborted:
                    break
                if seg_type == "sound":
                    self.speaking_changed.emit(True)
                    try:
                        play_reaction_sound(payload, volume=vol)
                    finally:
                        self.speaking_changed.emit(False)
                else:
                    self._tts_cache.speak_cached(
                        self._tts,
                        payload,
                        emotion=emotion,
                        on_speaking=self.speaking_changed.emit,
                        wait=True,
                    )

        threading.Thread(target=_seq_worker, daemon=True).start()

    def _speak(self, text: str, emotion: str = "neutral") -> None:
        cleaned = clean_for_tts(text)
        if cleaned:
            self._speak_segments(cleaned, emotion=emotion, cached=False)

    def speak_local(self, text: str, emotion: str = "neutral", cached: bool = True) -> None:
        cleaned = clean_for_tts(text)
        if cleaned:
            self._speak_segments(cleaned, emotion=emotion, cached=cached)

    def analyze_tg_full_history(self, chat_name: str, limit: int, task: str) -> None:
        self._queue.put(("tg_full_history", (chat_name, int(limit), task)))

    def clear_tts_cache(self) -> int:
        return self._tts_cache.clear_cache()

    def switch_memory_slot(self, slot: int) -> None:
        self._queue.put(("switch_slot", int(slot)))

    def clear_current_slot(self) -> None:
        self._queue.put(("clear_slot", None))

    def set_sc_player(self, player: str) -> None:
        self._queue.put(("set_sc_player", str(player)))

    def run_sys_cmd(self, cmd: str) -> None:
        self._queue.put(("run_sys_cmd", str(cmd)))

    # --- Команды диалога и фоновых задач (строгая последовательная очередь) ---

    def ask(self, text: str) -> None:
        self._change_user_queue(+1)
        self._queue.put(("ask", text))

    def ask_with_screen(self, text: str, image_path: str) -> None:
        self._change_user_queue(+1)
        self._queue.put(("ask_screen", (text, image_path)))

    def watch_screen(self, image_path: str, stream_mode: bool = False) -> None:
        self._queue.put(("watch_screen", (image_path, stream_mode)))

    def ping_notes(self) -> None:
        self._queue.put(("ping_notes", None))

    def open_tg_chat(self, chat_name: str) -> None:
        self._queue.put(("open_tg_chat", chat_name))

    def poll_tg_chat(self) -> None:
        self._queue.put(("poll_tg_chat", None))

    def poll_tg_unread(self) -> None:
        self._queue.put(("poll_tg_unread", None))

    def stop_tg_chat(self) -> None:
        self._queue.put(("stop_tg_chat", None))

    def reply_tg_chat(self, chat_name: str, messages: list[str]) -> None:
        self._queue.put(("reply_tg_chat", (chat_name, messages)))

    def reset_memory(self) -> None:
        self._queue.put(("reset", None))

    def open_telegram(self) -> None:
        self._queue.put(("open_tg", None))

    def open_soundcloud_chromium(self) -> None:
        self._queue.put(("open_sc", None))

    def send_tg_file(self, chat_name: str, file_path: Path) -> None:
        self._queue.put(("send_tg_file", (str(chat_name), Path(file_path))))

    # --- Настройки клиента ---

    def set_tg_enabled(self, enabled: bool) -> None:
        self._queue.put(("set_tg_enabled", enabled))

    def set_tg_auto(self, enabled: bool) -> None:
        self._queue.put(("set_tg_auto", enabled))

    def set_tg_prefix(self, enabled: bool) -> None:
        self._queue.put(("set_tg_prefix", enabled))

    def set_tg_prefix_text(self, text: str) -> None:
        self._queue.put(("set_tg_prefix_text", text))

    def set_tg_history_limit(self, limit: int) -> None:
        self._queue.put(("set_tg_history_limit", limit))

    def set_memory_enabled(self, enabled: bool) -> None:
        self._queue.put(("set_memory_enabled", enabled))

    def set_remind_every(self, every: int) -> None:
        self._queue.put(("set_remind_every", every))

    def set_yt_player(self, player: str) -> None:
        self._queue.put(("set_yt_player", player))

    def set_music_volume(self, volume: int) -> None:
        self._queue.put(("set_music_volume", volume))

    def set_yt_audio_only(self, audio_only: bool) -> None:
        self._queue.put(("set_yt_audio_only", audio_only))

    def set_yt_window_size(self, size: str) -> None:
        self._queue.put(("set_yt_window_size", size))

    def set_yt_cookies_browser(self, browser: str) -> None:
        self._queue.put(("set_yt_cookies_browser", browser))

    def set_show_browser(self, show: bool) -> None:
        self._pending_show_browser = show
        if self._client:
            self._client.cancel_current()
        self._queue.put(("set_show_browser", show))

    # --- Настройки голоса (мгновенно) ---

    def set_muted(self, muted: bool) -> None:
        self._tts.set_muted(muted)
        if muted:
            self._voice_api.stop()

    def set_voice_volume(self, volume: int) -> None:
        self._tts.set_volume(volume)

    def set_rvc_pitch(self, pitch: int) -> None:
        self._tts.set_rvc_pitch(pitch)

    def set_emotion_fx(self, enabled: bool) -> None:
        self._tts.set_emotion_fx(enabled)

    def set_voice_preset(self, preset_key: str) -> None:
        self._tts.set_preset(preset_key)
        self._speak("Приветик! Вот так звучит этот голос.")

    def get_voice_presets(self) -> list[tuple[str, str]]:
        return self._tts.get_presets()

    def stop_speaking(self) -> None:
        try:
            self._tts.stop()
        except Exception:
            pass
        try:
            self._voice_api.stop()
        except Exception:
            pass

    def arm_rasskazhem_egg(self) -> None:
        if self._quick_router is not None:
            self._quick_router.arm_rasskazhem_egg()

    def arm_startup_update(self) -> None:
        if self._quick_router is not None:
            self._quick_router.arm_startup_update()

    def cancel_current(self) -> None:
        if self._client:
            self._client.cancel_current()

    def stop_all_actions(self) -> None:
        """Мгновенно отменяет текущее действие, очищает очередь задач, останавливает озвучку и музыку."""
        self.stop_speaking()
        self.cancel_current()
        while True:
            try:
                cmd, _pl = self._queue.get_nowait()
                if cmd == "stop":
                    self._queue.put(("stop", None))
                    break
            except queue.Empty:
                break
        with self._queue_lock:
            self._user_tasks_queued = 0
        self.queue_size_changed.emit(0)
        if self._client and hasattr(self._client, "_sys"):
            try:
                self._client._sys.stop_music()
            except Exception:
                pass
        self._fsm.set_tg_chat_active(False)
        self._reset_state()
        self._emit_temp_status("")

    def stop(self) -> None:
        self._tts.stop()
        self._voice_api.stop()
        self._screen_event.set()
        if self._client:
            self._client.abort()
        self._queue.put(("stop", None))

    def _apply_pending_browser_toggle(self) -> None:
        if self._pending_show_browser is None or not self._client:
            return
        show = self._pending_show_browser
        self._pending_show_browser = None
        self._emit_temp_status("Переключаю браузер...")
        self._client.set_headless(not show)
        self.status_changed.emit("Браузер открыт." if show else "Браузер скрыт в фон.")

    def _check_chat_start_trigger(self) -> None:
        if not self._client:
            return
        if self._client.pending_chat_start:
            target, minutes = self._client.pending_chat_start
            self._client.pending_chat_start = None
            self.tg_chat_requested.emit(target, minutes or 0)
        if getattr(self._client, "pending_stop_tg", False):
            self._client.pending_stop_tg = False
            self._fsm.set_tg_chat_active(False)
            self.tg_chat_stop_requested.emit()
        if getattr(self._client, "pending_shutdown", False):
            self._client.pending_shutdown = False
            self.shutdown_requested.emit()
        if getattr(self._client, "pending_restart", None):
            note = str(self._client.pending_restart)
            self._client.pending_restart = None
            self.restart_requested.emit(note)
        if getattr(self._client, "pending_ui_action", None):
            act = str(self._client.pending_ui_action)
            self._client.pending_ui_action = None
            self.ui_action_requested.emit(act)

    def run(self) -> None:
        if os.environ.get("AURA_MOCK_MODE") == "1":
            self._client = MockDeepSeekClient(screen_capturer=self._request_screen_capture)
        else:
            self._client = DeepSeekClient(screen_capturer=self._request_screen_capture)
        self._quick_router = QuickCommandRouter(self._client._sys)
        self._client.set_interim_callback(self._on_interim_reply)
        self._client.set_setting_changed_callback(self._on_setting_changed)
        self._client.set_voice_synthesizer(lambda txt, emo: synthesize_voice_mp3(txt, emo, self._tts))
        self._client.set_status_lamp_callback(self._on_client_lamp)
        try:
            self._busy = True
            self._set_state(WorkerStateMachine.BUSY)
            self._emit_temp_status("Подключаюсь...")
            emotion, greeting = self._client.start()
            if self._client._aborted:
                return
            if greeting:
                self.reply_ready.emit(emotion, greeting)
                if getattr(self._client, "last_error_kind", None) == "deepseek":
                    self.error_action_requested.emit("deepseek", greeting)
                else:
                    self._speak(greeting, emotion)
            else:
                self._emit_temp_status("")
            self._busy = False
            self._reset_state()

            while True:
                if self._pending_show_browser is not None:
                    self._busy = True
                    self._set_state(WorkerStateMachine.BUSY)
                    try:
                        self._apply_pending_browser_toggle()
                    except Exception as e:
                        self.reply_ready.emit("angry", f"Сбой браузера: {e}")
                    finally:
                        self._busy = False
                        self._reset_state()

                cmd, payload = self._queue.get()
                if cmd in ("ask", "ask_screen"):
                    self._change_user_queue(-1)
                if cmd == "stop" or self._client._aborted:
                    break

                is_bg_poll = cmd in ("poll_tg_chat", "poll_tg_unread")
                self._busy = True
                self._client.clear_cancel()
                if not is_bg_poll:
                    self._set_state(WorkerStateMachine.BUSY)

                try:
                    if cmd == "set_show_browser":
                        self._apply_pending_browser_toggle()
                    elif cmd == "reset":
                        self._emit_temp_status("Открываю новый чат DeepSeek (память сохраняется)...")
                        emotion, reply = self._client.reset_memory(archive_facts=False)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "switch_slot" and isinstance(payload, int):
                        self._emit_temp_status(f"Переключаюсь на ячейку памяти #{payload}...")
                        emotion, reply = self._client.switch_memory_slot(payload)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "clear_slot":
                        self._emit_temp_status("Очищаю ячейку памяти и открываю новый чат...")
                        emotion, reply = self._client.reset_memory(archive_facts=True)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "set_sc_player" and isinstance(payload, str):
                        self._client.set_sc_player(payload)
                    elif cmd == "tg_full_history" and isinstance(payload, tuple):
                        chat_name, limit, task = payload
                        self._emit_temp_status(f"Читаю переписку «{chat_name}»...")
                        emotion, reply = self._client.analyze_tg_full_history(chat_name, limit=limit, user_task=task)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "run_sys_cmd" and isinstance(payload, str):
                        ok, msg = self._client._sys.execute(payload)
                        self.reply_ready.emit("wink" if ok else "sad", msg)
                    elif cmd == "ask" and isinstance(payload, str):
                        qr = self._quick_router.route(payload) if self._quick_router else None
                        if qr and qr.handled:
                            log_quick(f"User: {payload} -> [{qr.emotion.upper()}] {qr.reply}")
                            if qr.ui_action:
                                self.ui_action_requested.emit(qr.ui_action)
                            self.reply_ready.emit(qr.emotion, qr.reply)
                            self.speak_local(qr.reply, qr.emotion, cached=qr.use_tts_cache)
                        else:
                            actual_prompt = qr.llm_prompt if (qr and qr.llm_prompt) else payload
                            self._emit_temp_status("Печатает...")
                            emotion, reply = self._client.send_message(actual_prompt)
                            if reply and not self._client._aborted:
                                self.reply_ready.emit(emotion, reply)
                                if getattr(self._client, "last_error_kind", None) == "deepseek":
                                    self.error_action_requested.emit("deepseek", reply)
                                else:
                                    self._speak(reply, emotion)
                                self._check_chat_start_trigger()
                    elif cmd == "ask_screen" and isinstance(payload, tuple):
                        text, img_path = payload
                        self._emit_temp_status("Смотрит экран...")
                        emotion, reply = self._client.send_message(text, image_path=img_path)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            if getattr(self._client, "last_error_kind", None) == "deepseek":
                                self.error_action_requested.emit("deepseek", reply)
                            else:
                                self._speak(reply, emotion)
                            self._check_chat_start_trigger()
                    elif cmd == "watch_screen" and isinstance(payload, tuple):
                        img_path, stream_mode = payload
                        emotion, reply = self._client.comment_screen(img_path, stream_mode=stream_mode)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "ping_notes":
                        emotion, reply = self._client.ping_notes()
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                            self._speak(reply, emotion)
                    elif cmd == "open_tg_chat" and isinstance(payload, str):
                        self._fsm.set_tg_chat_active(True)
                        ok, msg, history, last_is_in = self._client.open_tg_chat_mode(payload)
                        if not ok:
                            self._fsm.set_tg_chat_active(False)
                            self.reply_ready.emit("sad", msg)
                        else:
                            if last_is_in:
                                self._emit_temp_status(msg)
                            else:
                                self.status_changed.emit(msg)
                            if last_is_in and not self._client._aborted:
                                emotion, reply = self._client.reply_in_tg_chat(
                                    payload, history_override=history
                                )
                                if reply and not self._client._aborted:
                                    self.reply_ready.emit(emotion, reply)
                                self._check_chat_start_trigger()
                    elif cmd == "poll_tg_chat":
                        new_msgs = self._client.poll_tg_messages()
                        if new_msgs:
                            self.tg_messages_polled.emit(new_msgs)
                    elif cmd == "poll_tg_unread":
                        unread = self._client.poll_tg_unread()
                        if unread:
                            self.tg_unread_polled.emit(unread)
                    elif cmd == "stop_tg_chat":
                        self._fsm.set_tg_chat_active(False)
                        self._client.stop_tg_chat_mode()
                    elif cmd == "reply_tg_chat" and isinstance(payload, tuple):
                        chat_name, msgs = payload
                        emotion, reply = self._client.reply_in_tg_chat(chat_name, msgs)
                        if reply and not self._client._aborted:
                            self.reply_ready.emit(emotion, reply)
                        self._check_chat_start_trigger()
                    elif cmd == "open_tg":
                        self._client.open_telegram()
                        self.status_changed.emit("Открыла Telegram Web в браузере.")
                    elif cmd == "open_sc":
                        ok_sc, msg_sc = self._client.open_soundcloud()
                        self.status_changed.emit(msg_sc if ok_sc else f"SoundCloud: {msg_sc}")
                    elif cmd == "send_tg_file" and isinstance(payload, tuple):
                        chat_t, fpath_t = payload
                        if self._client and self._client._ensure_browser_for_tg() and self._client._tg:
                            ok_f, msg_f = self._client._tg.send_file(fpath_t, chat_name=chat_t or None)
                            log_tg(f"Screen: {msg_f}")
                            self.reply_ready.emit("happy" if ok_f else "sad", msg_f)
                        else:
                            self.reply_ready.emit("sad", "Telegram Web не готов к отправке скриншота.")
                    elif cmd == "set_tg_enabled":
                        self._client.set_tg_enabled(bool(payload))
                    elif cmd == "set_tg_auto":
                        self._client.set_tg_auto(bool(payload))
                    elif cmd == "set_tg_prefix":
                        self._client.set_tg_prefix(bool(payload))
                    elif cmd == "set_tg_prefix_text":
                        self._client.set_tg_prefix_text(str(payload))
                    elif cmd == "set_tg_history_limit":
                        self._client.set_tg_history_limit(int(payload))
                    elif cmd == "set_memory_enabled":
                        self._client.set_memory_enabled(bool(payload))
                    elif cmd == "set_remind_every":
                        self._client.set_remind_every(int(payload))
                    elif cmd == "set_yt_player":
                        self._client.set_yt_player(str(payload))
                    elif cmd == "set_music_volume":
                        self._client.set_music_volume(int(payload))
                    elif cmd == "set_yt_audio_only":
                        self._client.set_yt_audio_only(bool(payload))
                    elif cmd == "set_yt_window_size":
                        self._client.set_yt_window_size(str(payload))
                    elif cmd == "set_yt_cookies_browser":
                        self._client.set_yt_cookies_browser(str(payload))
                except Exception as e:
                    traceback.print_exc()
                    if not self._client._aborted:
                        if cmd == "poll_tg_chat":
                            log_warn("TG Poll", f"Ошибка: {e}")
                        else:
                            err_msg = f"Сбой: {e}"
                            self.reply_ready.emit("angry", err_msg)
                            self.error_action_requested.emit("general", err_msg)
                finally:
                    self._busy = False
                    if not is_bg_poll:
                        # Гарантированный возврат автомата состояний + снятие «застывшего» временного статуса
                        self._reset_state()
                        self._emit_temp_status("")
        except Exception as e:
            traceback.print_exc()
            log_error("BrainWorker", f"Критическая ошибка потока: {e}")
            if not (self._client and self._client._aborted):
                err_msg = f"Ошибка: {e}"
                self.reply_ready.emit("angry", err_msg)
                self.error_action_requested.emit("general", err_msg)
        finally:
            self._busy = False
            self._reset_state()
            try:
                if self._client:
                    self._client.close()
            except Exception:
                pass
