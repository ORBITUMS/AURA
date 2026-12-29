"""[Модуль] Мемология: 20 трендовых мемов из TikTok и шуточные отказы «не скажу»."""

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "memology",
    "title": "Мемология (20 мемов TikTok)",
    "description": "Иногда вставляет в речь мемы из TikTok (сикс севен, шкибиди и др.) или загадочно отвечает «не скажу».",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Мемология (TikTok)",
    "guide_body": (
        "Развлекательный модуль (по умолчанию выключен). В Настройки → Мемология можно выбрать частоту мемов, "
        "включить/выключить ответ «не скажу» и дописать свои мемы через запятую."
    ),
}

TIKTOK_MEMES: tuple[str, ...] = (
    "сикс севен (6-7)",
    "шкибиди туалет",
    "тралалело тралала",
    "бомбардиро крокодило",
    "балерина капучина",
    "чилловый парень",
    "сигма",
    "огайо",
    "ризз",
    "мьюинг",
    "фантом такс",
    "брэйнрот",
    "пикми",
    "скуф",
    "альтушка",
    "найк про",
    "щавель",
    "слоняра",
    "база",
    "не скажу",
)


def get_memology_config() -> dict:
    s = load_settings()
    freq = str(s.get("memology_freq", "medium") or "medium").strip().lower()
    if freq not in ("low", "medium", "high"):
        freq = "medium"
    return {
        "freq": freq,
        "allow_refuse": bool(s.get("memology_allow_refuse", True)),
        "custom_memes": str(s.get("memology_custom_memes", "") or "").strip(),
    }


def save_memology_config(freq: str | None = None, allow_refuse: bool | None = None, custom_memes: str | None = None) -> None:
    payload = {}
    if freq is not None and freq in ("low", "medium", "high"):
        payload["memology_freq"] = freq
    if allow_refuse is not None:
        payload["memology_allow_refuse"] = bool(allow_refuse)
    if custom_memes is not None:
        payload["memology_custom_memes"] = str(custom_memes).strip()
    if payload:
        update_settings(**payload)


def build_memology_prompt_block() -> str:
    if not is_module_enabled("memology"):
        return ""
    cfg = get_memology_config()
    freq_hint = {
        "low": "редко (примерно в каждом 6–7 сообщении)",
        "medium": "иногда (примерно в каждом 3–4 сообщении)",
        "high": "часто (почти в каждом 2-м сообщении, но к месту)",
    }[cfg["freq"]]

    memes = list(TIKTOK_MEMES)
    if cfg["custom_memes"]:
        extras = [m.strip() for m in cfg["custom_memes"].split(",") if m.strip()]
        memes.extend(extras)
    memes_str = ", ".join(memes)

    refuse_line = (
        "- Время от времени на несерьёзный вопрос можешь игриво ответить коротко: «не скажу» (с эмоцией [SMUG] или [WINK]).\n"
        if cfg["allow_refuse"]
        else ""
    )
    return (
        "РЕЖИМ «МЕМОЛОГИЯ» ВКЛЮЧЁН:\n"
        f"- {freq_hint.capitalize()} уместно и с юмором вставляй один из мемов TikTok: {memes_str}.\n"
        f"{refuse_line}"
        "- Не спамь мемами в каждом слове — дозируй их так, чтобы это было смешно."
    )
