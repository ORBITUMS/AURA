# AURA 5.9
"""[Мост] Фоновый автозапуск и автоподхват API-настроек VOXRA Studio для AURA 5.9."""

import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request

from config import BASE_DIR
from core.settings import load_settings, update_settings
from modules.api_llm import load_custom_api_config, save_custom_api_config

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

_lock = threading.Lock()
_voxra_proc: subprocess.Popen | None = None


def detect_voxra_dir() -> Path | None:
    """Находит папку VOXRA из настроек или рядом с папкой проекта AURA."""
    saved = str(load_settings().get("voxra_dir", "") or "").strip()
    if saved:
        p = Path(saved).expanduser()
        if (p / "core" / "api_server.py").is_file() or (p / "main.py").is_file():
            return p.resolve()

    candidates = [
        BASE_DIR.parent / "VOXRA",
        BASE_DIR.parent / "Voxra",
        BASE_DIR.parent / "voxra",
        Path.home() / "Work" / "Me" / "VOXRA",
        Path.home() / "VOXRA",
    ]
    for cand in candidates:
        if (cand / "core" / "api_server.py").is_file() or (cand / "main.py").is_file():
            return cand.resolve()
    return None


def read_voxra_settings(voxra_dir: Path | None = None) -> dict:
    """Читает <VOXRA>/data/settings.json (api_key, api_host, api_port)."""
    root = voxra_dir or detect_voxra_dir()
    if not root:
        return {}
    sf = root / "data" / "settings.json"
    if not sf.is_file():
        return {}
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"[VOXRA] Не удалось прочитать {sf}: {e}")
        return {}


def get_voxra_endpoint_info(voxra_dir: Path | None = None) -> tuple[str, int, str]:
    """Возвращает (host, port, api_key) из настроек VOXRA."""
    vs = read_voxra_settings(voxra_dir)
    host = str(vs.get("api_host") or "127.0.0.1").strip()
    if host in ("0.0.0.0", ""):
        host = "127.0.0.1"
    try:
        port = int(vs.get("api_port") or 8080)
    except Exception:
        port = 8080
    api_key = str(vs.get("api_key") or "").strip()
    return host, port, api_key


def sync_voxra_api_settings(voxra_dir: Path | None = None, set_mode_voxra: bool = False) -> tuple[bool, str]:
    """Автоматически подхватывает URL, Bearer-ключ и модель из VOXRA в настройки Voice API AURA."""
    root = voxra_dir or detect_voxra_dir()
    if not root:
        return False, "Папка VOXRA не найдена — укажи путь к VOXRA в Настройках → Голос."

    host, port, api_key = get_voxra_endpoint_info(root)
    url = f"http://{host}:{port}/v1/audio/speech"

    vs = read_voxra_settings(root)
    active_voice = ""
    for vk in ("active_voice_id", "selected_voice_id", "active_voice", "api_active_voice"):
        val = str(vs.get(vk) or "").strip()
        if val:
            active_voice = val
            break

    cfg = load_custom_api_config()
    cfg.voice_url = url
    if api_key:
        cfg.voice_api_key = api_key
    cfg.voice_model = "aura-studio-v1"
    # Всегда синхронизируем активный голос VOXRA (иначе оставался дефолт 'nova' и звучал не тот голос!)
    cfg.voice_name = active_voice or "active"
    save_custom_api_config(cfg)

    upd = {"voxra_dir": str(root)}
    if set_mode_voxra:
        upd["voice_engine_mode"] = "voxra"
    update_settings(**upd)
    print(f"[VOXRA] Настройки API синхронизированы: {url} (ключ={'OK' if api_key else 'пустой'})")
    return True, f"Подхвачен API VOXRA: {url}"


def check_voxra_health(host: str = "127.0.0.1", port: int = 8080, timeout: float = 1.5) -> bool:
    """Проверяет, отвечает ли сервер VOXRA на GET /health."""
    try:
        req = urllib.request.Request(f"http://{host}:{port}/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _find_voxra_python(voxra_dir: Path) -> Path:
    candidates = (
        [voxra_dir / ".venv" / "Scripts" / "pythonw.exe", voxra_dir / ".venv" / "Scripts" / "python.exe"]
        if IS_WINDOWS
        else [voxra_dir / ".venv" / "bin" / "python", voxra_dir / ".venv" / "bin" / "python3"]
    )
    for c in candidates:
        if c.is_file():
            return c
    return Path(sys.executable)


def _voxra_supports_headless_flag(voxra_dir: Path) -> bool:
    """Проверяет, добавлен ли в VOXRA main.py нативный флаг --headless-api."""
    mp = voxra_dir / "main.py"
    if not mp.is_file():
        return False
    try:
        return "--headless-api" in mp.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return False


def start_voxra_background(voxra_dir: Path | None = None, wait_sec: float = 22.0) -> tuple[bool, str]:
    """Запускает только headless FastAPI/Uvicorn сервер VOXRA в фоне (без GUI окна) и ждёт /health."""
    global _voxra_proc
    root = voxra_dir or detect_voxra_dir()
    if not root:
        return False, "Не указана папка VOXRA."

    sync_voxra_api_settings(root, set_mode_voxra=False)
    host, port, _api_key = get_voxra_endpoint_info(root)

    if check_voxra_health(host, port, timeout=1.2):
        print(f"[VOXRA] API уже активен на http://{host}:{port}")
        return True, f"VOXRA API уже работает на http://{host}:{port}"

    py_exe = _find_voxra_python(root)
    if _voxra_supports_headless_flag(root):
        cmd = [str(py_exe), str(root / "main.py"), "--headless-api"]
    else:
        boot_code = (
            "import inspect, sys, time; "
            f"sys.path.insert(0, {str(root)!r}); "
            "import core.api_server as srv; "
            "app = getattr(srv, 'app', None) or (srv.create_app() if hasattr(srv, 'create_app') else None); "
            "import uvicorn; "
            f"uvicorn.run(app, host={host!r}, port={port}, log_level='warning') "
            "if app is not None else ("
            "s = next((v for n, v in inspect.getmembers(srv, inspect.isclass) if 'server' in n.lower()), None); "
            f"inst = s(host={host!r}, port={port}) if s else None; "
            "(inst.start() if inst and hasattr(inst, 'start') else None); "
            "time.sleep(86400*30))"
        )
        cmd = [str(py_exe), "-c", boot_code]

    log_f = None
    try:
        from config import BROWSER_PROFILE_DIR
        BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        log_f = open(BROWSER_PROFILE_DIR / "voxra_bg.log", "w", encoding="utf-8")
    except Exception:
        log_f = None

    import os as _os
    env = _os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    kwargs: dict = {
        "cwd": str(root),
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": log_f if log_f is not None else subprocess.DEVNULL,
        "stderr": subprocess.STDOUT if log_f is not None else subprocess.DEVNULL,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True

    with _lock:
        if _voxra_proc is None or _voxra_proc.poll() is not None:
            try:
                _voxra_proc = subprocess.Popen(cmd, **kwargs)
                print(f"[VOXRA] Запущен фоновый API-сервер (PID={_voxra_proc.pid}, {py_exe.name})")
            except Exception as e:
                return False, f"Не удалось запустить VOXRA: {e}"

    deadline = time.monotonic() + max(2.0, float(wait_sec))
    while time.monotonic() < deadline:
        if check_voxra_health(host, port, timeout=1.0):
            print(f"[VOXRA] API готов и подхвачен на http://{host}:{port}")
            return True, f"VOXRA API запущен в фоне (http://{host}:{port})!"
        with _lock:
            if _voxra_proc is not None and _voxra_proc.poll() is not None:
                break
        time.sleep(0.45)

    return False, f"VOXRA запущен, но /health на {host}:{port} не ответил за {int(wait_sec)} сек."


def stop_voxra_background() -> None:
    """Аккуратно останавливает фоновый процесс VOXRA, если его запускала сама AURA."""
    global _voxra_proc
    with _lock:
        proc = _voxra_proc
        _voxra_proc = None
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        print("[VOXRA] Фоновый API-сервер остановлен.")


def autostart_voxra_if_enabled() -> None:
    """Вызывается при старте AURA: если выбран режим голоса 'voxra' или включён voxra_autostart — поднимает API в фоне."""
    s = load_settings()
    vmode = str(s.get("voice_engine_mode", "local") or "local").strip().lower()
    if vmode != "voxra" and not bool(s.get("voxra_autostart", False)):
        return

    def _bg() -> None:
        root = detect_voxra_dir()
        if not root:
            print("[VOXRA] Режим VOXRA активен, но папка VOXRA не найдена.")
            return
        ok, msg = sync_voxra_api_settings(root, set_mode_voxra=(vmode == "voxra"))
        if not ok:
            print(f"[VOXRA] {msg}")
            return
        _ok2, msg2 = start_voxra_background(root, wait_sec=24.0)
        print(f"[VOXRA] {msg2}")

    threading.Thread(target=_bg, daemon=True).start()
