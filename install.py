"""Интерактивный установщик AURA: определяет ОС (Ubuntu X11/Wayland или Windows),
проверяет системные утилиты (ffmpeg, mpv), ставит зависимости (включая pyworld-prebuilt на Windows)
и подсказывает права uinput для Wayland."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

BASE_DIR = Path(__file__).resolve().parent
IS_WINDOWS = sys.platform == "win32"


def run_cmd(cmd: list[str], check: bool = False) -> int:
    print(f"  > {' '.join(cmd)}")
    res = subprocess.run(cmd, check=check)
    return res.returncode


def main() -> int:
    print("=" * 60)
    print("  AURA — Автоматический установщик зависимостей")
    print("=" * 60)

    os_name = "Windows" if IS_WINDOWS else f"Linux ({os.environ.get('XDG_SESSION_TYPE', 'X11')})"
    print(f"[OS] Определена система: {os_name}")

    # 1. Проверка системных утилит
    for tool in ("ffmpeg", "mpv"):
        found = shutil.which(tool)
        print(f"[Check] {tool}: {'OK (' + found + ')' if found else 'НЕ НАЙДЕН'}")
        if not found:
            if IS_WINDOWS and shutil.which("winget"):
                pkg = "Gyan.FFmpeg" if tool == "ffmpeg" else "mpv.net"
                ans = input(f"Установить {tool} через winget ({pkg})? [Y/n]: ").strip().lower()
                if ans in ("", "y", "yes", "д", "да"):
                    run_cmd(["winget", "install", pkg])
            elif not IS_WINDOWS:
                print(f"  Подсказка для Linux: sudo apt install -y {tool}")

    # 2. Виртуальное окружение .venv
    venv_dir = BASE_DIR / ".venv"
    venv_py = venv_dir / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    if not venv_py.is_file():
        print("[Venv] Создаю виртуальное окружение .venv...")
        run_cmd([sys.executable, "-m", "venv", str(venv_dir)], check=True)

    # 3. Установка Python-пакетов
    run_cmd([str(venv_py), "-m", "pip", "install", "--upgrade", "pip>=24", "setuptools<=80.6.0"])
    if IS_WINDOWS:
        print("[Windows] Ставлю готовый pyworld-prebuilt (без MS C++ Build Tools)...")
        run_cmd([str(venv_py), "-m", "pip", "install", "pyworld-prebuilt"])

    req = BASE_DIR / "requirements.txt"
    if req.is_file():
        run_cmd([str(venv_py), "-m", "pip", "install", "-r", str(req)])

    extra_pkgs = ["PyAudio"] if IS_WINDOWS else ["PyAudio", "pynput"]
    run_cmd([str(venv_py), "-m", "pip", "install", *extra_pkgs])

    print("[Browser] Устанавливаю Chromium для Patchright...")
    run_cmd([str(venv_py), "-m", "patchright", "install", "chromium"])

    if not IS_WINDOWS and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        print("\n[Wayland] Для кликов мышью через ydotool выполни один раз:")
        print("  sudo usermod -aG input $USER")
        print('  echo \'KERNEL=="uinput", GROUP="input", MODE="0660"\' | sudo tee /etc/udev/rules.d/99-uinput.rules')
        print("  sudo udevadm control --reload-rules && sudo udevadm trigger")

    print("\nГотово! Запуск AURA:")
    print(f"  {venv_py} {BASE_DIR / 'main.py'}")
    print(f"  (Тестовый режим без браузера: {venv_py} {BASE_DIR / 'main.py'} --mock)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
