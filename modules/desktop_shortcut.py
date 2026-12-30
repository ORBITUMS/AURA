"""[Утилита] Создание и автообновление ярлыка AURA на Рабочем столе и в меню приложений
(Windows .lnk без консоли + поддержка OneDrive/кириллицы; Linux .desktop с StartupWMClass=aura для GNOME/KDE Dock)."""

import base64
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

from config import APP_VERSION, BASE_DIR, SPRITES_DIR

IS_WINDOWS = sys.platform == "win32"


def _find_neko_source() -> Path | None:
    for name in ("neko.png", "icon.png", "love.png", "happy.png", "neutral.png"):
        p = SPRITES_DIR / name
        if p.is_file():
            return p
    return None


def _build_desktop_icon(for_windows: bool, force: bool = False) -> Path | None:
    """Готовит квадратную иконку с лицом neko.png: .ico для Windows и .png для Linux."""
    src = _find_neko_source()
    if src is None:
        return None

    target = SPRITES_DIR / ("aura_neko.ico" if for_windows else "aura_neko_icon.png")
    if not force and target.is_file():
        try:
            if target.stat().st_mtime >= src.stat().st_mtime and target.stat().st_size > 100:
                return target
        except Exception:
            pass

    try:
        from PIL import Image
        with Image.open(src) as im:
            im = im.convert("RGBA")
            w, h = im.size
            side = min(w, h)
            left = max(0, (w - side) // 2)
            crop = im.crop((left, 0, left + side, side))
            if for_windows:
                crop.save(target, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32)])
            else:
                crop.resize((256, 256), Image.Resampling.LANCZOS).save(target, format="PNG")
        return target
    except Exception:
        pass

    # Фоллбэк без Pillow: создаём валидный PNG-inside-ICO через PyQt6
    try:
        from PyQt6.QtCore import QBuffer, QIODevice, Qt
        from PyQt6.QtGui import QImage
        import struct

        img = QImage(str(src))
        if not img.isNull():
            side = min(img.width(), img.height())
            crop = img.copy((img.width() - side) // 2, 0, side, side).scaled(
                256, 256, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            if not for_windows:
                crop.save(str(target), "PNG")
                return target
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            crop.save(buf, "PNG")
            png_bytes = bytes(buf.data())
            buf.close()
            header = struct.pack("<HHH", 0, 1, 1)
            entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png_bytes), 22)
            target.write_bytes(header + entry + png_bytes)
            return target
    except Exception:
        pass

    return src


def get_app_icon_path() -> Path | None:
    """Возвращает путь к актуальной иконке приложения (для QApplication.setWindowIcon)."""
    icon = _build_desktop_icon(for_windows=IS_WINDOWS, force=False)
    if icon and icon.is_file():
        return icon
    return _find_neko_source()


def _get_windows_desktop_dir() -> Path:
    r"""Определяет реальную папку Рабочего стола на Windows (включая OneDrive\Desktop и локализованные пути)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
            p = Path(buf.value)
            if p.is_dir():
                return p
    except Exception:
        pass

    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            val, _ = winreg.QueryValueEx(key, "Desktop")
            expanded = Path(os.path.expandvars(str(val)))
            if expanded.is_dir():
                return expanded
    except Exception:
        pass

    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    for cand in (
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "Рабочий стол",
        home / "Desktop",
        home / "Рабочий стол",
    ):
        if cand.is_dir():
            return cand
    return home / "Desktop"


def _get_linux_desktop_dir() -> Path | None:
    for dname in ("Рабочий стол", "Desktop"):
        desk = Path.home() / dname
        if desk.is_dir():
            return desk
    return None


def _ps_escape(val: str) -> str:
    return val.replace("'", "''")


def create_desktop_shortcut(force_icon: bool = False) -> tuple[bool, str]:
    """Создаёт или обновляет ярлык запуска AURA на Рабочем столе и в меню приложений (Windows и Linux)."""
    main_py = (BASE_DIR / "main.py").resolve()
    icon = _build_desktop_icon(for_windows=IS_WINDOWS, force=force_icon)

    if IS_WINDOWS:
        try:
            venv_pyw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
            venv_py = BASE_DIR / ".venv" / "Scripts" / "python.exe"
            sys_py = Path(sys.executable)
            sys_pyw = sys_py.with_name("pythonw.exe")
            if venv_pyw.is_file():
                exe_py = venv_pyw
            elif sys_pyw.is_file():
                exe_py = sys_pyw
            elif venv_py.is_file():
                exe_py = venv_py
            else:
                exe_py = sys_py

            desktop = _get_windows_desktop_dir()
            desktop.mkdir(parents=True, exist_ok=True)
            lnk_path = desktop / f"AURA {APP_VERSION}.lnk"

            # Удаляем устаревшие ярлыки прошлых версий (например AURA 5.9.lnk)
            for old_lnk in desktop.glob("AURA*.lnk"):
                if old_lnk.resolve() != lnk_path.resolve():
                    try:
                        old_lnk.unlink(missing_ok=True)
                    except Exception:
                        pass

            ps_lines = [
                "$ws = New-Object -ComObject WScript.Shell",
                f"$s = $ws.CreateShortcut('{_ps_escape(str(lnk_path))}')",
                f"$s.TargetPath = '{_ps_escape(str(exe_py))}'",
                f"$s.Arguments = '\"{_ps_escape(str(main_py))}\"'",
                f"$s.WorkingDirectory = '{_ps_escape(str(BASE_DIR.resolve()))}'",
                f"$s.Description = 'AURA {APP_VERSION} Desktop AI Assistant'",
            ]
            if icon and icon.is_file() and icon.suffix.lower() == ".ico":
                ps_lines.append(f"$s.IconLocation = '{_ps_escape(str(icon.resolve()))},0'")
            ps_lines.append("$s.Save()")
            ps_script = "; ".join(ps_lines)

            encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            res = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            if lnk_path.is_file():
                return True, f"Ярлык «AURA {APP_VERSION}» обновлён на Рабочем столе: {lnk_path}"
            err = (res.stderr or res.stdout or "Неизвестная ошибка PowerShell").strip()
            return False, f"PowerShell не создал ярлык ({lnk_path}): {err[:220]}"
        except Exception as e:
            return False, f"Не удалось создать ярлык на Windows: {e}"

    # Linux (.desktop в меню приложений + на Рабочем столе, с StartupWMClass=aura для GNOME/KDE Dock!)
    try:
        venv_py = BASE_DIR / ".venv" / "bin" / "python"
        exe_py = venv_py if venv_py.is_file() else Path(sys.executable)
        desktop_content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name=AURA {APP_VERSION}\n"
            "Comment=Modular Desktop AI Assistant\n"
            f"Exec={exe_py} {main_py}\n"
            f"Path={BASE_DIR}\n"
            + (f"Icon={icon}\n" if icon else "")
            + "Terminal=false\n"
            "StartupNotify=true\n"
            "StartupWMClass=aura\n"
            "Categories=Utility;Application;\n"
        )

        app_dir = Path.home() / ".local" / "share" / "applications"
        app_dir.mkdir(parents=True, exist_ok=True)
        app_entry = app_dir / "aura.desktop"
        app_entry.write_text(desktop_content, encoding="utf-8")
        app_entry.chmod(0o755)

        desk = _get_linux_desktop_dir()
        if desk is not None:
            desk_file = desk / "AURA.desktop"
            desk_file.write_text(desktop_content, encoding="utf-8")
            desk_file.chmod(0o755)
            if shutil.which("gio"):
                subprocess.run(
                    ["gio", "set", str(desk_file), "metadata::trusted", "true"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )

        return True, f"Ярлык «AURA {APP_VERSION}» обновлён на Рабочем столе и в меню приложений!"
    except Exception as e:
        return False, f"Не удалось создать .desktop ярлык: {e}"


def _shortcut_needs_update() -> bool:
    """Проверяет, устарела ли иконка / версия / StartupWMClass на Рабочем столе или в меню приложений."""
    src = _find_neko_source()
    icon_target = SPRITES_DIR / ("aura_neko.ico" if IS_WINDOWS else "aura_neko_icon.png")
    if src is not None:
        if not icon_target.is_file():
            return True
        try:
            if icon_target.stat().st_mtime < src.stat().st_mtime:
                return True
        except Exception:
            return True

    if IS_WINDOWS:
        desktop = _get_windows_desktop_dir()
        expected = desktop / f"AURA {APP_VERSION}.lnk"
        if not expected.is_file():
            return True
        for old_lnk in desktop.glob("AURA*.lnk"):
            if old_lnk.name != expected.name:
                return True
        return False

    # Linux
    app_entry = Path.home() / ".local" / "share" / "applications" / "aura.desktop"
    desk = _get_linux_desktop_dir()
    desk_entry = (desk / "AURA.desktop") if desk else None

    for entry in (app_entry, desk_entry):
        if entry is None:
            continue
        if not entry.is_file():
            return True
        try:
            txt = entry.read_text(encoding="utf-8", errors="ignore")
            if f"Name=AURA {APP_VERSION}" not in txt:
                return True
            if "StartupWMClass=aura" not in txt:
                return True
            if str(icon_target) not in txt:
                return True
        except Exception:
            return True
    return False


def sync_desktop_shortcut_on_startup() -> None:
    """Вызывается при каждом запуске AURA: в фоне проверяет и обновляет иконку и ярлык после обновлений."""
    def _bg() -> None:
        try:
            if _shortcut_needs_update():
                ok, msg = create_desktop_shortcut(force_icon=True)
                print(f"[Shortcut] Автообновление ярлыка: {'OK' if ok else 'ERR'} — {msg}")
        except Exception as e:
            print(f"[Shortcut] Ошибка автопроверки ярлыка: {e}")

    threading.Thread(target=_bg, daemon=True).start()
