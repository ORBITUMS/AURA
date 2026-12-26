import json
import threading
from typing import Any

from config import SETTINGS_FILE

_lock = threading.Lock()


def _read_unlocked() -> dict[str, Any]:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"[Settings] Не удалось прочитать settings.json: {e}")
        return {}


def load_settings() -> dict[str, Any]:
    with _lock:
        return _read_unlocked()


def update_settings(**kwargs: Any) -> dict[str, Any]:
    with _lock:
        data = _read_unlocked()
        data.update(kwargs)
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(SETTINGS_FILE)
        except Exception as e:
            print(f"[Settings] Не удалось сохранить settings.json: {e}")
        return data