"""[Модуль] Внешний LLM API / Локальная LLM (Ollama, LM Studio), отдельная Vision-модель для фото/скриншотов
и конвейер озвучки по API (VOXRA / OpenAI TTS):
- Поддерживает разделение на дешёвую текстовую модель и отдельную Vision-модель для скриншотов/фото.
- В историю диалога (history) сохраняется только текстовый запрос и текстовый ответ (без base64-картинки).
- CustomVoiceApiEngine: разбиение длинных ответов на предложения с фоновой предзагрузкой (prefetch),
  мгновенным встраиванием локальных звуков реакций (0 мс) и передачей поля "emotion" в JSON-запрос."""

import base64
from dataclasses import dataclass
import json
import mimetypes
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Callable
import urllib.error
import urllib.request

from config import (
    get_slot_file,
    CUSTOM_LLM_API_KEY,
    CUSTOM_LLM_API_URL,
    CUSTOM_LLM_MODEL,
    CUSTOM_VOICE_API_KEY,
    CUSTOM_VOICE_API_URL,
)
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

_RE_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
_RE_ABBREV_END = re.compile(
    r"(?:^|[\s(])(?:т\.д|т\.п|т\.е|т\.к|и т\.д|и т\.п|г|ул|д|кв|стр|рис|см|др|пр|млн|тыс|руб|коп)\.$",
    re.IGNORECASE,
)
_RE_CLAUSE_SPLIT = re.compile(r"(?<=[,;:\—–-])\s+")


@dataclass
class CustomApiConfig:
    local_llm_url: str = "http://localhost:11434/v1"
    local_llm_model: str = "llama3.2"
    llm_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    # Быстрый выбор из 3 API-моделей по ПКМ
    llm_rmb_switcher: bool = False
    llm_model_slot_1: str = ""
    llm_model_slot_2: str = ""
    llm_model_slot_3: str = ""
    llm_active_slot: int = 1
    llm_always_start_slot_1: bool = True
    # Отдельная Vision-модель для скриншотов и прикреплённых изображений
    vision_enabled: bool = False
    vision_url: str = ""
    vision_model: str = ""
    vision_api_key: str = ""
    # Голос по API / VOXRA
    voice_mode: str = "local"  # "local" | "voxra" | "api"
    voice_url: str = "http://127.0.0.1:8080/v1/audio/speech"
    voice_api_key: str = ""
    voice_model: str = "aura-studio-v1"
    voice_name: str = "nova"


def load_custom_api_config() -> CustomApiConfig:
    s = load_settings()
    raw_vm = str(s.get("voice_engine_mode", "local") or "local").strip().lower()
    if raw_vm not in ("local", "voxra", "api"):
        raw_vm = "local"
    return CustomApiConfig(
        local_llm_url=str(s.get("local_llm_url", "http://localhost:11434/v1") or "http://localhost:11434/v1").strip(),
        local_llm_model=str(s.get("local_llm_model", "llama3.2") or "llama3.2").strip(),
        llm_url=str(s.get("custom_llm_url", CUSTOM_LLM_API_URL or "https://api.openai.com/v1") or "https://api.openai.com/v1").strip(),
        llm_model=str(s.get("custom_llm_model", CUSTOM_LLM_MODEL or "gpt-4o-mini") or "gpt-4o-mini").strip(),
        llm_api_key=str(s.get("custom_llm_api_key", CUSTOM_LLM_API_KEY) or "").strip(),
        llm_rmb_switcher=bool(s.get("custom_llm_rmb_switcher", False)),
        llm_model_slot_1=str(s.get("custom_llm_slot_1", "") or "").strip(),
        llm_model_slot_2=str(s.get("custom_llm_slot_2", "") or "").strip(),
        llm_model_slot_3=str(s.get("custom_llm_slot_3", "") or "").strip(),
        llm_active_slot=max(1, min(3, int(s.get("custom_llm_active_slot", 1) or 1))),
        llm_always_start_slot_1=bool(s.get("custom_llm_always_start_slot_1", True)),
        vision_enabled=bool(s.get("vision_model_enabled", False)),
        vision_url=str(s.get("vision_llm_url", "") or "").strip(),
        vision_model=str(s.get("vision_llm_model", "") or "").strip(),
        vision_api_key=str(s.get("vision_llm_api_key", "") or "").strip(),
        voice_mode=raw_vm,
        voice_url=str(s.get("custom_voice_url", CUSTOM_VOICE_API_URL or "http://127.0.0.1:8080/v1/audio/speech") or "").strip(),
        voice_api_key=str(s.get("custom_voice_api_key", CUSTOM_VOICE_API_KEY) or "").strip(),
        voice_model=str(s.get("custom_voice_model", "aura-studio-v1") or "aura-studio-v1").strip(),
        voice_name=str(s.get("custom_voice_name", "nova") or "nova").strip(),
    )


def save_custom_api_config(cfg: CustomApiConfig) -> None:
    vm = cfg.voice_mode.strip().lower()
    if vm not in ("local", "voxra", "api"):
        vm = "local"
    update_settings(
        local_llm_url=cfg.local_llm_url.strip(),
        local_llm_model=cfg.local_llm_model.strip(),
        custom_llm_url=cfg.llm_url.strip(),
        custom_llm_model=cfg.llm_model.strip(),
        custom_llm_api_key=cfg.llm_api_key.strip(),
        custom_llm_rmb_switcher=bool(cfg.llm_rmb_switcher),
        custom_llm_slot_1=cfg.llm_model_slot_1.strip(),
        custom_llm_slot_2=cfg.llm_model_slot_2.strip(),
        custom_llm_slot_3=cfg.llm_model_slot_3.strip(),
        custom_llm_active_slot=max(1, min(3, int(cfg.llm_active_slot))),
        custom_llm_always_start_slot_1=bool(cfg.llm_always_start_slot_1),
        vision_model_enabled=bool(cfg.vision_enabled),
        vision_llm_url=cfg.vision_url.strip(),
        vision_llm_model=cfg.vision_model.strip(),
        vision_llm_api_key=cfg.vision_api_key.strip(),
        voice_engine_mode=vm,
        custom_voice_url=cfg.voice_url.strip(),
        custom_voice_api_key=cfg.voice_api_key.strip(),
        custom_voice_model=cfg.voice_model.strip() or "tts-1",
        custom_voice_name=cfg.voice_name.strip() or "nova",
    )




def get_api_model_slots() -> list[tuple[int, str]]:
    """Возвращает настроенные API-модели [(slot_num, model_name)] для меню ПКМ (1..3)."""
    cfg = load_custom_api_config()
    s1 = cfg.llm_model_slot_1 or cfg.llm_model
    raw = [(1, s1), (2, cfg.llm_model_slot_2), (3, cfg.llm_model_slot_3)]
    return [(num, name.strip()) for num, name in raw if name and name.strip()]


def set_active_api_model_slot(slot: int) -> str:
    """Переключает активную API-модель на выбранный слот (1..3) без перезапуска."""
    cfg = load_custom_api_config()
    target = max(1, min(3, int(slot)))
    slot_map = {
        1: cfg.llm_model_slot_1 or cfg.llm_model,
        2: cfg.llm_model_slot_2,
        3: cfg.llm_model_slot_3,
    }
    chosen = (slot_map.get(target) or "").strip()
    if not chosen:
        return ""
    update_settings(custom_llm_active_slot=target, custom_llm_model=chosen)
    print(f"[API LLM] Активная модель переключена (слот #{target}): {chosen}")
    return chosen


def apply_startup_api_model_slot() -> str:
    """При запуске приложения: если включено «всегда слот 1», активирует модель из слота 1."""
    cfg = load_custom_api_config()
    if not cfg.llm_rmb_switcher:
        return cfg.llm_model
    if cfg.llm_always_start_slot_1:
        s1 = (cfg.llm_model_slot_1 or cfg.llm_model).strip()
        if s1:
            update_settings(custom_llm_active_slot=1, custom_llm_model=s1)
            return s1
    return cfg.llm_model


def split_into_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Разбивает текст на удобные для быстрой API-озвучки предложения."""
    clean = re.sub(r"[ \t]+", " ", (text or "").strip())
    if not clean:
        return []

    raw_parts = [p.strip() for p in _RE_SENTENCE_SPLIT.split(clean) if p.strip()]
    if not raw_parts:
        return [clean]

    merged: list[str] = []
    for part in raw_parts:
        if merged and _RE_ABBREV_END.search(merged[-1]):
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)

    bounded: list[str] = []
    for sent in merged:
        if len(sent) <= max_chars:
            bounded.append(sent)
            continue
        clauses = [c.strip() for c in _RE_CLAUSE_SPLIT.split(sent) if c.strip()]
        buf = ""
        for cl in clauses:
            if not buf:
                buf = cl
            elif len(buf) + 1 + len(cl) <= max_chars:
                buf = f"{buf} {cl}"
            else:
                bounded.append(buf)
                buf = cl
        if buf:
            bounded.append(buf)

    result: list[str] = []
    for item in bounded:
        if result and len(item) < 14 and len(result[-1]) + 1 + len(item) <= max_chars:
            result[-1] = f"{result[-1]} {item}"
        else:
            result.append(item)
    return result


class OpenAICompatibleLLMClient:
    """Клиент для локальной LLM (Ollama / LM Studio) и внешних OpenAI-совместимых API
    с поддержкой отдельной Vision-модели для скриншотов/фото (общая история и характер, без base64 в history)."""

    def __init__(self, mode: str = "api_llm"):
        self.mode = mode if mode in ("local_llm", "api_llm") else "api_llm"
        self._system_prompt = ""
        self._history: list[dict] = []

    @staticmethod
    def _history_file(slot: int | None = None) -> Path:
        return get_slot_file("api_history.json", slot=slot)

    def save_slot_history(self, slot: int | None = None) -> None:
        try:
            fp = self._history_file(slot)
            fp.parent.mkdir(parents=True, exist_ok=True)
            tmp = fp.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._history[-30:], ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(fp)
        except Exception as e:
            print(f"[API LLM] Не удалось сохранить api_history.json: {e}")

    def load_slot_history(self, system_prompt: str = "", slot: int | None = None) -> bool:
        """Загружает сохранённую историю текущей ячейки. Возвращает True, если в ячейке уже есть прошлые реплики."""
        if system_prompt:
            self._system_prompt = system_prompt
        self._history = []
        fp = self._history_file(slot)
        if fp.is_file():
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    self._history = [
                        {"role": str(m["role"]), "content": str(m["content"])}
                        for m in raw[-30:]
                        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content")
                    ]
            except Exception as e:
                print(f"[API LLM] Не удалось прочитать api_history.json: {e}")
        return len(self._history) > 0

    def get_last_user_message(self) -> str:
        for m in reversed(self._history):
            if m.get("role") == "user":
                txt = str(m.get("content") or "").strip()
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[")]
                return (lines[-1] if lines else txt)[:200]
        return ""

    def reset_history(self, system_prompt: str = "", clear_file: bool = False) -> None:
        self._system_prompt = system_prompt or ""
        self._history = []
        if clear_file:
            try:
                self._history_file().unlink(missing_ok=True)
            except Exception:
                pass

    def note_last_action(self, action_note: str) -> None:
        """Дописывает итог выполненных действий (SYS_CMD, TG_SEND и т.п.) к последнему ответу в history,
        чтобы модель всегда помнила, что именно она сделала."""
        clean = (action_note or "").strip()
        if not clean or not self._history:
            return
        if self._history[-1].get("role") == "assistant":
            prev = str(self._history[-1].get("content") or "")
            if clean not in prev:
                self._history[-1]["content"] = f"{prev}\n[Выполнено: {clean[:350]}]"
                self.save_slot_history()

    def apply_second_brain_summary(self, summary: str) -> None:
        """Заменяет длинную историю компактной выжимкой Второго мозга и сохраняет в api_history.json."""
        clean = (summary or "").strip()
        if not clean:
            self._history = self._history[-10:]
        else:
            self._history = [
                {
                    "role": "user",
                    "content": f"[СИСТЕМА — Выжимка прошлого диалога от Второго мозга]:\n{clean}",
                },
                {
                    "role": "assistant",
                    "content": "[HAPPY] Всё запомнила и держу в голове, продолжаем! ♡",
                },
            ]
        self.save_slot_history()

    def complete_stateless(self, prompt: str, timeout: float = 90.0) -> str:
        """Одиночный запрос к LLM без изменения self._history (для Второго мозга и фоновых анализов)."""
        url, model, headers, tag = self._endpoint_and_headers(for_vision=False)
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.35,
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            choices = data.get("choices") or []
            if choices:
                return str((choices[0].get("message") or {}).get("content") or "").strip()
        except Exception as e:
            print(f"[API LLM/{tag}] Ошибка stateless-запроса: {e}")
        return ""

    def _endpoint_and_headers(self, for_vision: bool = False) -> tuple[str, str, dict[str, str], str]:
        """Возвращает (url, model, headers, engine_tag)."""
        cfg = load_custom_api_config()
        if for_vision and cfg.vision_enabled and (cfg.vision_model or cfg.vision_url):
            base = (cfg.vision_url or cfg.llm_url or cfg.local_llm_url or "https://api.openai.com/v1").rstrip("/")
            model = cfg.vision_model or cfg.llm_model or "gpt-4o-mini"
            api_key = cfg.vision_api_key or cfg.llm_api_key
            tag = f"vision:{model}"
        elif self.mode == "local_llm":
            base = (cfg.local_llm_url or "http://localhost:11434/v1").rstrip("/")
            model = cfg.local_llm_model or "llama3.2"
            api_key = ""
            tag = f"local:{model}"
        else:
            base = (cfg.llm_url or "https://api.openai.com/v1").rstrip("/")
            model = cfg.llm_model or "gpt-4o-mini"
            api_key = cfg.llm_api_key
            tag = f"api:{model}"

        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return url, model, headers, tag

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        image_path: str | None = None,
        timeout: float = 90.0,
    ) -> str:
        if system_prompt:
            self._system_prompt = system_prompt

        has_image = bool(image_path and Path(image_path).is_file())
        url, model, headers, tag = self._endpoint_and_headers(for_vision=has_image)

        if has_image and image_path:
            mime, _ = mimetypes.guess_type(image_path)
            mime = mime or "image/jpeg"
            b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
            user_content: object = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ]
            print(f"[API LLM] Маршрут изображения -> {tag} ({url})")
        else:
            user_content = prompt

        messages: list[dict] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        messages.extend(self._history[-24:])
        messages.append({"role": "user", "content": user_content})

        body = json.dumps(
            {
                "model": model,
                "messages": messages,
                "temperature": 0.75,
            }
        ).encode("utf-8")

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            choices = data.get("choices") or []
            reply = ""
            usage = data.get("usage") or {}
            if usage:
                print(f"[API LLM/{tag}] usage: prompt={usage.get('prompt_tokens')}, completion={usage.get('completion_tokens')}, total={usage.get('total_tokens')}")
            if choices:
                msg = choices[0].get("message") or {}
                reply = str(msg.get("content") or "").strip()
            if reply:
                # Сохраняем в общую историю ТОЛЬКО текст (без base64 картинки!),
                # чтобы следующая реплика дешёвой текстовой модели знала контекст без раздувания токенов.
                hist_user = f"[Изображение/скриншот] {prompt}" if has_image else prompt
                self._history.append({"role": "user", "content": hist_user})
                self._history.append({"role": "assistant", "content": reply})
                if len(self._history) > 30:
                    self._history = self._history[-30:]
                self.save_slot_history()
                return reply
            return "[SAD] API вернул пустой ответ."
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            print(f"[API LLM/{tag}] HTTP {e.code}: {err_body}")
            low_err = err_body.lower()
            is_vision_err = has_image and (
                e.code in (400, 404, 422)
                or any(k in low_err for k in ("vision", "image", "multimodal", "content must be a string", "unsupported", "invalid_request"))
            )
            if is_vision_err:
                return (
                    f"[SAD] Ошибка модели: текущая модель ({model}) не умеет смотреть скриншоты и фото. "
                    "Включи «Отдельную Vision-модель» в Настройки → Модули (например gemini-2.5-flash или gpt-4o-mini) "
                    "или отключи кнопки скриншота («глазик») в Настройки → Экран и Интерфейс."
                )
            return f"[SAD] Ошибка LLM API ({tag}, HTTP {e.code}). Проверь ключ, URL и модель в Настройках."
        except Exception as e:
            print(f"[API LLM/{tag}] Ошибка запроса к {url}: {e}")
            return f"[SAD] Не удалось подключиться к LLM API ({tag}): {e}"


class CustomVoiceApiEngine:
    """Конвейер озвучки через OpenAI-совместимый TTS API (VOXRA / OpenAI / локальный сервер)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._gen_id = 0
        self._stop_event = threading.Event()
        self._active_proc: subprocess.Popen | None = None

    def is_configured(self) -> bool:
        cfg = load_custom_api_config()
        return bool(cfg.voice_url.strip())

    def stop(self) -> None:
        """Мгновенно останавливает текущую озвучку и отменяет фоновую предзагрузку."""
        with self._lock:
            self._gen_id += 1
            self._stop_event.set()
            proc = self._active_proc
            self._active_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.35)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _begin_session(self) -> tuple[int, threading.Event]:
        self.stop()
        with self._lock:
            self._gen_id += 1
            self._stop_event = threading.Event()
            return self._gen_id, self._stop_event

    def _is_cancelled(self, gen_id: int, stop_ev: threading.Event) -> bool:
        return stop_ev.is_set() or (gen_id != self._gen_id)

    def synthesize_to_file(
        self,
        text: str,
        emotion: str = "neutral",
        timeout: float = 45.0,
    ) -> Path | None:
        clean = (text or "").strip()
        if not clean:
            return None
        cfg = load_custom_api_config()
        url = cfg.voice_url.strip()
        if not url:
            return None

        headers = {"Content-Type": "application/json"}
        if cfg.voice_api_key:
            headers["Authorization"] = f"Bearer {cfg.voice_api_key}"

        payload = {
            "model": cfg.voice_model or "aura-studio-v1",
            "voice": cfg.voice_name or "nova",
            "input": clean,
            "emotion": (emotion or "neutral").strip().lower(),
            "response_format": "mp3",
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                audio_bytes = resp.read()
                ctype = str(resp.headers.get("Content-Type", "")).lower()
            if not audio_bytes:
                return None

            if audio_bytes[:4] == b"RIFF" or "wav" in ctype:
                suffix = ".wav"
            elif audio_bytes[:4] == b"OggS" or "ogg" in ctype:
                suffix = ".ogg"
            else:
                suffix = ".mp3"

            fd, tmp_name = tempfile.mkstemp(prefix="aura_api_tts_", suffix=suffix)
            tmp_path = Path(tmp_name)
            with open(fd, "wb") as f:
                f.write(audio_bytes)
            return tmp_path
        except Exception as e:
            print(f"[VoiceAPI] Ошибка синтеза ({url}): {e}")
            return None

    def _play_temp_file(self, path: Path, volume: int, gen_id: int, stop_ev: threading.Event) -> None:
        vol = max(0, min(100, int(volume)))
        ffplay = shutil.which("ffplay")
        mpv = shutil.which("mpv")
        cmd: list[str] | None = None
        if ffplay:
            cmd = [
                ffplay,
                "-nodisp",
                "-autoexit",
                "-loglevel",
                "quiet",
                "-volume",
                str(vol),
                str(path),
            ]
        elif mpv:
            cmd = [
                mpv,
                "--no-video",
                "--really-quiet",
                f"--volume={vol}",
                str(path),
            ]

        try:
            if not cmd or self._is_cancelled(gen_id, stop_ev):
                return
            kwargs: dict = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if IS_WINDOWS:
                kwargs["creationflags"] = _CREATE_NO_WINDOW
            proc = subprocess.Popen(cmd, **kwargs)
            with self._lock:
                if self._is_cancelled(gen_id, stop_ev):
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    return
                self._active_proc = proc

            while proc.poll() is None:
                if self._is_cancelled(gen_id, stop_ev):
                    try:
                        proc.terminate()
                        proc.wait(timeout=0.35)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    break
                stop_ev.wait(0.04)
        except Exception as e:
            print(f"[VoiceAPI] Ошибка воспроизведения: {e}")
        finally:
            with self._lock:
                if self._active_proc is not None and self._active_proc.poll() is not None:
                    self._active_proc = None
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass

    def speak_pipeline(
        self,
        segments: list[tuple[str, str]],
        volume: int = 100,
        on_speaking: Callable[[bool], None] | None = None,
        emotion: str = "neutral",
        play_reaction_fn: Callable[..., bool] | None = None,
    ) -> None:
        plan: list[tuple[str, str]] = []
        for seg_type, payload in segments:
            if seg_type == "sound":
                plan.append(("sound", payload))
            else:
                for sent in split_into_sentences(payload):
                    plan.append(("text", sent))

        if not plan:
            return

        gen_id, stop_ev = self._begin_session()
        ready_q: queue.Queue[tuple[str, object] | None] = queue.Queue(maxsize=2)

        def _producer() -> None:
            try:
                for kind, payload in plan:
                    if self._is_cancelled(gen_id, stop_ev):
                        break
                    if kind == "sound":
                        ready_q.put(("sound", payload))
                    else:
                        audio_path = self.synthesize_to_file(payload, emotion=emotion)
                        if self._is_cancelled(gen_id, stop_ev):
                            if audio_path:
                                audio_path.unlink(missing_ok=True)
                            break
                        if audio_path:
                            ready_q.put(("audio", audio_path))
            finally:
                ready_q.put(None)

        prod_thread = threading.Thread(target=_producer, daemon=True)
        prod_thread.start()

        speaking_started = False
        try:
            while True:
                item = ready_q.get()
                if item is None:
                    break
                kind, obj = item
                if self._is_cancelled(gen_id, stop_ev):
                    if kind == "audio" and isinstance(obj, Path):
                        obj.unlink(missing_ok=True)
                    continue

                if not speaking_started and on_speaking is not None:
                    speaking_started = True
                    try:
                        on_speaking(True)
                    except Exception:
                        pass

                if kind == "sound" and play_reaction_fn is not None:
                    try:
                        play_reaction_fn(str(obj), volume=volume, stop_event=stop_ev)
                    except TypeError:
                        play_reaction_fn(str(obj), volume=volume)
                elif kind == "audio" and isinstance(obj, Path):
                    self._play_temp_file(obj, volume=volume, gen_id=gen_id, stop_ev=stop_ev)
        finally:
            while not ready_q.empty():
                try:
                    rem = ready_q.get_nowait()
                    if rem and rem[0] == "audio" and isinstance(rem[1], Path):
                        rem[1].unlink(missing_ok=True)
                except Exception:
                    break
            if speaking_started and on_speaking is not None:
                try:
                    on_speaking(False)
                except Exception:
                    pass

    def speak(
        self,
        text: str,
        volume: int = 100,
        on_speaking: Callable[[bool], None] | None = None,
        emotion: str = "neutral",
    ) -> None:
        self.speak_pipeline(
            [("text", text)],
            volume=volume,
            on_speaking=on_speaking,
            emotion=emotion,
        )
