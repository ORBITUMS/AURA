"""Интерактивный установщик AURA 5.9:
- Использует быстрый менеджер uv + pyproject.toml (если uv установлен) или стандартный venv + pip.
- Поддерживает группы зависимостей: базовая, [desktop], [voice], [rvc].
- Определяет ОС (Ubuntu X11/Wayland или Windows), проверяет ffmpeg/mpv и ставит Chromium для Patchright."""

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


def _install_with_uv(uv_bin: str, include_rvc: bool, include_voice: bool) -> Path:
    extras = ["desktop"]
    if include_voice:
        extras.append("voice")
    if include_rvc:
        extras.append("rvc")

    venv_dir = BASE_DIR / ".venv"
    venv_py = venv_dir / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")

    if not venv_py.is_file():
        print("[uv] Создаю .venv (Python 3.12)...")
        rc = run_cmd([uv_bin, "venv", "--python", "3.12", str(venv_dir)])
        if rc != 0:
            run_cmd([uv_bin, "venv", str(venv_dir)], check=True)

    if IS_WINDOWS and include_rvc:
        print("[uv/Windows] Ставлю готовый pyworld-prebuilt (без MS C++ Build Tools)...")
        run_cmd([uv_bin, "pip", "install", "--python", str(venv_py), "pyworld-prebuilt"])

    extras_spec = f".[{','.join(extras)}]"
    print(f"[uv] Устанавливаю зависимости {extras_spec} из pyproject.toml...")
    rc = run_cmd([uv_bin, "pip", "install", "--python", str(venv_py), "-e", extras_spec])
    if rc != 0:
        print("[uv] Пробую установку базовых + desktop зависимостей без опциональных сбоев...")
        run_cmd([uv_bin, "pip", "install", "--python", str(venv_py), "-e", ".[desktop]"])
        if include_voice:
            run_cmd([uv_bin, "pip", "install", "--python", str(venv_py), "SpeechRecognition", "PyAudio"])
    return venv_py


def _install_with_pip(include_rvc: bool, include_voice: bool) -> Path:
    venv_dir = BASE_DIR / ".venv"
    venv_py = venv_dir / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    if not venv_py.is_file():
        print("[Venv] Создаю виртуальное окружение .venv...")
        run_cmd([sys.executable, "-m", "venv", str(venv_dir)], check=True)

    run_cmd([str(venv_py), "-m", "pip", "install", "--upgrade", "pip>=24", "setuptools<=80.6.0"])
    if IS_WINDOWS and include_rvc:
        print("[Windows] Ставлю готовый pyworld-prebuilt (без MS C++ Build Tools)...")
        run_cmd([str(venv_py), "-m", "pip", "install", "pyworld-prebuilt"])

    req = BASE_DIR / "requirements.txt"
    if req.is_file():
        run_cmd([str(venv_py), "-m", "pip", "install", "-r", str(req)])

    extra_pkgs = []
    if include_voice:
        extra_pkgs.extend(["SpeechRecognition", "PyAudio"])
    if not IS_WINDOWS:
        extra_pkgs.append("pynput")
    if extra_pkgs:
        run_cmd([str(venv_py), "-m", "pip", "install", *extra_pkgs])

    if include_rvc:
        print("[PyTorch] Ставлю CPU-версию torch/torchvision/torchaudio...")
        run_cmd([
            str(venv_py), "-m", "pip", "install", "--force-reinstall", "--no-deps",
            "torch", "torchvision", "torchaudio",
            "--index-url", "https://download.pytorch.org/whl/cpu",
        ])
    return venv_py


def main() -> int:
    print("=" * 60)
    print("  AURA 5.9 — Автоматический установщик зависимостей")
    print("=" * 60)

    os_name = "Windows" if IS_WINDOWS else f"Linux ({os.environ.get('XDG_SESSION_TYPE', 'X11')})"
    print(f"[OS] Определена система: {os_name}")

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

    ans_voice = input("Установить голосовой ввод (микрофон: SpeechRecognition + PyAudio)? [Y/n]: ").strip().lower()
    include_voice = ans_voice in ("", "y", "yes", "д", "да")

    ans_rvc = input("Установить локальную озвучку Silero + RVC (PyTorch CPU)? [Y/n]: ").strip().lower()
    include_rvc = ans_rvc in ("", "y", "yes", "д", "да")

    uv_bin = shutil.which("uv")
    if uv_bin and (BASE_DIR / "pyproject.toml").is_file():
        print(f"[Installer] Найден uv ({uv_bin}) — быстрая установка через pyproject.toml!")
        venv_py = _install_with_uv(uv_bin, include_rvc=include_rvc, include_voice=include_voice)
    else:
        if not uv_bin:
            print("[Hint] Совет: установи uv (pip install uv) для мгновенной установки в 1 команду.")
        venv_py = _install_with_pip(include_rvc=include_rvc, include_voice=include_voice)

    print("[Browser] Устанавливаю Chromium для Patchright...")
    run_cmd([str(venv_py), "-m", "patchright", "install", "chromium"])

    if not IS_WINDOWS and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        print("\n[Wayland] Для кликов мышью через ydotool выполни один раз:")
        print("  sudo usermod -aG input $USER")
        print('  echo \'KERNEL=="uinput", GROUP="input", MODE="0660"\' | sudo tee /etc/udev/rules.d/99-uinput.rules')
        print("  sudo udevadm control --reload-rules && sudo udevadm trigger")

    print("\nГотово! Запуск AURA 5.9:")
    print(f"  {venv_py} {BASE_DIR / 'main.py'}")
    print(f"  (Тестовый режим без браузера: {venv_py} {BASE_DIR / 'main.py'} --mock)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
