"""[Платный модуль — заглушка] UNO."""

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