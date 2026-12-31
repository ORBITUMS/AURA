"""[Модуль] Управление ПК, Рабочие пространства (Workspaces) и Умная сортировка Загрузок (AURA 5.9.1):
Объединяет 3 тесно связанных инструмента в один аккуратный модуль:
- Железо и режимы ПК: яркость экрана, переключение аудиовыхода (наушники/колонки), Wi-Fi/Bluetooth,
  блокировка экрана, сон, таймер выключения ПК («выключи комп через час»).
- Workspaces: переключение целых рабочих сценариев одной фразой («режим кода», «режим игры», «режим фокуса»).
- Умная сортировка Загрузок: раскладка файлов по папкам-категориям + поиск/удаление точных дублей по SHA-256."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from config import get_slot_file
from core.module_manager import is_module_enabled
from core.settings import update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

MODULE_META = {
    "id": "pc_control",
    "title": "Управление ПК, Workspaces и Загрузки",
    "description": "Яркость, аудиовыход, Wi-Fi/BT, блокировка/сон/таймер выключения ПК, пресеты «режим кода / игры» и умный разбор Загрузок.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Управление ПК, Workspaces и Загрузки",
    "guide_body": (
        "• Железо и питание: «яркость 70%», «переключи звук на наушники», «выключи bluetooth», «заблокируй экран», «выключи ПК через 60 минут», «отмени выключение».\n"
        "• Workspaces (рабочие пространства): «режим кода» (VS Code + терминал + lofi + тихий режим), «режим игры» (Discord + Steam), «режим фокуса» (Obsidian + таймер 25м + ambient).\n"
        "• Умная сортировка Загрузок: «разбери загрузки» (разложит по папкам Изображения/Документы/Архивы/Видео/Программы/Код) или «разбери загрузки и удали дубли»."
    ),
    "prompt_hint": (
        "Модуль управления ПК: [SYS_CMD: pc_brightness | 0..100 или +15/-15], "
        "[SYS_CMD: pc_audio_switch | наушники/колонки/next], "
        "[SYS_CMD: pc_radio | wifi/bluetooth | on/off], "
        "[SYS_CMD: pc_power | lock/sleep/shutdown_60/cancel], "
        "[SYS_CMD: workspace | code/game/focus], "
        "[SYS_CMD: sort_downloads | clean или dupes]."
    ),
}

_DEFAULT_WORKSPACES: dict[str, dict] = {
    "code": {
        "title": "Режим кода",
        "apps": ["vscode", "терминал"],
        "music_sc": "lofi hip hop",
        "quiet_mode": True,
        "timer": "",
    },
    "game": {
        "title": "Режим игры",
        "apps": ["discord", "steam"],
        "music_sc": "",
        "quiet_mode": True,
        "timer": "",
    },
    "focus": {
        "title": "Режим фокуса",
        "apps": ["obsidian"],
        "music_sc": "ambient electronic",
        "quiet_mode": True,
        "timer": "25m | Фокус-сессия",
    },
}

_DOWNLOAD_CATEGORIES: dict[str, set[str]] = {
    "Изображения": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico", ".heic", ".avif"},
    "Документы": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt", ".md", ".rtf", ".odt", ".epub"},
    "Архивы": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"},
    "Видео": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv"},
    "Аудио": {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".opus", ".aac"},
    "Программы": {".exe", ".msi", ".deb", ".rpm", ".appimage", ".dmg", ".pkg", ".apk", ".iso"},
    "Код": {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".cpp", ".c", ".h", ".rs", ".java", ".json", ".yaml", ".yml", ".toml", ".html", ".css", ".sql", ".sh"},
}

_SKIP_DOWNLOAD_EXTS = {".part", ".crdownload", ".tmp", ".download"}


def _run_cmd(cmd: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess:
    kwargs: dict = {"capture_output": True, "text": True, "timeout": timeout, "check": False}
    if IS_WINDOWS:
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return subprocess.run(cmd, **kwargs)


# ============================================================
# 1. Железо и режимы ПК (яркость, аудиовыход, радио, питание)
# ============================================================

def set_brightness(raw_arg: str) -> tuple[bool, str]:
    clean = (raw_arg or "").strip().replace("%", "")
    m = re.search(r"([+-]?\d{1,3})", clean)
    if not m:
        return False, "Укажи яркость в процентах (например: 70 или +15 / -15)."

    val_str = m.group(1)
    is_delta = val_str.startswith(("+", "-"))
    num = int(val_str)

    if IS_WINDOWS:
        if is_delta:
            ps = (
                "$cur = (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; "
                f"$nv = [Math]::Max(5, [Math]::Min(100, $cur + ({num}))); "
                "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, $nv)"
            )
        else:
            clamped = max(5, min(100, num))
            ps = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {clamped})"
        res = _run_cmd(["powershell", "-NoProfile", "-Command", ps])
        if res.returncode == 0:
            return True, f"Яркость экрана обновлена ({val_str}%)."
        return False, "Не удалось изменить яркость (на настольных мониторах Windows WMI может быть недоступен)."

    # Linux: brightnessctl -> xrandr
    bctl = shutil.which("brightnessctl")
    if bctl:
        if is_delta:
            arg = f"{abs(num)}%+" if num >= 0 else f"{abs(num)}%-"
        else:
            arg = f"{max(5, min(100, num))}%"
        res = _run_cmd([bctl, "set", arg])
        if res.returncode == 0:
            return True, f"Яркость экрана изменена ({val_str}%)."

    xrandr = shutil.which("xrandr")
    if xrandr and not is_delta:
        clamped = max(20, min(100, num)) / 100.0
        out = _run_cmd([xrandr, "--listmonitors"]).stdout
        mons = [ln.split()[-1] for ln in out.splitlines()[1:] if ln.strip()]
        if mons:
            for mon in mons:
                _run_cmd([xrandr, "--output", mon, "--brightness", f"{clamped:.2f}"])
            return True, f"Яркость экрана выставлена на {num}% (xrandr)."

    return False, "Установи brightnessctl (sudo apt install brightnessctl) для управления яркостью на Linux."


def switch_audio_output(target: str = "next") -> tuple[bool, str]:
    clean = (target or "next").strip().lower()
    if IS_WINDOWS:
        # Проверяем AudioDeviceCmdlets (PowerShell) или nircmd
        nircmd = shutil.which("nircmd")
        if nircmd and clean not in ("next", ""):
            res = _run_cmd([nircmd, "setdefaultsounddevice", target.strip()])
            if res.returncode == 0:
                return True, f"Переключила аудиовыход на «{target.strip()}»."
        return False, "На Windows для переключения аудиовыхода установи nircmd или переключай через Win+Ctrl+V."

    pactl = shutil.which("pactl")
    if not pactl:
        return False, "Не найден pactl (PulseAudio / PipeWire)."

    res = _run_cmd([pactl, "list", "short", "sinks"])
    sinks = []
    for ln in res.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) >= 2:
            sinks.append((parts[0].strip(), parts[1].strip()))
    if not sinks:
        return False, "Аудиовыходы не найдены."

    cur_default = _run_cmd([pactl, "get-default-sink"]).stdout.strip()
    chosen_id, chosen_name = sinks[0]

    if clean in ("", "next", "следующий", "переключи", "другой"):
        cur_idx = next((i for i, (_sid, sname) in enumerate(sinks) if sname == cur_default), -1)
        chosen_id, chosen_name = sinks[(cur_idx + 1) % len(sinks)]
    else:
        kw_map = {
            "наушник": ("headphone", "headset", "usb", "bluetooth", "bluez"),
            "колонк": ("speaker", "analog", "hdmi", "lineout", "pci"),
            "блютуз": ("bluez", "bluetooth"),
            "hdmi": ("hdmi",),
        }
        needles = [clean]
        for k, vals in kw_map.items():
            if k in clean:
                needles.extend(vals)
        matched = next(((sid, sn) for sid, sn in sinks if any(n in sn.lower() for n in needles)), None)
        if not matched:
            return False, f"Не нашла аудиовыход «{target}». Доступно устройств: {len(sinks)}."
        chosen_id, chosen_name = matched

    _run_cmd([pactl, "set-default-sink", chosen_name])
    # Переводим уже играющие потоки на новый выход
    inp_res = _run_cmd([pactl, "list", "short", "sink-inputs"])
    for ln in inp_res.stdout.splitlines():
        parts = ln.split("\t")
        if parts and parts[0].strip().isdigit():
            _run_cmd([pactl, "move-sink-input", parts[0].strip(), chosen_name])

    short_label = chosen_name.split(".")[-1][:36]
    return True, f"Переключила звук на: {short_label}"


def toggle_radio(kind: str, state: str) -> tuple[bool, str]:
    k = (kind or "").strip().lower()
    st_low = (state or "").strip().lower()
    enable = st_low in ("on", "1", "true", "вкл", "включи", "включить")
    action_en = "on" if enable else "off"
    action_ru = "включён" if enable else "выключен"

    if "wi" in k or "вай" in k:
        if IS_WINDOWS:
            op = "enabled" if enable else "disabled"
            res = _run_cmd(["netsh", "interface", "set", "interface", "Wi-Fi", f"admin={op}"])
            if res.returncode == 0:
                return True, f"Wi-Fi {action_ru}."
            return False, "Для управления Wi-Fi на Windows нужны права администратора."
        nmcli = shutil.which("nmcli")
        if nmcli:
            res = _run_cmd([nmcli, "radio", "wifi", action_en])
            if res.returncode == 0:
                return True, f"Wi-Fi {action_ru}."
        return False, "Не удалось переключить Wi-Fi (проверь nmcli)."

    if "blue" in k or "блют" in k or k == "bt":
        if IS_WINDOWS:
            return False, "Управление Bluetooth на Windows доступно через системную панель (Win+A)."
        btctl = shutil.which("bluetoothctl")
        if btctl:
            res = _run_cmd([btctl, "power", action_en])
            if res.returncode == 0:
                return True, f"Bluetooth {action_ru}."
        rfkill = shutil.which("rfkill")
        if rfkill:
            res = _run_cmd([rfkill, "unblock" if enable else "block", "bluetooth"])
            if res.returncode == 0:
                return True, f"Bluetooth {action_ru}."
        return False, "Не удалось переключить Bluetooth."

    return False, f"Неизвестный модуль связи: {kind} (поддерживаются wifi и bluetooth)."


def power_action(raw_action: str) -> tuple[bool, str]:
    low = (raw_action or "").strip().lower()
    if low in ("lock", "блок", "заблокируй", "блокировка"):
        if IS_WINDOWS:
            _run_cmd(["rundll32.exe", "user32.dll,LockWorkStation"])
            return True, "Экран заблокирован!"
        for cmd in (["loginctl", "lock-session"], ["gnome-screensaver-command", "-l"], ["xdg-screensaver", "lock"]):
            if shutil.which(cmd[0]):
                _run_cmd(cmd)
                return True, "Экран заблокирован!"
        return False, "Не нашла команду блокировки экрана."

    if low in ("sleep", "сон", "спящий", "suspend"):
        if IS_WINDOWS:
            _run_cmd(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            return True, "Перевожу ПК в спящий режим…"
        if shutil.which("systemctl"):
            _run_cmd(["systemctl", "suspend"])
            return True, "Перевожу ПК в спящий режим…"
        return False, "Не найден systemctl для спящего режима."

    if low in ("cancel", "cancel_shutdown", "отмена", "отмени"):
        if IS_WINDOWS:
            res = _run_cmd(["shutdown", "/a"])
        else:
            res = _run_cmd(["shutdown", "-c"])
        return (True, "Таймер выключения ПК отменён!") if res.returncode == 0 else (True, "Активного таймера выключения не было.")

    m_shut = re.search(r"(?:shutdown|выкл\w*)[^\d]*(\d+)", low)
    if m_shut:
        mins = max(1, min(1440, int(m_shut.group(1))))
        if IS_WINDOWS:
            res = _run_cmd(["shutdown", "/s", "/t", str(mins * 60)])
        else:
            res = _run_cmd(["shutdown", "-h", f"+{mins}"])
        if res.returncode == 0:
            return True, f"Поставила таймер выключения ПК через {mins} мин. Отменить можно фразой «отмени выключение»."
        return False, f"Не удалось запланировать выключение: {(res.stderr or '').strip()[:120]}"

    return False, f"Неизвестное действие питания: {raw_action} (lock / sleep / shutdown_60 / cancel)."


# ============================================================
# 2. Рабочие пространства (Workspaces)
# ============================================================

def _workspaces_file() -> Path:
    return get_slot_file("workspaces.json")


def load_workspaces() -> dict[str, dict]:
    fp = _workspaces_file()
    data = dict(_DEFAULT_WORKSPACES)
    if fp.is_file():
        try:
            custom = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(custom, dict):
                data.update(custom)
        except Exception:
            pass
    return data


def save_workspace(key: str, title: str, apps: list[str], music_sc: str = "", quiet_mode: bool = True, timer: str = "") -> tuple[bool, str]:
    clean_key = re.sub(r"[^a-z0-9_а-яё-]", "_", (key or "").strip().lower()).strip("_")
    if not clean_key:
        return False, "Укажи название рабочего пространства."
    all_ws = load_workspaces()
    all_ws[clean_key] = {
        "title": title.strip() or clean_key,
        "apps": [a.strip() for a in apps if a.strip()],
        "music_sc": music_sc.strip(),
        "quiet_mode": bool(quiet_mode),
        "timer": timer.strip(),
    }
    fp = _workspaces_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(all_ws, ensure_ascii=False, indent=2), encoding="utf-8")
    return True, f"Рабочее пространство «{all_ws[clean_key]['title']}» сохранено!"


def activate_workspace(name: str, sys_ctrl=None) -> tuple[bool, str]:
    low = (name or "").strip().lower()
    aliases = {
        "код": "code", "кода": "code", "разработка": "code", "программирование": "code", "work": "code", "работа": "code",
        "игра": "game", "игры": "game", "гейминг": "game", "gaming": "game",
        "фокус": "focus", "фокуса": "focus", "учёба": "focus", "учеба": "focus", "study": "focus",
    }
    key = aliases.get(low, low)
    all_ws = load_workspaces()
    ws = all_ws.get(key)
    if not ws:
        avail = ", ".join(all_ws.keys())
        return False, f"Не знаю рабочее пространство «{name}». Доступны: {avail}."

    done_parts: list[str] = []
    if sys_ctrl is not None:
        for app in ws.get("apps", []):
            ok_a, _m = sys_ctrl.execute(f"open_app | {app}")
            if ok_a:
                done_parts.append(app)
        music_q = str(ws.get("music_sc") or "").strip()
        if music_q and is_module_enabled("soundcloud"):
            ok_m, _m = sys_ctrl.execute(f"sc_play | {music_q}")
            if ok_m:
                done_parts.append(f"SC: {music_q}")

    if ws.get("quiet_mode"):
        update_settings(ww_auto_quiet=True)

    timer_spec = str(ws.get("timer") or "").strip()
    if timer_spec and is_module_enabled("timers_notes"):
        from modules.timers_notes import add_timer
        parts = [p.strip() for p in timer_spec.split("|", 1)]
        add_timer(parts[0], parts[1] if len(parts) > 1 else ws.get("title", "Фокус"))
        done_parts.append(f"таймер {parts[0]}")

    summary = ", ".join(done_parts) if done_parts else "настройки применены"
    return True, f"Активировала «{ws.get('title', key)}»: {summary}!"


# ============================================================
# 3. Умная сортировка Загрузок (+ поиск и удаление дублей)
# ============================================================

def _find_downloads_dir() -> Path | None:
    home = Path.home()
    for name in ("Загрузки", "Downloads"):
        p = home / name
        if p.is_dir():
            return p
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _category_for_ext(ext: str) -> str:
    e = ext.lower()
    for cat, exts in _DOWNLOAD_CATEGORIES.items():
        if e in exts:
            return cat
    return "Другое"


def sort_downloads(remove_dupes: bool = False, dry_run: bool = False) -> tuple[bool, str]:
    dl = _find_downloads_dir()
    if dl is None:
        return False, "Не нашла папку Загрузки / Downloads."

    files = [
        p for p in dl.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() not in _SKIP_DOWNLOAD_EXTS
    ]
    if not files:
        return True, "В папке Загрузки и так идеальный порядок — ни одного лишнего файла!"

    # 1. Поиск точных дублей по размеру + SHA-256
    by_size: dict[int, list[Path]] = {}
    for f in files:
        try:
            sz = f.stat().st_size
            if sz > 0:
                by_size.setdefault(sz, []).append(f)
        except Exception:
            pass

    dupes_found: list[Path] = []
    for group in by_size.values():
        if len(group) < 2:
            continue
        group_sorted = sorted(group, key=lambda p: p.stat().st_mtime)
        seen_hashes: set[str] = set()
        for f in group_sorted:
            try:
                digest = _sha256_file(f)
                if digest in seen_hashes:
                    dupes_found.append(f)
                else:
                    seen_hashes.add(digest)
            except Exception:
                pass

    removed_cnt = 0
    if remove_dupes and not dry_run:
        for df in dupes_found:
            try:
                df.unlink(missing_ok=True)
                removed_cnt += 1
            except Exception:
                pass

    dupe_set = set(dupes_found) if (remove_dupes and not dry_run) else set()

    # 2. Раскладка оставшихся файлов по категориям
    moved_counts: dict[str, int] = {}
    for f in files:
        if f in dupe_set or not f.exists():
            continue
        cat = _category_for_ext(f.suffix)
        target_dir = dl / cat
        dest = target_dir / f.name
        if not dry_run:
            target_dir.mkdir(exist_ok=True)
            if dest.exists():
                stem, suf = f.stem, f.suffix
                i = 2
                while (target_dir / f"{stem}_{i}{suf}").exists():
                    i += 1
                dest = target_dir / f"{stem}_{i}{suf}"
            try:
                shutil.move(str(f), str(dest))
                moved_counts[cat] = moved_counts.get(cat, 0) + 1
            except Exception:
                pass
        else:
            moved_counts[cat] = moved_counts.get(cat, 0) + 1

    total_moved = sum(moved_counts.values())
    breakdown = ", ".join(f"{cat}: {cnt}" for cat, cnt in sorted(moved_counts.items()))
    prefix = "Предпросмотр разбора" if dry_run else "Разобрала Загрузки"
    msg = f"{prefix} ({total_moved} файлов — {breakdown})."
    if dupes_found:
        if remove_dupes and not dry_run:
            msg += f" Удалено точных дублей: {removed_cnt}."
        else:
            msg += f" Найдено дублей: {len(dupes_found)} (напиши «разбери загрузки и удали дубли», чтобы очистить)."
    return True, msg




_WP_RU_TO_EN: dict[str, str] = {
    "космос": "space nebula galaxy",
    "галактика": "galaxy space stars",
    "природа": "nature landscape mountains",
    "горы": "mountains landscape",
    "лес": "forest nature aesthetic",
    "море": "ocean sunset sea",
    "океан": "ocean waves dark",
    "аниме": "anime scenery night",
    "киберпанк": "cyberpunk city neon",
    "неон": "neon cyberpunk night",
    "ночь": "night city aesthetic",
    "город": "night city architecture",
    "минимализм": "minimalist dark abstract",
    "минимал": "minimalist dark",
    "чёрные": "dark minimal abstract",
    "черные": "dark minimal abstract",
    "тёмные": "dark aesthetic minimal",
    "темные": "dark aesthetic minimal",
    "машины": "sports car night",
    "машина": "sports car night",
    "коты": "cute cat aesthetic",
    "кот": "cute cat aesthetic",
    "сакура": "cherry blossom sakura anime",
    "дождь": "rainy night city aesthetic",
    "закат": "sunset sky clouds aesthetic",
    "зима": "winter snow forest night",
    "осень": "autumn forest aesthetic",
}
_WP_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _wallpapers_save_dir() -> Path:
    for cand in (Path.home() / "Изображения", Path.home() / "Pictures"):
        if cand.is_dir():
            out = cand / "AURA_Wallpapers"
            out.mkdir(parents=True, exist_ok=True)
            return out
    out = Path.home() / "Pictures" / "AURA_Wallpapers"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _apply_wallpaper_file(img_path: Path) -> tuple[bool, str]:
    abs_p = img_path.resolve()
    if not abs_p.is_file():
        return False, f"Файл обоев не найден: {abs_p}"

    if IS_WINDOWS:
        try:
            import ctypes
            ok = ctypes.windll.user32.SystemParametersInfoW(20, 0, str(abs_p), 3)
            if ok:
                return True, f"Обои установлены: {abs_p.name}!"
            return False, "Windows не позволила сменить обои."
        except Exception as e:
            return False, f"Ошибка смены обоев в Windows: {e}"

    # Linux: GNOME (Ubuntu 24.04 light + dark), KDE, XFCE, MATE, Cinnamon, feh
    uri = abs_p.as_uri()
    if shutil.which("gsettings"):
        r1 = _run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-uri", uri])
        r2 = _run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-uri-dark", uri])
        _run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-options", "zoom"])
        if r1.returncode == 0 or r2.returncode == 0:
            return True, f"Новые обои установлены ({abs_p.name})!"

    if shutil.which("plasma-apply-wallpaperimage"):
        r = _run_cmd(["plasma-apply-wallpaperimage", str(abs_p)])
        if r.returncode == 0:
            return True, f"Новые обои установлены в KDE ({abs_p.name})!"

    if shutil.which("feh"):
        r = _run_cmd(["feh", "--bg-fill", str(abs_p)])
        if r.returncode == 0:
            return True, f"Новые обои установлены через feh ({abs_p.name})!"

    return False, f"Картинка скачана ({abs_p}), но не удалось определить окружение рабочего стола для автоприменения."


def _download_wallpaper_url(url: str, label: str = "wallpaper") -> Path | None:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AURA/5.9"})
    try:
        with urllib.request.urlopen(req, timeout=18.0) as resp:
            data = resp.read()
            ctype = str(resp.headers.get("Content-Type", "")).lower()
        if not data or len(data) < 4096:
            return None
        ext = ".png" if ("png" in ctype or url.lower().endswith(".png")) else ".jpg"
        safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", label)[:28].strip("_") or "wp"
        out = _wallpapers_save_dir() / f"{safe}_{int(time.time())}{ext}"
        out.write_bytes(data)
        return out
    except Exception as e:
        print(f"[Wallpaper] Ошибка скачивания {url}: {e}")
        return None


def _search_and_download_wallpaper(query: str) -> tuple[Path | None, str]:
    import random as _rnd
    import urllib.parse
    import urllib.request

    q_clean = " ".join((query or "").strip().split())
    low = q_clean.lower()
    en_parts: list[str] = []
    for w in low.split():
        en_parts.append(_WP_RU_TO_EN.get(w, w))
    en_query = " ".join(en_parts).strip() or "minimalist dark aesthetic"

    # 1. Wallhaven public API (1920x1080+, SFW purity=100, без ключей)
    try:
        qs = urllib.parse.urlencode({
            "q": en_query,
            "atleast": "1920x1080",
            "ratios": "16x9,16x10",
            "purity": "100",
            "sorting": "toplist" if not q_clean else "relevance",
        })
        api_url = f"https://wallhaven.cc/api/v1/search?{qs}"
        req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0 AURA/5.9"})
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        items = payload.get("data") or []
        if items:
            pick = _rnd.choice(items[:min(8, len(items))])
            img_url = str(pick.get("path") or "").strip()
            if img_url:
                saved = _download_wallpaper_url(img_url, label=en_query)
                if saved:
                    return saved, f"Wallhaven ({en_query})"
    except Exception as e:
        print(f"[Wallpaper] Wallhaven недоступен: {e}")

    # 2. Фоллбэк: случайные качественные 1920x1080 обои с Picsum
    seed = urllib.parse.quote(en_query + str(_rnd.randint(1, 999)))
    saved = _download_wallpaper_url(f"https://picsum.photos/seed/{seed}/1920/1080", label=en_query)
    if saved:
        return saved, "Picsum 1920×1080"
    return None, "Не удалось скачать обои из интернета — проверь сеть или укажи путь к локальной картинке."


def set_desktop_wallpaper(query_or_path: str = "") -> tuple[bool, str]:
    """Меняет обои рабочего стола: принимает локальный путь, URL картинки или тему/запрос (например «космос», «аниме ночь»)."""
    raw = (query_or_path or "").strip().strip("\"'«»<>")

    # 1. Прямой путь к локальному файлу
    if raw:
        direct = Path(raw).expanduser()
        if direct.is_file() and direct.suffix.lower() in _WP_IMG_EXTS:
            return _apply_wallpaper_file(direct)

    # 2. Прямой URL картинки
    if raw.lower().startswith(("http://", "https://")):
        saved = _download_wallpaper_url(raw, label="custom_url")
        if not saved:
            return False, "Не удалось скачать картинку по этой ссылке."
        return _apply_wallpaper_file(saved)

    # 3. Если указано имя локального файла (например «мои обои кот.jpg») — ищем в Изображениях / Загрузках
    if raw and any(raw.lower().endswith(ext) for ext in _WP_IMG_EXTS):
        for folder in (Path.home() / "Изображения", Path.home() / "Pictures", Path.home() / "Загрузки", Path.home() / "Downloads", Path.home() / "Desktop"):
            if folder.is_dir():
                for cand in folder.rglob("*"):
                    if cand.is_file() and cand.name.lower() == raw.lower():
                        return _apply_wallpaper_file(cand)

    # 4. Подбор и скачивание свежих 1920×1080 обоев по теме (Wallhaven -> Picsum)
    saved, src_info = _search_and_download_wallpaper(raw)
    if not saved:
        return False, src_info
    ok, msg = _apply_wallpaper_file(saved)
    return ok, (f"{msg} (источник: {src_info})" if ok else msg)


def execute_pc_command(action: str, arg: str = "", sys_ctrl=None) -> tuple[bool, str]:
    if not is_module_enabled("pc_control"):
        return False, "Модуль «Управление ПК, Workspaces и Загрузки» выключен в Настройках."

    act = (action or "").strip().lower()
    if act == "pc_brightness":
        return set_brightness(arg)
    if act == "pc_audio_switch":
        return switch_audio_output(arg)
    if act == "pc_radio":
        parts = [p.strip() for p in arg.split("|", 1)]
        if len(parts) < 2:
            tokens = arg.split()
            if len(tokens) >= 2:
                parts = [tokens[0], tokens[1]]
            else:
                return False, "Укажи: wifi/bluetooth | on/off."
        return toggle_radio(parts[0], parts[1])
    if act == "pc_power":
        return power_action(arg)
    if act == "workspace":
        return activate_workspace(arg, sys_ctrl=sys_ctrl)
    if act == "sort_downloads":
        low = (arg or "").strip().lower()
        remove_dupes = any(w in low for w in ("dupe", "дубл", "очист", "clean_dupes"))
        dry = "dry" in low or "провер" in low
        return sort_downloads(remove_dupes=remove_dupes, dry_run=dry)
    return False, f"Неизвестная команда pc_control: {action}"
