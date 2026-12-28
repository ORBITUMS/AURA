"""[Модуль] Сценарии: мгновенные ответы и реакции на заданные фразы без обращения к ИИ."""

import json
from pathlib import Path
import threading
from typing import Any

from config import get_slot_file
from core.module_manager import is_module_enabled

MODULE_META = {
    "id": "scenarios",
    "title": "Сценарии (ответы без ИИ)",
    "description": "При совпадении фразы мгновенно отвечает заданной репликой без обращения к ИИ.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Сценарии (ответы без ИИ)",
    "guide_body": (
        "В Настройки → Сценарии можно задать свои пары «фраза-триггер → ответ и эмоция». "
        "Когда ты пишешь или говоришь эту фразу, помощница отвечает мгновенно (0.05 сек) без отправки запроса в ИИ "
        "и озвучивает реплику через кэш голоса."
    ),
}

_lock = threading.Lock()

DEFAULT_SCENARIOS: list[dict[str, str]] = [
    {
        "trigger": "привет аура тест",
        "emotion": "happy",
        "reply": "Приветик! Сценарий сработал мгновенно и без ИИ!",
    },
]


def _scenarios_path() -> Path:
    return get_slot_file("scenarios.json")


def _write_atomic(path: Path, data: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_scenarios() -> list[dict[str, str]]:
    with _lock:
        path = _scenarios_path()
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                out: list[dict[str, str]] = []
                for item in raw:
                    if isinstance(item, dict) and item.get("trigger") and item.get("reply"):
                        out.append({
                            "trigger": str(item["trigger"]).strip(),
                            "reply": str(item["reply"]).strip(),
                            "emotion": str(item.get("emotion", "happy")).strip().lower() or "happy",
                        })
                return out
        except Exception as e:
            print(f"[Scenarios] Ошибка чтения: {e}")
        return []


def add_scenario(trigger: str, reply: str, emotion: str = "happy") -> tuple[bool, str]:
    t = trigger.strip()
    r = reply.strip()
    e = (emotion or "happy").strip().lower()
    if not t or not r:
        return False, "Заполни и фразу-триггер, и ответ."
    with _lock:
        path = _scenarios_path()
        items = []
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    items = [x for x in raw if isinstance(x, dict)]
            except Exception:
                items = []
        items = [x for x in items if str(x.get("trigger", "")).strip().lower() != t.lower()]
        items.append({"trigger": t, "reply": r, "emotion": e})
        _write_atomic(path, items)
    print(f"[Scenarios] + «{t}» -> [{e.upper()}] {r[:50]}")
    return True, f"Сценарий «{t}» сохранён!"


def delete_scenario(index: int) -> tuple[bool, str]:
    with _lock:
        path = _scenarios_path()
        if not path.exists():
            return False, "Список сценариев пуст."
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False, "Ошибка чтения сценариев."
        if not isinstance(items, list) or not (0 <= index < len(items)):
            return False, "Неверный номер сценария."
        removed = items.pop(index)
        _write_atomic(path, items)
    return True, f"Удалён сценарий «{removed.get('trigger', '')}»."


def match_scenario(user_text: str) -> tuple[str, str] | None:
    """Проверяет, совпадает ли сообщение пользователя с одним из сценариев. Возвращает (emotion, reply) или None."""
    if not is_module_enabled("scenarios"):
        return None
    norm = " ".join((user_text or "").strip().lower().split()).rstrip("!.?,")
    if not norm:
        return None
    for item in load_scenarios():
        trig = " ".join(item["trigger"].lower().split()).rstrip("!.?,")
        if not trig:
            continue
        if norm == trig or (len(trig) >= 5 and trig in norm):
            return item["emotion"], item["reply"]
    return None
