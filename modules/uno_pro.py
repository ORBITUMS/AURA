"""[Платный модуль — заглушка] UNO."""

MODULE_META = {
    "id": "uno_pro",
    "title": "UNO (скоро)",
    "description": "Расширенный платный модуль UNO (в разработке).",
    "category": "paid",
    "default_enabled": False,
    "is_stub": True,
    "guide_title": "UNO",
    "guide_body": "Расширенный платный модуль UNO (скоро появится в будущих обновлениях).",
}

UNO_MODULE_INFO = {
    "id": "uno_pro",
    "title": "UNO",
    "status": "coming_soon",
    "description": "Расширенный платный модуль UNO (в разработке).",
}


class UnoProModule:
    is_stub = True

    @staticmethod
    def is_available() -> bool:
        return False

    @staticmethod
    def get_status_text() -> str:
        return "UNO — скоро появится в будущих обновлениях."
