"""[Базовые модули] Рабочие клиенты для Локальной LLM (Ollama / LM Studio), LLM по API и Голоса по API."""

import base64
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from config import (
    CUSTOM_LLM_API_KEY,
    CUSTOM_LLM_API_URL,
    CUSTOM_LLM_MODEL,
    CUSTOM_VOICE_API_KEY,
    CUSTOM_VOICE_API_URL,
)
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "api_llm",
    "title": "LLM по API (OpenAI-совместимый)",
    "description": "Подключение любого OpenAI-совместимого API (OpenAI, OpenRouter, Groq, DeepSeek API и др.).",
    "category": "base",
    "default_enabled": False,
    "is_stub": False,
    "guide_title": "LLM по API и Локальная LLM",
    "guide_body": (
        "Ты можешь выбрать ядро ИИ в Настройки → Модули:\n"
        "• DeepSeek Web — бесплатный веб-клиент через Chromium.\n"
        "• Локальная LLM — подключение к Ollama (http://localhost:11434/v1) или LM Studio (http://localhost:1234/v1) без интернета.\n"
        "• LLM по API — любой OpenAI-совместимый сервер (укажи URL, API-ключ и модель)."
    ),
}

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


@dataclass
class CustomApiConfig:
    llm_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    local_llm_url: str = "http://localhost:11434/v1"
    local_llm_model: str = "llama3.2"
    voice_mode: str = "local"     # "local" | "api"
    voice_url: str = ""
    voice_api_key: str = ""
    voice_model: str = "tts-1"
    voice_name: str = "nova"


def load_custom_api_config() -> CustomApiConfig:
    s = load_settings()
    return CustomApiConfig(
        llm_url=str(s.get("custom_llm_api_url", CUSTOM_LLM_API_URL) or "https://api.openai.com/v1").strip(),
        llm_api_key=str(s.get("custom_llm_api_key", CUSTOM_LLM_API_KEY) or "").strip(),
        llm_model=str(s.get("custom_llm_model", CUSTOM_LLM_MODEL) or "gpt-4o-mini").strip(),
        local_llm_url=str(s.get("local_llm_url", "http://localhost:11434/v1") or "http://localhost:11434/v1").strip(),
        local_llm_model=str(s.get("local_llm_model", "llama3.2") or "llama3.2").strip(),
        voice_mode=str(s.get("voice_engine_mode", "local") or "local").strip().lower(),
        voice_url=str(s.get("custom_voice_api_url", CUSTOM_VOICE_API_URL) or "https://api.openai.com/v1/audio/speech").strip(),
        voice_api_key=str(s.get("custom_voice_api_key", CUSTOM_VOICE_API_KEY) or "").strip(),
        voice_model=str(s.get("custom_voice_model", "tts-1") or "tts-1").strip(),
        voice_name=str(s.get("custom_voice_name", "nova") or "nova").strip(),
    )


def save_custom_api_config(cfg: CustomApiConfig) -> None:
    update_settings(
        custom_llm_api_url=cfg.llm_url.strip(),
        custom_llm_api_key=cfg.llm_api_key.strip(),
        custom_llm_model=cfg.llm_model.strip(),
        local_llm_url=cfg.local_llm_url.strip(),
        local_llm_model=cfg.local_llm_model.strip(),
        voice_engine_mode=cfg.voice_mode.strip().lower(),
        custom_voice_api_url=cfg.voice_url.strip(),
        custom_voice_api_key=cfg.voice_api_key.strip(),
        custom_voice_model=cfg.voice_model.strip(),
        custom_voice_name=cfg.voice_name.strip(),
    )


def _normalize_chat_endpoint(base_url: str) -> str:
    clean = (base_url or "").strip().rstrip("/")
    if not clean:
        return ""
    if clean.endswith("/chat/completions"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


class OpenAICompatibleLLMClient:
    """Рабочий клиент для Локальной LLM (Ollama / LM Studio) и облачных OpenAI-совместимых API."""

    is_stub = False

    def __init__(self, mode: str = "api_llm"):
        self.mode = mode  # "local_llm" | "api_llm"
        self.cfg = load_custom_api_config()
        self._history: list[dict] = []
        self._system_prompt: str = ""

    def reload_config(self) -> None:
        self.cfg = load_custom_api_config()

    def reset_history(self, system_prompt: str = "") -> None:
        self._history.clear()
        if system_prompt:
            self._system_prompt = system_prompt

    def _endpoint_and_auth(self) -> tuple[str, str, str]:
        self.reload_config()
        if self.mode == "local_llm":
            url = _normalize_chat_endpoint(self.cfg.local_llm_url)
            model = self.cfg.local_llm_model or "llama3.2"
            key = "ollama"
        else:
            url = _normalize_chat_endpoint(self.cfg.llm_url)
            model = self.cfg.llm_model or "gpt-4o-mini"
            key = self.cfg.llm_api_key
        return url, key, model

    def is_configured(self) -> bool:
        url, key, model = self._endpoint_and_auth()
        if self.mode == "local_llm":
            return bool(url and model)
        return bool(url and key and model)

    def complete(self, user_prompt: str, system_prompt: str = "", image_path: str | None = None, timeout: float = 60.0) -> str:
        """Отправляет запрос в OpenAI-совместимый /chat/completions и возвращает сырой ответ модели."""
        url, api_key, model = self._endpoint_and_auth()
        if not url:
            return "[SAD] Не указан URL сервера LLM в Настройки → Модули."
        if self.mode == "api_llm" and not api_key:
            return "[SAD] Не указан API-ключ LLM в Настройки → Модули."

        if system_prompt:
            self._system_prompt = system_prompt

        messages: list[dict] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        messages.extend(self._history[-24:])

        if image_path and Path(image_path).is_file():
            try:
                b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
                user_content = [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ]
            except Exception:
                user_content = user_prompt
        else:
            user_content = user_prompt

        messages.append({"role": "user", "content": user_content})

        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.75,
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AURA/5.7",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices:
                return "[SAD] Сервер LLM вернул пустой ответ."
            reply_text = str((choices[0].get("message") or {}).get("content", "")).strip()
            if reply_text:
                self._history.append({"role": "user", "content": user_prompt[:2000]})
                self._history.append({"role": "assistant", "content": reply_text[:2000]})
                if len(self._history) > 40:
                    self._history = self._history[-40:]
            return reply_text or "[NEUTRAL] ..."
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:240]
            except Exception:
                pass
            print(f"[LLM API] HTTP {e.code}: {err_body}")
            return f"[SAD] Ошибка LLM API (HTTP {e.code}). Проверь URL, ключ и название модели в настройках."
        except Exception as e:
            print(f"[LLM API] Ошибка запроса ({url}): {e}")
            if self.mode == "local_llm":
                return f"[SAD] Не удалось подключиться к локальной LLM ({url}). Проверь, запущены ли Ollama или LM Studio."
            return f"[SAD] Ошибка подключения к LLM API: {e}"


# Совместимость со старым именем класса
CustomApiLLMClient = OpenAICompatibleLLMClient


class CustomVoiceApiEngine:
    """Рабочий движок для синтеза речи через OpenAI-совместимый TTS API (/v1/audio/speech)."""

    is_stub = False

    def __init__(self):
        self.cfg = load_custom_api_config()

    def reload_config(self) -> None:
        self.cfg = load_custom_api_config()

    def is_configured(self) -> bool:
        self.reload_config()
        return bool(self.cfg.voice_url and self.cfg.voice_api_key)

    def synthesize(self, text: str) -> bytes | None:
        self.reload_config()
        if not self.cfg.voice_url or not text.strip():
            return None

        payload = {
            "model": self.cfg.voice_model or "tts-1",
            "voice": self.cfg.voice_name or "nova",
            "input": text.strip(),
            "response_format": "mp3",
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AURA-Voice/5.7",
        }
        if self.cfg.voice_api_key:
            headers["Authorization"] = f"Bearer {self.cfg.voice_api_key}"

        req = urllib.request.Request(
            self.cfg.voice_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25.0) as resp:
                return resp.read()
        except Exception as e:
            print(f"[VoiceAPI] Ошибка синтеза речи по API: {e}")
            return None

    def synthesize_to_file(self, text: str) -> Path | None:
        audio_bytes = self.synthesize(text)
        if not audio_bytes:
            return None
        out = Path(tempfile.gettempdir()) / f"aura_api_tts_{int(time.time() * 1000)}.mp3"
        out.write_bytes(audio_bytes)
        return out

    def speak(self, text: str, volume: int = 100, on_speaking=None) -> bool:
        path = self.synthesize_to_file(text)
        if not path:
            return False
        ffplay = shutil.which("ffplay")
        if on_speaking:
            try:
                on_speaking(True)
            except Exception:
                pass
        try:
            if ffplay:
                kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "check": False}
                if IS_WINDOWS:
                    kwargs["creationflags"] = _CREATE_NO_WINDOW
                subprocess.run(
                    [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(volume), str(path)],
                    **kwargs,
                )
                return True
        except Exception as e:
            print(f"[VoiceAPI] Ошибка воспроизведения: {e}")
        finally:
            if on_speaking:
                try:
                    on_speaking(False)
                except Exception:
                    pass
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
        return False
