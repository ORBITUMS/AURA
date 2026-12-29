"""[Утилита] Создание ярлыка AURA на Рабочем столе (Windows .lnk/.vbs без консоли и Linux .desktop) с иконкой neko.png."""

import os
from pathlib import Path
import subprocess
import sys

from config import APP_VERSION, BASE_DIR, SPRITES_DIR

IS_WINDOWS = sys.platform == "win32"


def _find_neko_source() -> Path | None:
    for name in ("neko.png", "icon.png", "love.png", "happy.png", "neutral.png"):
        p = SPRITES_DIR / name
        if p.is_file():
            return p
    return None


def _build_desktop_icon(for_windows: bool) -> Path | None:
    """Готовит квадратную иконку с лицом neko.png: .ico для Windows и .png для Linux."""
    src = _find_neko_source()
    if src is None:
        return None

    target = SPRITES_DIR / ("aura_neko.ico" if for_windows else "aura_neko_icon.png")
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
        # Фоллбэк: если Pillow не установлен — отдаём исходный neko.png (на Linux работает напрямую)
        return src


def create_desktop_shortcut() -> tuple[bool, str]:
    """Создаёт аккуратный ярлык запуска AURA на Рабочем столе (Windows и Linux) с аватаркой neko.png."""
    main_py = (BASE_DIR / "main.py").resolve()
    icon = _build_desktop_icon(for_windows=IS_WINDOWS)

    if IS_WINDOWS:
        try:
            venv_pyw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
            exe_py = venv_pyw if venv_pyw.is_file() else Path(sys.executable)
            vbs_path = BASE_DIR / "Launch_AURA.vbs"
            vbs_code = (
                'Set WshShell = CreateObject("WScript.Shell")\n'
                f'WshShell.CurrentDirectory = "{BASE_DIR}"\n'
                f'WshShell.Run """{exe_py}"" ""{main_py}""", 0, False\n'
            )
            vbs_path.write_text(vbs_code, encoding="utf-8")

            desktop = Path.home() / "Desktop"
            if not desktop.is_dir():
                desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
            lnk_path = desktop / f"AURA {APP_VERSION}.lnk"
            ico_line = f'$s.IconLocation = "{icon}"; ' if (icon and icon.suffix.lower() == ".ico") else ""
            ps_cmd = (
                f'$ws = New-Object -ComObject WScript.Shell; '
                f'$s = $ws.CreateShortcut("{lnk_path}"); '
                f'$s.TargetPath = "{vbs_path}"; '
                f'$s.WorkingDirectory = "{BASE_DIR}"; '
                f'{ico_line}'
                f'$s.Save()'
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            return True, f"Ярлык «AURA {APP_VERSION}» создан на Рабочем столе (Windows, иконка neko)!"
        except Exception as e:
            return False, f"Не удалось создать ярлык на Windows: {e}"

    # Linux (.desktop на Рабочем столе + в меню приложений)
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
            "Categories=Utility;Application;\n"
        )

        app_dir = Path.home() / ".local" / "share" / "applications"
        app_dir.mkdir(parents=True, exist_ok=True)
        app_entry = app_dir / "aura.desktop"
        app_entry.write_text(desktop_content, encoding="utf-8")
        app_entry.chmod(0o755)

        for dname in ("Рабочий стол", "Desktop"):
            desk = Path.home() / dname
            if desk.is_dir():
                desk_file = desk / "AURA.desktop"
                desk_file.write_text(desktop_content, encoding="utf-8")
                desk_file.chmod(0o755)
                break

        return True, f"Ярлык «AURA {APP_VERSION}» создан на Рабочем столе и в меню приложений (иконка neko)!"
    except Exception as e:
        return False, f"Не удалось создать .desktop ярлык: {e}"
