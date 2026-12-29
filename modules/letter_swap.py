"""[Модуль] Опечатки при печати (я→ч, ю→б и соседние клавиши ЙЦУКЕН):
по умолчанию выключен, базовый шанс 20% — создаёт живое ощущение, будто помощница иногда торопится и промахивается по клавишам."""

import random

from core.module_manager import is_module_enabled
from core.settings import load_settings, update_settings

MODULE_META = {
    "id": "letter_swap",
    "title": "Опечатки при печати (я→ч и др.)",
    "description": "Иногда допускает живые опечатки по соседним клавишам (я→ч, ю→б и др.), как будто печатает быстро (по умолчанию выкл, 20%).",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Опечатки при печати",
    "guide_body": (
        "Когда модуль включён, помощница иногда допускает естественные опечатки в тексте "
        "(«я»→«ч», «ю»→«б» и соседние клавиши русской раскладки ЙЦУКЕН), словно быстро печатает в чате.\n"
        "По умолчанию модуль выключен, а базовый шанс равен 20%. Настраивается в Настройки → Опечатки при печати."
    ),
}

# Приоритетные фирменные замены (я->ч, ю->б)
_PRIMARY_SWAP = {"я": "ч", "Я": "Ч", "ю": "б", "Ю": "Б"}

# Реалистичные соседние клавиши русской раскладки ЙЦУКЕН (используются реже, чтобы текст оставался читаемым)
_NEIGHBOR_TYPOS: dict[str, tuple[str, ...]] = {
    "я": ("ч",),
    "ю": ("б",),
    "ч": ("я", "с"),
    "б": ("ю", "ь"),
    "а": ("ф", "п"),
    "о": ("л", "р"),
    "е": ("н", "к"),
    "и": ("т", "м"),
    "т": ("и", "ь"),
    "с": ("м", "ч"),
    "в": ("а", "ы"),
    "к": ("е", "у"),
    "н": ("е", "г"),
    "р": ("о", "п"),
}


def get_letter_swap_chance() -> int:
    try:
        return max(0, min(100, int(load_settings().get("letter_swap_chance", 20))))
    except Exception:
        return 20


def set_letter_swap_chance(percent: int) -> None:
    update_settings(letter_swap_chance=max(0, min(100, int(percent))))


def apply_letter_swap(text: str) -> str:
    if not text or not is_module_enabled("letter_swap"):
        return text
    chance = get_letter_swap_chance()
    if chance <= 0:
        return text

    # Не портим системные теги, ссылки и код
    if any(tok in text for tok in ("http://", "https://", "```", "[SYS_CMD:", "[MEM_")):
        return text

    out: list[str] = []
    # Шанс на обычную соседнюю клавишу существенно ниже, чем на фирменные я->ч / ю->б,
    # чтобы речь выглядела живо, а не превращалась в кашу.
    neighbor_chance = max(1, int(round(chance * 0.12)))
    max_typos = max(1, min(12, int(round(len(text) * (chance / 100.0) * 0.25)) + 1))
    typos_made = 0

    for ch in text:
        if typos_made >= max_typos and chance < 95:
            out.append(ch)
            continue

        if ch in _PRIMARY_SWAP and random.randint(1, 100) <= chance:
            out.append(_PRIMARY_SWAP[ch])
            typos_made += 1
            continue

        low = ch.lower()
        if low in _NEIGHBOR_TYPOS and low not in ("я", "ю") and random.randint(1, 100) <= neighbor_chance:
            repl = random.choice(_NEIGHBOR_TYPOS[low])
            out.append(repl.upper() if ch.isupper() else repl)
            typos_made += 1
            continue

        out.append(ch)

    return "".join(out)
