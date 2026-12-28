"""[Платный модуль, заглушка] Автоматическое ведение TikTok-аккаунта."""

MODULE_META = {
    "id": "tiktok_pro",
    "title": "Вести TikTok (скоро)",
    "description": "Заглушка платного модуля автоматического ведения TikTok-аккаунта.",
    "category": "paid",
    "default_enabled": False,
    "is_stub": True,
    "guide_title": "Вести TikTok",
    "guide_body": "Расширенный платный модуль автоматического ведения TikTok (в разработке).",
}

MODULE_ID = "tiktok_pro"
IS_STUB = True


def get_status() -> str:
    return "Модуль «Вести TikTok» находится в разработке и скоро станет доступен."
