"""[Базовый модуль — заглушка] Подключение своей LLM и своего API голоса."""

from dataclasses import dataclass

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
    "title": "Своя LLM + свой API голоса (заглушка)",
    "description": "Подключение собственного LLM API и кастомного голосового API (скоро).",
    "category": "base",
    "default_enabled": False,
    "is_stub": True,
    "guide_title": "Своя LLM + API голоса",
    "guide_body": "Зарезервированный слот для подключения собственного OpenAI-совместимого LLM API и голосового API.",
}


@dataclass
class CustomApiConfig:
    llm_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    voice_url: str = ""
    voice_api_key: str = ""


def load_custom_api_config() -> CustomApiConfig:
    s = load_settings()
    return CustomApiConfig(
        llm_url=str(s.get("custom_llm_api_url", CUSTOM_LLM_API_URL) or "").strip(),
        llm_api_key=str(s.get("custom_llm_api_key", CUSTOM_LLM_API_KEY) or "").strip(),
        llm_model=str(s.get("custom_llm_model", CUSTOM_LLM_MODEL) or "").strip(),
        voice_url=str(s.get("custom_voice_api_url", CUSTOM_VOICE_API_URL) or "").strip(),
        voice_api_key=str(s.get("custom_voice_api_key", CUSTOM_VOICE_API_KEY) or "").strip(),
    )


def save_custom_api_config(cfg: CustomApiConfig) -> None:
    update_settings(
        custom_llm_api_url=cfg.llm_url.strip(),
        custom_llm_api_key=cfg.llm_api_key.strip(),
        custom_llm_model=cfg.llm_model.strip(),
        custom_voice_api_url=cfg.voice_url.strip(),
        custom_voice_api_key=cfg.voice_api_key.strip(),
    )


class CustomApiLLMClient:
    """Заглушка клиента для собственного OpenAI-совместимого LLM API."""

    is_stub = True

    def __init__(self):
        self.cfg = load_custom_api_config()

    def is_configured(self) -> bool:
        return bool(self.cfg.llm_url and self.cfg.llm_api_key)

    def send_message(self, prompt: str) -> tuple[str, str]:
        return (
            "neutral",
            "Модуль «Своя LLM + свой API голоса» пока находится в режиме заглушки. "
            "Переключи базовый модуль обратно на DeepSeek Web в настройках.",
        )


class CustomVoiceApiEngine:
    """Заглушка движка для собственного голосового API."""

    is_stub = True

    def __init__(self):
        self.cfg = load_custom_api_config()

    def is_configured(self) -> bool:
        return bool(self.cfg.voice_url and self.cfg.voice_api_key)

    def synthesize(self, text: str) -> bytes | None:
        print("[CustomVoiceAPI] Заглушка: кастомный голосовой API пока не подключён.")
        return None
