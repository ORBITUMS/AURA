"""AURA Sync GUI (alias: pop) — автономный локальный переносчик файлов из Загрузок в AURA.

Приятная утилита для быстрого обновления файлов проекта вручную:
- По умолчанию поля путей («Откуда» и «Куда») пустые — каждый пользователь один раз выбирает свои папки.
- Выбранные пути сохраняются в aura_sync_config.json рядом со скриптом.
- Поддерживает манифест sync_map.json (автоматически подхватывает из Загрузок) + автоскан папок проекта.
- Умеет обновлять сам себя (aura_sync_gui.py) прямо во время работы с перезапуском (--autorun).
- Проверяет Python-файлы через py_compile до копирования и при желании очищает перенесённые копии из Загрузок.
"""

import json
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys

SELF_FILE = Path(__file__).resolve()
SCRIPT_DIR = SELF_FILE.parent
CONFIG_FILE = SCRIPT_DIR / "aura_sync_config.json"

# Если скрипт запустили системным python3 без PyQt6 — пробуем .venv рядом со скриптом
try:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import (
        QApplication,
        QCheckBox,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    venv_candidates = (
        SCRIPT_DIR / ".venv" / "bin" / "python",
        SCRIPT_DIR / ".venv" / "Scripts" / "python.exe",
    )
    for venv_py in venv_candidates:
        if venv_py.is_file() and Path(sys.executable).resolve() != venv_py.resolve():
            os.execv(str(venv_py), [str(venv_py), str(SELF_FILE), *sys.argv[1:]])
    print("[AURA Sync] Ошибка: PyQt6 не найден. Запускай через .venv/bin/python или установи PyQt6.")
    sys.exit(1)

DEFAULT_FILE_MAP: dict[str, str] = {
    "config.py": "config.py",
    "main.py": "main.py",
    "AGENT.json": "AGENT.json",
    "AGENTS.md": "AGENTS.md",
    "README.md": "README.md",
    "sync_map.json": "sync_map.json",
    "aura_sync_gui.py": "aura_sync_gui.py",
    "deepseek_client.py": "core/deepseek_client.py",
    "event_bus.py": "core/event_bus.py",
    "logger.py": "core/logger.py",
    "memory.py": "core/memory.py",
    "module_manager.py": "core/module_manager.py",
    "prompts.py": "core/prompts.py",
    "quick_router.py": "core/quick_router.py",
    "reaction_sounds.py": "core/reaction_sounds.py",
    "settings.py": "core/settings.py",
    "system_control.py": "core/system_control.py",
    "telegram_web.py": "core/telegram_web.py",
    "tts.py": "core/tts.py",
    "tts_cache.py": "core/tts_cache.py",
    "api_llm.py": "modules/api_llm.py",
    "auto_updater.py": "modules/auto_updater.py",
    "eye_care.py": "modules/eye_care.py",
    "file_manager.py": "modules/file_manager.py",
    "game_blackjack.py": "modules/game_blackjack.py",
    "game_pingpong.py": "modules/game_pingpong.py",
    "global_hotkey.py": "modules/global_hotkey.py",
    "idle_chat.py": "modules/idle_chat.py",
    "letter_swap.py": "modules/letter_swap.py",
    "memology.py": "modules/memology.py",
    "obsidian_sync.py": "modules/obsidian_sync.py",
    "resource_monitor.py": "modules/resource_monitor.py",
    "scenarios.py": "modules/scenarios.py",
    "screen_control.py": "modules/screen_control.py",
    "second_brain.py": "modules/second_brain.py",
    "soundcloud.py": "modules/soundcloud.py",
    "tg_files.py": "modules/tg_files.py",
    "tg_full_history.py": "modules/tg_full_history.py",
    "tg_voice.py": "modules/tg_voice.py",
    "tg_watcher.py": "modules/tg_watcher.py",
    "timers_notes.py": "modules/timers_notes.py",
    "voice_input.py": "modules/voice_input.py",
    "wedding.py": "modules/wedding.py",
    "window_control.py": "modules/window_control.py",
    "guide_window.py": "ui/guide_window.py",
    "long_text_panel.py": "ui/long_text_panel.py",
    "overlay.py": "ui/overlay.py",
    "settings_window.py": "ui/settings_window.py",
    "setup_wizard.py": "ui/setup_wizard.py",
    "soundcloud_widget.py": "ui/soundcloud_widget.py",
    "vn_chat_box.py": "ui/vn_chat_box.py",
}


def load_sync_config() -> dict:
    """По умолчанию пути пустые, чтобы каждый пользователь задал свои."""
    cfg = {
        "downloads_dir": "",
        "project_dir": "",
        "delete_from_downloads": True,
    }
    if CONFIG_FILE.is_file():
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("downloads_dir"), str):
                    cfg["downloads_dir"] = raw["downloads_dir"].strip()
                if isinstance(raw.get("project_dir"), str):
                    cfg["project_dir"] = raw["project_dir"].strip()
                if "delete_from_downloads" in raw:
                    cfg["delete_from_downloads"] = bool(raw["delete_from_downloads"])
        except Exception:
            pass
    return cfg


def save_sync_config(downloads_dir: str, project_dir: str, delete_from_downloads: bool) -> None:
    dl_clean = downloads_dir.strip()
    pr_clean = project_dir.strip()
    data = {
        "downloads_dir": str(Path(dl_clean).expanduser()) if dl_clean else "",
        "project_dir": str(Path(pr_clean).expanduser()) if pr_clean else "",
        "delete_from_downloads": bool(delete_from_downloads),
    }
    try:
        CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def find_matching_downloads(downloads_dir: Path, base_name: str) -> list[Path]:
    """Возвращает все версии файла в Загрузках (base, base_1, base (1)...) от самой новой к старой."""
    if not downloads_dir.is_dir():
        return []
    p_base = Path(base_name)
    stem, ext = p_base.stem, p_base.suffix
    pattern = re.compile(rf"^{re.escape(stem)}(?:_\d+|\s*\(\d+\))?{re.escape(ext)}$")
    matches = [f for f in downloads_dir.iterdir() if f.is_file() and pattern.match(f.name)]
    matches.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return matches


def discover_project_files(project_dir: Path) -> dict[str, str]:
    """Автоматически сканирует корень, core/, modules/, ui/ в проекте."""
    discovered: dict[str, str] = {}
    if not project_dir.is_dir():
        return discovered

    scan_dirs = [
        (project_dir, ""),
        (project_dir / "core", "core"),
        (project_dir / "modules", "modules"),
        (project_dir / "ui", "ui"),
    ]
    allowed_exts = {".py", ".json", ".md", ".txt"}
    for folder, rel_prefix in scan_dirs:
        if not folder.is_dir():
            continue
        for item in folder.iterdir():
            if not item.is_file() or item.name.startswith("__"):
                continue
            if item.suffix.lower() not in allowed_exts:
                continue
            rel = f"{rel_prefix}/{item.name}" if rel_prefix else item.name
            discovered.setdefault(item.name, rel)
    return discovered


def ingest_manifest_from_downloads(
    downloads_dir: Path, project_dir: Path, delete_after: bool
) -> tuple[dict[str, str], str, int]:
    """
    Собирает карту раскладки из 3 источников:
    1) Автоскан существующих файлов проекта
    2) Встроенная DEFAULT_FILE_MAP
    3) Манифест sync_map.json (если свежий лежит в Загрузках — обновляет его в проекте).
    """
    manifest_dst = project_dir / "sync_map.json"
    info_msg = ""
    deleted_manifests = 0

    dl_manifests = find_matching_downloads(downloads_dir, "sync_map.json")
    if dl_manifests:
        newest = dl_manifests[0]
        try:
            raw = json.loads(newest.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("file_map"), dict):
                manifest_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(newest, manifest_dst)
                info_msg = f"[MANIFEST] Обновлён sync_map.json из {newest.name} ({len(raw['file_map'])} правил)"
                if delete_after:
                    for old_m in dl_manifests:
                        try:
                            old_m.unlink(missing_ok=True)
                            deleted_manifests += 1
                        except Exception:
                            pass
        except Exception as e:
            info_msg = f"[MANIFEST WARN] Не удалось прочитать {newest.name}: {e}"

    merged = discover_project_files(project_dir)
    merged.update(DEFAULT_FILE_MAP)

    if manifest_dst.is_file():
        try:
            saved = json.loads(manifest_dst.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and isinstance(saved.get("file_map"), dict):
                for k, v in saved["file_map"].items():
                    if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                        merged[k.strip()] = v.strip()
        except Exception as e:
            if not info_msg:
                info_msg = f"[MANIFEST WARN] Ошибка чтения {manifest_dst.name}: {e}"

    return merged, info_msg, deleted_manifests


class AuraSyncWindow(QWidget):
    def __init__(self, autorun: bool = False):
        super().__init__()
        self._cfg = load_sync_config()
        self.setWindowTitle("AURA Sync — Перенос файлов из Загрузок")
        self.resize(650, 480)
        self.setStyleSheet(
            """
            QWidget { background-color: #1A181E; color: #F5F5F7; font-family: 'Segoe UI', 'Ubuntu', sans-serif; }
            QLineEdit {
                background-color: #241F29; color: #FFFFFF;
                border: 1px solid rgba(255,174,212,65); border-radius: 8px;
                padding: 6px 10px; font-size: 12px;
            }
            QLineEdit:focus { border: 1.5px solid #FF85B6; }
            QPushButton#PickBtn {
                background-color: #342B3D; color: #FFD1E6;
                border: 1px solid rgba(255,174,212,75); border-radius: 8px;
                padding: 6px 12px; font-size: 12px; font-weight: 600;
            }
            QPushButton#PickBtn:hover { background-color: #483856; color: #FFFFFF; }
            QPushButton#SyncBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5C9E, stop:1 #FF85B6);
                color: #FFFFFF; border: none; border-radius: 12px; padding: 12px 18px;
                font-size: 14px; font-weight: 700;
            }
            QPushButton#SyncBtn:hover { background: #FF6FA8; }
            QCheckBox { color: #FFD1E6; font-size: 12.5px; spacing: 8px; }
            QPlainTextEdit {
                background-color: #241F29; color: #FFE4F0; border: 1px solid rgba(255,174,212,65);
                border-radius: 10px; padding: 8px; font-family: 'JetBrains Mono', monospace; font-size: 12px;
            }
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(9)

        # Путь: Откуда (Загрузки)
        dl_row = QHBoxLayout()
        dl_lbl = QLabel("Откуда:")
        dl_lbl.setFixedWidth(62)
        dl_lbl.setStyleSheet("color: #FFB3D4; font-size: 12px; font-weight: 600;")
        self._dl_edit = QLineEdit(self._cfg["downloads_dir"])
        self._dl_edit.setPlaceholderText("Выбери папку Загрузок…")
        self._dl_edit.textChanged.connect(self._persist_paths)
        dl_pick = QPushButton("Выбрать…")
        dl_pick.setObjectName("PickBtn")
        dl_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        dl_pick.clicked.connect(self._pick_downloads)
        dl_row.addWidget(dl_lbl)
        dl_row.addWidget(self._dl_edit, stretch=1)
        dl_row.addWidget(dl_pick)
        lay.addLayout(dl_row)

        # Путь: Куда (Папка проекта AURA)
        pr_row = QHBoxLayout()
        pr_lbl = QLabel("Куда:")
        pr_lbl.setFixedWidth(62)
        pr_lbl.setStyleSheet("color: #FFB3D4; font-size: 12px; font-weight: 600;")
        self._pr_edit = QLineEdit(self._cfg["project_dir"])
        self._pr_edit.setPlaceholderText("Выбери папку проекта AURA…")
        self._pr_edit.textChanged.connect(self._persist_paths)
        pr_pick = QPushButton("Выбрать…")
        pr_pick.setObjectName("PickBtn")
        pr_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pr_pick.clicked.connect(self._pick_project)
        pr_row.addWidget(pr_lbl)
        pr_row.addWidget(self._pr_edit, stretch=1)
        pr_row.addWidget(pr_pick)
        lay.addLayout(pr_row)

        self._del_cb = QCheckBox("Удалять перенесённые и старые дубли этих файлов из Загрузок")
        self._del_cb.setChecked(bool(self._cfg["delete_from_downloads"]))
        self._del_cb.toggled.connect(self._persist_paths)
        lay.addWidget(self._del_cb)

        self._btn = QPushButton("Взять файлы из Загрузок и закинуть в AURA →")
        self._btn.setObjectName("SyncBtn")
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(self._run_sync)
        lay.addWidget(self._btn)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setPlainText(
            "Укажи папки «Откуда» (Загрузки) и «Куда» (папка AURA) и нажми кнопку выше.\n"
            "• Пути сохранятся автоматически в aura_sync_config.json.\n"
            "• Новые файлы подхватываются через sync_map.json + автоскан проекта.\n"
            "• Если в Загрузках есть свежий aura_sync_gui.py — утилита обновит саму себя и перезапустится."
        )
        lay.addWidget(self._log, stretch=1)

        if autorun:
            QTimer.singleShot(180, self._run_sync)

    def _persist_paths(self) -> None:
        save_sync_config(
            self._dl_edit.text().strip(),
            self._pr_edit.text().strip(),
            self._del_cb.isChecked(),
        )

    def _pick_downloads(self) -> None:
        start_dir = self._dl_edit.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Выбери папку Загрузок", start_dir)
        if chosen:
            self._dl_edit.setText(chosen)

    def _pick_project(self) -> None:
        start_dir = self._pr_edit.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Выбери папку проекта AURA", start_dir)
        if chosen:
            self._pr_edit.setText(chosen)

    def _try_self_update(self, downloads_dir: Path, project_dir: Path, delete_after: bool) -> bool:
        """Обновляет aura_sync_gui.py прямо во время работы и перезапускает с --autorun."""
        matches = find_matching_downloads(downloads_dir, "aura_sync_gui.py")
        if not matches:
            return False

        newest = matches[0]
        target = project_dir / "aura_sync_gui.py"
        try:
            py_compile.compile(str(newest), doraise=True)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".py.tmp")
            shutil.copy2(newest, tmp)
            os.replace(tmp, target)

            if delete_after:
                for old_f in matches:
                    try:
                        old_f.unlink(missing_ok=True)
                    except Exception:
                        pass

            self._log.appendPlainText(
                f"[SELF-UPDATE] Обновила саму себя из {newest.name}! Перезапускаюсь для переноса остальных файлов…"
            )
            QApplication.processEvents()

            subprocess.Popen([sys.executable, str(target), "--autorun"])
            QTimer.singleShot(250, QApplication.quit)
            return True
        except Exception as e:
            self._log.appendPlainText(f"[SELF-UPDATE ERR] Не удалось обновить aura_sync_gui.py: {e}")
            return False

    def _run_sync(self) -> None:
        self._log.clear()
        try:
            dl_raw = self._dl_edit.text().strip()
            pr_raw = self._pr_edit.text().strip()
            delete_after = self._del_cb.isChecked()
            self._persist_paths()

            if not dl_raw or not pr_raw:
                self._log.appendPlainText("[WARN] Сначала выбери обе папки: «Откуда» и «Куда».")
                return

            downloads_dir = Path(dl_raw).expanduser()
            project_dir = Path(pr_raw).expanduser()

            if not downloads_dir.is_dir():
                self._log.appendPlainText(f"[WARN] Папка Загрузок не найдена: {downloads_dir}")
                return
            if not project_dir.is_dir():
                self._log.appendPlainText(f"[WARN] Папка проекта не найдена: {project_dir}")
                return

            if self._try_self_update(downloads_dir, project_dir, delete_after):
                return

            file_map, manifest_msg, deleted_cnt = ingest_manifest_from_downloads(
                downloads_dir, project_dir, delete_after
            )
            if manifest_msg:
                self._log.appendPlainText(manifest_msg)

            copied = 0
            errors = 0

            for base_name, rel_dst in file_map.items():
                if base_name in ("sync_map.json", "aura_sync_gui.py"):
                    continue
                matches = find_matching_downloads(downloads_dir, base_name)
                if not matches:
                    continue

                newest = matches[0]
                dst = project_dir / rel_dst
                try:
                    if dst.suffix == ".py":
                        py_compile.compile(str(newest), doraise=True)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(newest, dst)
                    self._log.appendPlainText(f"[OK] {newest.name}  ->  {rel_dst}")
                    copied += 1

                    if delete_after:
                        for old_f in matches:
                            try:
                                old_f.unlink(missing_ok=True)
                                deleted_cnt += 1
                            except Exception as e_del:
                                self._log.appendPlainText(f"  [WARN] не удалось удалить {old_f.name}: {e_del}")
                except Exception as e:
                    self._log.appendPlainText(f"[ERR] {newest.name} -> {rel_dst}: {e}")
                    errors += 1

            if copied == 0 and errors == 0 and not manifest_msg:
                self._log.appendPlainText("Новых файлов AURA в Загрузках сейчас нет — всё чисто!")
            else:
                self._log.appendPlainText(
                    f"\nГотово! Обновлено: {copied} | Удалено из Загрузок: {deleted_cnt} | Ошибок: {errors}"
                )
        except Exception as e:
            self._log.appendPlainText(f"[ERR] Неожиданная ошибка: {e}")


def main() -> int:
    args = sys.argv[1:]
    # По умолчанию отвязываемся от терминала, чтобы `pop` сразу возвращал консоль свободной
    if "--detached" not in args and "--fg" not in args and "--autorun" not in args:
        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([sys.executable, str(SELF_FILE), "--detached", *args], **kwargs)
        return 0

    autorun = "--autorun" in args
    app = QApplication(sys.argv)
    w = AuraSyncWindow(autorun=autorun)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
