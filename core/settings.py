import json
import threading
from typing import Any

from config import SETTINGS_FILE

_lock = threading.Lock()


def load_settings() -> dict[str, Any]:
    with _lock:
        if not SETTINGS_FILE.exists():
            return {}
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"Не удалось прочитать settings.json: {e}")
            return {}


def update_settings(**kwargs: Any) -> dict[str, Any]:
    with _lock:
        data: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data.update(kwargs)
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            print(f"Не удалось сохранить settings.json: {e}")
        return data