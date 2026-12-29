"""[Модуль] Сценарии: мгновенные ответы без ИИ ИЛИ отправка готового задания самой Ауре."""

import json
from pathlib import Path
import threading

from config import get_slot_file
from core.module_manager import is_module_enabled

MODULE_META = {
    "id": "scenarios",
    "title": "Сценарии (ответы и задания)",
    "description": "По фразе-триггеру мгновенно отвечает без ИИ или отправляет Ауре готовое задание на выполнение.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Сценарии (ответы и задания)",
    "guide_body": (
        "В Настройки → Сценарии можно задать пары «триггер → действие» в двух режимах:\n"
        "• «Мгновенный ответ без ИИ» — отвечает за 0.05 сек выбранной фразой и эмоцией.\n"
        "• «Отправить задание Ауре (ИИ)» — передаёт Ауре полную инструкцию, и она выполняет нужные команды "
        "(например, на слово «работа» открывает VS Code, ставит таймер и включает музыку)."
    ),
}

_lock = threading.Lock()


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
                        mode = str(item.get("mode", "reply")).strip().lower()
                        if mode not in ("reply", "prompt"):
                            mode = "reply"
                        out.append({
                            "trigger": str(item["trigger"]).strip(),
                            "emotion": str(item.get("emotion", "happy")).strip().lower() or "happy",
                            "reply": str(item["reply"]).strip(),
                            "mode": mode,
                        })
                return out
        except Exception as e:
            print(f"[Scenarios] Ошибка чтения scenarios.json: {e}")
        return []


def add_scenario(trigger: str, reply: str, emotion: str = "happy", mode: str = "reply") -> tuple[bool, str]:
    t = " ".join((trigger or "").strip().split())
    r = (reply or "").strip()
    e = (emotion or "happy").strip().lower()
    m = "prompt" if str(mode).strip().lower() == "prompt" else "reply"
    if not t or not r:
        return False, "Заполни и фразу-триггер, и ответ/задание!"
    with _lock:
        items = load_scenarios_unlocked()
        items = [x for x in items if x["trigger"].lower() != t.lower()]
        items.append({"trigger": t, "emotion": e, "reply": r, "mode": m})
        _write_atomic(_scenarios_path(), items)
    return True, f"Сценарий «{t}» сохранён!"


def delete_scenario(index: int) -> tuple[bool, str]:
    with _lock:
        items = load_scenarios_unlocked()
        if not (0 <= index < len(items)):
            return False, "Сценарий не найден."
        removed = items.pop(index)
        _write_atomic(_scenarios_path(), items)
    return True, f"Сценарий «{removed['trigger']}» удалён."


def load_scenarios_unlocked() -> list[dict[str, str]]:
    path = _scenarios_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out = []
            for x in raw:
                if isinstance(x, dict) and x.get("trigger") and x.get("reply"):
                    out.append({
                        "trigger": str(x["trigger"]).strip(),
                        "emotion": str(x.get("emotion", "happy")).strip().lower() or "happy",
                        "reply": str(x["reply"]).strip(),
                        "mode": "prompt" if str(x.get("mode", "reply")).strip().lower() == "prompt" else "reply",
                    })
            return out
    except Exception:
        pass
    return []


def match_scenario(user_text: str) -> tuple[str, str, str] | None:
    """Возвращает (mode, emotion, reply_or_prompt) при совпадении триггера или None."""
    if not is_module_enabled("scenarios"):
        return None
    norm = " ".join((user_text or "").strip().lower().split()).rstrip("!.?,")
    if not norm:
        return None
    for item in load_scenarios():
        trig = " ".join(item["trigger"].lower().split()).rstrip("!.?,")
        if trig and (norm == trig or norm.startswith(trig + " ")):
            return item["mode"], item["emotion"], item["reply"]
    return None
