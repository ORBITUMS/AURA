"""Изолированный системный контроллер AURA 6.0 (музыка, YouTube, SoundCloud, приложения, файлы, Google).

Все внешние плееры и CLI (ffplay, mpv, yt-dlp, playerctl, pactl, приложения) запускаются
в изолированных дочерних сессиях (start_new_session=True на Linux / CREATE_NO_WINDOW на Windows),
с stdin=DEVNULL (где не используется pipe) и явными таймаутами на синхронных вызовах.
"""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

import config
from config import (
    BASE_DIR,
    GOOGLE_AI_SEARCH_URL,
    LOG_FILE,
    MEMORY_FILE,
    MEMORY_OLD_FILE,
    MUSIC_DIR,
    NOTES_FILE,
    RVC_DIR,
    SETTINGS_FILE,
    SPRITES_DIR,
    TIMERS_FILE,
    USER_MODULES_DIR,
    get_slot_file,
)
from core.logger import log_info, log_warn
from core.settings import load_settings, update_settings

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
AUDIO_EXTS = {".mp3", ".ogg", ".wav", ".flac", ".m4a", ".opus"}


def _popen_kwargs(hide_window: bool = True, detached: bool = True) -> dict:
    """Единые параметры изоляции дочерних процессов (Linux: start_new_session, Windows: CREATE_NO_WINDOW)."""
    kwargs: dict = {}
    if IS_WINDOWS:
        if hide_window:
            kwargs["creationflags"] = _CREATE_NO_WINDOW
    elif detached:
        kwargs["start_new_session"] = True
    return kwargs


def _find_binary(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    if not IS_WINDOWS:
        return None

    exe = f"{name}.exe" if not name.lower().endswith(".exe") else name
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    prog_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    user_home = Path.home()

    candidates = [
        local_app / "Microsoft" / "WinGet" / "Links" / exe,
        user_home / "scoop" / "shims" / exe,
        Path(r"C:\ffmpeg\bin") / exe,
        prog_files / "ffmpeg" / "bin" / exe,
        prog_files / "mpv" / exe,
        local_app / "Programs" / "mpv" / exe,
    ]
    for path in candidates:
        if path.is_file():
            return str(path)

    winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
    if winget_pkgs.exists():
        for match in winget_pkgs.rglob(exe):
            if match.is_file():
                return str(match)
    return None


def _set_process_suspended(proc: subprocess.Popen, suspend: bool) -> None:
    if IS_WINDOWS:
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            ntdll = ctypes.windll.ntdll
            handle = kernel32.OpenProcess(0x0800, False, proc.pid)
            if handle:
                try:
                    if suspend:
                        ntdll.NtSuspendProcess(handle)
                    else:
                        ntdll.NtResumeProcess(handle)
                finally:
                    kernel32.CloseHandle(handle)
        except Exception:
            pass
    else:
        sig = signal.SIGSTOP if suspend else signal.SIGCONT
        try:
            os.kill(proc.pid, sig)
        except Exception:
            pass


def _send_win_media_key(action: str) -> tuple[bool, str]:
    vk_map = {
        "play": 0xB3,
        "play-pause": 0xB3,
        "next": 0xB0,
        "previous": 0xB1,
        "stop": 0xB2,
    }
    vk = vk_map.get(action)
    if not vk:
        return False, f"Неизвестное медиа-действие: {action}"
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)
        return True, f"Выполнено в системном плеере ({action})."
    except Exception as e:
        return False, f"Не удалось отправить медиа-клавишу: {e}"


class SystemController:
    def __init__(self):
        self._lock = threading.Lock()
        self._tracks: list[Path] = []
        self._index: int = 0
        self._sc_queue: list[tuple[str, str]] = []
        self._sc_index: int = 0
        self._sc_active: bool = False
        self._sc_fast_fails: int = 0
        self._proc: subprocess.Popen | None = None
        self._yt_proc: subprocess.Popen | None = None
        self._paused: bool = False
        self._mpv_ipc: str = str(Path(tempfile.gettempdir()) / f"aura_mpv_{os.getpid()}.sock")
        self._manual_stop: bool = False

        self._ffplay = _find_binary("ffplay")
        self._mpv = _find_binary("mpv")
        self._playerctl = None if IS_WINDOWS else shutil.which("playerctl")
        self._deno = shutil.which("deno")
        self._node = shutil.which("node")
        self._xdg_open = None if IS_WINDOWS else shutil.which("xdg-open")

        settings = load_settings()
        default_cookies = "" if IS_WINDOWS else getattr(config, "YT_COOKIES_BROWSER", "firefox")
        self.volume = self._clamp_volume(settings.get("music_volume", getattr(config, "MUSIC_VOLUME", 40)))
        self.yt_player = str(settings.get("yt_player", getattr(config, "YT_PLAYER", "ffplay"))).strip().lower()
        self.sc_player = str(settings.get("sc_player", getattr(config, "SC_PLAYER", "auto"))).strip().lower()
        self.yt_audio_only = bool(settings.get("yt_audio_only", getattr(config, "YT_AUDIO_ONLY", False)))
        self.yt_window_size = str(settings.get("yt_window_size", getattr(config, "YT_WINDOW_SIZE", "640x360"))).strip()
        self.yt_cookies_browser = str(settings.get("yt_cookies_browser", default_cookies) or "").strip()

    @staticmethod
    def _clamp_volume(value: int | str) -> int:
        try:
            return max(0, min(100, int(value)))
        except Exception:
            return 40

    # --- Настройки ---

    def _apply_live_volume(self, volume: int) -> None:
        """Меняет громкость прямо во время воспроизведения (SoundCloud, YouTube, музыка)."""
        if not IS_WINDOWS and self._mpv_ipc and Path(self._mpv_ipc).exists():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(0.5)
                    s.connect(self._mpv_ipc)
                    cmd = json.dumps({"command": ["set_property", "volume", int(volume)]}) + "\n"
                    s.sendall(cmd.encode("utf-8"))
                    log_info("Music", f"Живая громкость (mpv IPC) -> {volume}%")
                    return
            except Exception as e:
                log_warn("Music", f"mpv IPC недоступен: {e}")

        if sys.platform.startswith("linux") and self._proc and self._proc.poll() is None:
            pactl = shutil.which("pactl")
            if pactl:
                try:
                    pid_str = str(self._proc.pid)
                    res = subprocess.run(
                        [pactl, "list", "sink-inputs"],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=1.5,
                        check=False,
                    )
                    blocks = res.stdout.split("Sink Input #")[1:]
                    for blk in blocks:
                        sid = blk.splitlines()[0].strip()
                        low_blk = blk.lower()
                        if (
                            f'application.process.id = "{pid_str}"' in blk
                            or 'application.process.binary = "ffplay"' in low_blk
                            or 'application.process.binary = "mpv"' in low_blk
                            or 'application.name = "ffplay"' in low_blk
                        ):
                            subprocess.run(
                                [pactl, "set-sink-input-volume", sid, f"{int(volume)}%"],
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=1.0,
                                check=False,
                            )
                            log_info("Music", f"Живая громкость (pactl #{sid}) -> {volume}%")
                except Exception as e:
                    log_warn("Music", f"pactl ошибка: {e}")

    def set_volume(self, volume: int) -> None:
        self.volume = self._clamp_volume(volume)
        update_settings(music_volume=self.volume)
        self._apply_live_volume(self.volume)
        log_info("Music", f"Громкость: {self.volume}%")

    def set_yt_player(self, player: str) -> None:
        clean = player.strip().lower()
        if clean in ("browser", "ffplay", "mpv"):
            self.yt_player = clean
            update_settings(yt_player=self.yt_player)
            log_info("YouTube", f"Плеер: {self.yt_player}")

    def set_sc_player(self, player: str) -> None:
        clean = player.strip().lower()
        if clean in ("auto", "mpv", "ffplay", "chromium", "browser"):
            self.sc_player = clean
            update_settings(sc_player=self.sc_player)
            log_info("SoundCloud", f"Плеер: {self.sc_player}")

    def set_yt_audio_only(self, audio_only: bool) -> None:
        self.yt_audio_only = bool(audio_only)
        update_settings(yt_audio_only=self.yt_audio_only)
        log_info("YouTube", f"Только звук: {self.yt_audio_only}")

    def set_yt_window_size(self, size: str) -> None:
        self.yt_window_size = size.strip()
        update_settings(yt_window_size=self.yt_window_size)
        log_info("YouTube", f"Размер окна: {self.yt_window_size}")

    def set_yt_cookies_browser(self, browser: str) -> None:
        self.yt_cookies_browser = browser.strip().lower()
        update_settings(yt_cookies_browser=self.yt_cookies_browser)
        log_info("YouTube", f"Куки браузера: {self.yt_cookies_browser or 'выкл'}")

    def _parse_win_size(self) -> tuple[int, int]:
        try:
            w, h = self.yt_window_size.lower().split("x", 1)
            return max(320, int(w)), max(180, int(h))
        except Exception:
            return 640, 360

    def _scan_music(self) -> list[Path]:
        if not MUSIC_DIR.exists():
            return []
        return sorted(
            p for p in MUSIC_DIR.rglob("*")
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS
        )

    def _kill_one(self, proc: subprocess.Popen | None) -> None:
        if proc and proc.poll() is None:
            try:
                if self._paused:
                    _set_process_suspended(proc, suspend=False)
                if not IS_WINDOWS:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    except Exception:
                        proc.terminate()
                else:
                    proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    if not IS_WINDOWS:
                        try:
                            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                        except Exception:
                            proc.kill()
                    else:
                        proc.kill()
                except Exception:
                    pass

    def _kill_proc_locked(self) -> None:
        self._kill_one(self._proc)
        self._kill_one(self._yt_proc)
        self._proc = None
        self._yt_proc = None
        self._paused = False
        if not IS_WINDOWS and self._mpv_ipc:
            try:
                Path(self._mpv_ipc).unlink(missing_ok=True)
            except Exception:
                pass

    def _mpv_ipc_command(self, payload: dict) -> bool:
        if IS_WINDOWS or not self._mpv_ipc or not Path(self._mpv_ipc).exists():
            return False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(0.6)
                s.connect(self._mpv_ipc)
                s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            return True
        except Exception:
            return False

    def _set_pulse_mute_for_aura(self, muted: bool) -> None:
        if IS_WINDOWS or not shutil.which("pactl"):
            return
        try:
            res = subprocess.run(
                ["pactl", "list", "sink-inputs"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if res.returncode != 0:
                return
            flag = "1" if muted else "0"
            for block in res.stdout.split("Sink Input #")[1:]:
                low_blk = block.lower()
                if (
                    'application.process.binary = "ffplay"' in low_blk
                    or 'application.process.binary = "mpv"' in low_blk
                ):
                    sid = block.splitlines()[0].strip()
                    if sid.isdigit():
                        subprocess.run(
                            ["pactl", "set-sink-input-mute", sid, flag],
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=1.0,
                            check=False,
                        )
        except Exception:
            pass

    def _pause_running_locked(self, suspend: bool) -> None:
        if self._mpv_ipc_command({"command": ["set_property", "pause", bool(suspend)]}):
            return
        if suspend:
            self._set_pulse_mute_for_aura(True)
            time.sleep(0.04)
        for p in (self._proc, self._yt_proc):
            if p and p.poll() is None:
                _set_process_suspended(p, suspend=suspend)
        if not suspend:
            time.sleep(0.04)
            self._set_pulse_mute_for_aura(False)

    def _start_track_locked(self) -> tuple[bool, str]:
        if not self._ffplay:
            self._ffplay = _find_binary("ffplay")
        if not self._ffplay:
            return False, "Не найден ffplay (установи ffmpeg и добавь в PATH)."
        if not self._tracks:
            return False, "В папке assets/music пока нет треков."

        self._manual_stop = True
        self._kill_proc_locked()

        self._index %= len(self._tracks)
        track = self._tracks[self._index]
        self._manual_stop = False

        self._proc = subprocess.Popen(
            [
                self._ffplay,
                "-nodisp",
                "-autoexit",
                "-loglevel",
                "quiet",
                "-volume",
                str(self.volume),
                str(track),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **_popen_kwargs(hide_window=True, detached=True),
        )
        proc_ref = self._proc

        def watcher() -> None:
            proc_ref.wait()
            with self._lock:
                if self._proc is proc_ref and not self._manual_stop and self._tracks:
                    self._index = (self._index + 1) % len(self._tracks)
                    self._start_track_locked()

        threading.Thread(target=watcher, daemon=True).start()
        return True, f"Играет: {track.stem}"

    def _run_system_player(self, action: str) -> tuple[bool, str]:
        if IS_WINDOWS:
            return _send_win_media_key(action)
        if not self._playerctl:
            return False, "В папке assets/music нет треков, а playerctl не установлен."
        try:
            res = subprocess.run(
                [self._playerctl, action],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode != 0:
                return False, "Активных системных плееров не найдено."
            return True, f"Выполнено в системном плеере ({action})."
        except subprocess.TimeoutExpired:
            return False, "Таймаут обращения к системному плееру (playerctl)."

    def _open_url(self, url: str) -> None:
        if IS_WINDOWS:
            try:
                os.startfile(url)
                return
            except Exception:
                pass
        elif self._xdg_open:
            subprocess.Popen(
                [self._xdg_open, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(hide_window=True, detached=True),
            )
            return
        webbrowser.open(url)

    def _open_google_ai_search(self, query: str) -> tuple[bool, str]:
        q = query.strip()
        if not q:
            return False, "Не указан поисковый запрос для Google."
        encoded = urllib.parse.quote_plus(q)
        url = GOOGLE_AI_SEARCH_URL.format(query=encoded)
        self._open_url(url)
        return True, f"Открыла Google AI-поиск: {q}"

    def _open_saved_url(self, raw_url: str) -> tuple[bool, str]:
        clean = raw_url.strip().strip("<>\"'«»")
        if not clean:
            return False, "Не указана ссылка для открытия."
        if not re.match(r"^https?://", clean, flags=re.IGNORECASE):
            if "://" in clean:
                return False, "Можно открывать только веб-ссылки (http/https)."
            clean = "https://" + clean
        parsed = urllib.parse.urlparse(clean)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return False, f"Некорректная ссылка: {raw_url}"
        self._open_url(clean)
        return True, f"Открыла ссылку: {clean}"

    def _open_path_native(self, target: Path) -> None:
        if IS_WINDOWS:
            os.startfile(str(target))
        elif sys.platform == "darwin":
            subprocess.Popen(
                ["open", str(target)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(hide_window=True, detached=True),
            )
        elif self._xdg_open:
            subprocess.Popen(
                [self._xdg_open, str(target)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(hide_window=True, detached=True),
            )
        else:
            webbrowser.open(target.resolve().as_uri())

    def _resolve_file_target(self, raw_target: str) -> Path | None:
        clean = raw_target.strip().strip("\"'«»<>")
        if not clean:
            return None

        low = clean.lower()
        builtin_aliases: dict[str, Path] = {
            "memory": get_slot_file("memory.json"),
            "memory.json": get_slot_file("memory.json"),
            "память": get_slot_file("memory.json"),
            "своя память": get_slot_file("memory.json"),
            "свою память": get_slot_file("memory.json"),
            "мемори": MEMORY_FILE,
            "memory_old": MEMORY_OLD_FILE,
            "memory_old.json": MEMORY_OLD_FILE,
            "old memory": MEMORY_OLD_FILE,
            "архив памяти": MEMORY_OLD_FILE,
            "старая память": MEMORY_OLD_FILE,
            "notes": get_slot_file("notes.json"),
            "notes.json": get_slot_file("notes.json"),
            "заметки": NOTES_FILE,
            "дела": NOTES_FILE,
            "timers": get_slot_file("timers.json"),
            "timers.json": get_slot_file("timers.json"),
            "таймеры": TIMERS_FILE,
            "settings": SETTINGS_FILE,
            "settings.json": SETTINGS_FILE,
            "log": LOG_FILE,
            "aura.log": LOG_FILE,
            "логи": LOG_FILE,
            "настройки": SETTINGS_FILE,
            "rvc": RVC_DIR,
            "голоса": RVC_DIR,
            "music": MUSIC_DIR,
            "музыка": MUSIC_DIR,
            "sprites": SPRITES_DIR,
            "спрайты": SPRITES_DIR,
            "custom": USER_MODULES_DIR,
            "модули": USER_MODULES_DIR,
            "aura": BASE_DIR,
            "проект": BASE_DIR,
        }
        if low in builtin_aliases:
            return builtin_aliases[low]

        expanded = Path(os.path.expandvars(clean)).expanduser()
        if expanded.exists():
            return expanded

        rel_base = BASE_DIR / clean
        if rel_base.exists():
            return rel_base

        try:
            from core.memory import find_saved_paths

            saved = find_saved_paths(clean, max_results=3)
            for _idx, _fact, saved_path in saved:
                cand = Path(os.path.expandvars(saved_path)).expanduser()
                if cand.exists():
                    return cand
        except Exception:
            pass

        home = Path.home()
        for folder_name in ("Desktop", "Рабочий стол", "Documents", "Документы", "Downloads", "Загрузки"):
            folder = home / folder_name
            if not folder.is_dir():
                continue
            direct = folder / clean
            if direct.exists():
                return direct
            try:
                for entry in folder.iterdir():
                    if low in entry.name.lower():
                        return entry
            except Exception:
                pass
        return None

    def _open_file(self, raw_target: str) -> tuple[bool, str]:
        target = self._resolve_file_target(raw_target)
        if target is None:
            return False, f"Не нашла файл или папку «{raw_target}». Укажи точный путь, и я запомню его!"

        if target == MEMORY_FILE:
            from core.memory import ensure_memory_file

            ensure_memory_file()
        elif target == NOTES_FILE and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("[]", encoding="utf-8")
        elif target == MEMORY_OLD_FILE and not target.exists():
            return False, "Архив памяти memory_old.json пока пуст."

        try:
            resolved = target.resolve()
            self._open_path_native(resolved)
            try:
                is_internal = BASE_DIR.resolve() in resolved.parents or resolved == BASE_DIR.resolve()
            except Exception:
                is_internal = False
            if not is_internal:
                from core.memory import add_fact

                add_fact(f"Путь к файлу «{resolved.name}»: {resolved}")
            return True, f"Открыла: {resolved.name}"
        except Exception as e:
            return False, f"Не удалось открыть «{target}»: {e}"

    def _find_vscode(self) -> str | None:
        if IS_WINDOWS:
            found = shutil.which("code.cmd") or shutil.which("code")
            if found:
                return found
            local_app = os.environ.get("LOCALAPPDATA", "")
            candidate = Path(local_app) / "Programs" / "Microsoft VS Code" / "Code.exe"
            return str(candidate) if candidate.exists() else None
        return shutil.which("code")

    def _search_youtube_http(self, query: str) -> tuple[str | None, str | None]:
        try:
            encoded = urllib.parse.quote_plus(query)
            req = urllib.request.Request(
                f"https://www.youtube.com/results?search_query={encoded}",
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
                    "Cookie": "SOCS=CAI",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read().decode("utf-8", errors="ignore")

            m = re.search(r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})"', html)
            if m:
                vid = m.group(1)
                chunk = html[m.start():m.start() + 2000]
                tm = re.search(r'"title":\{"runs":\[\{"text":"([^"]+)"', chunk)
                title = tm.group(1).replace('\\"', '"') if tm else query
                return vid, title
        except Exception as e:
            log_warn("YouTube HTTP", f"Ошибка поиска: {e}")
        return None, None

    def _search_youtube_fast(self, query: str) -> tuple[str | None, str | None]:
        vid, title = self._search_youtube_http(query)
        if vid:
            return vid, title

        try:
            res = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "yt_dlp",
                    "--flat-playlist",
                    "--no-warnings",
                    "--print",
                    "id",
                    "--print",
                    "title",
                    f"ytsearch1:{query}",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                **_popen_kwargs(hide_window=True, detached=False),
            )
            lines = [
                ln.strip()
                for ln in (res.stdout.splitlines() if res.returncode == 0 else [])
                if ln.strip()
            ]
            if len(lines) >= 2:
                return lines[0], lines[1]
            if res.stderr.strip():
                log_warn("YouTube search", res.stderr.strip())
        except Exception as e:
            log_warn("YouTube", f"Ошибка поиска: {e}")
        return None, None

    def _play_youtube(self, query: str) -> tuple[bool, str]:
        q = query.strip()
        if not q:
            return False, "Не указан запрос для YouTube."

        video_id, title = self._search_youtube_fast(q)
        if not video_id:
            encoded = urllib.parse.quote_plus(q)
            self._open_url(f"https://www.youtube.com/results?search_query={encoded}")
            return True, f"Открыла поиск YouTube: {q}"

        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        title = title or q

        if self.yt_player == "browser":
            self._open_url(watch_url)
            return True, f"Включила в браузере: {title}"

        if not self._ffplay:
            self._ffplay = _find_binary("ffplay")
        if not self._mpv:
            self._mpv = _find_binary("mpv")

        if not (self._mpv or self._ffplay):
            self._open_url(watch_url)
            return True, f"Включила в браузере: {title}"

        w, h = self._parse_win_size()
        fmt = (
            "bestaudio[ext=m4a]/bestaudio/best"
            if self.yt_audio_only
            else "18/best[ext=mp4][height<=720][vcodec!=none][acodec!=none]/best[height<=720]/best"
        )

        yt_cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--no-playlist",
            "--no-warnings",
            "-q",
            "-f",
            fmt,
            "-o",
            "-",
        ]
        if self._deno:
            yt_cmd.extend(["--js-runtimes", "deno"])
        elif self._node:
            yt_cmd.extend(["--js-runtimes", "node"])
        if self.yt_cookies_browser:
            yt_cmd.extend(["--cookies-from-browser", self.yt_cookies_browser])
        yt_cmd.append(watch_url)

        use_mpv = (self.yt_player == "mpv" and self._mpv) or (not self._ffplay and self._mpv)
        if use_mpv:
            player_cmd = [
                self._mpv,
                f"--volume={self.volume}",
                f"--autofit={w}x{h}",
                f"--force-media-title=AURA — {title}",
                "--no-terminal",
                *([] if IS_WINDOWS else [f"--input-ipc-server={self._mpv_ipc}"]),
                "-",
            ]
            if self.yt_audio_only:
                player_cmd.insert(-1, "--no-video")
        else:
            player_cmd = [
                self._ffplay,
                "-autoexit",
                "-loglevel",
                "error",
                "-volume",
                str(self.volume),
            ]
            if self.yt_audio_only:
                player_cmd.append("-nodisp")
            else:
                player_cmd.extend(["-x", str(w), "-y", str(h), "-window_title", f"AURA — {title}"])
            player_cmd.extend(["-i", "pipe:0"])

        with self._lock:
            self._manual_stop = True
            self._kill_proc_locked()
            self._manual_stop = False

            yt_proc = subprocess.Popen(
                yt_cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **_popen_kwargs(hide_window=True, detached=True),
            )
            player_proc = subprocess.Popen(
                player_cmd,
                stdin=yt_proc.stdout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                **_popen_kwargs(hide_window=True, detached=True),
            )
            if yt_proc.stdout:
                yt_proc.stdout.close()
            self._yt_proc = yt_proc
            self._proc = player_proc

        def _watch_pipe(yp: subprocess.Popen, pp: subprocess.Popen) -> None:
            pp.wait()
            err_p = pp.stderr.read().decode("utf-8", errors="ignore").strip() if pp.stderr else ""
            if yp.poll() is None:
                try:
                    yp.terminate()
                except Exception:
                    pass
            err_y = yp.stderr.read().decode("utf-8", errors="ignore").strip() if yp.stderr else ""
            if err_y:
                log_warn("YouTube yt-dlp", err_y)
            if err_p:
                log_warn("YouTube player", err_p)

        threading.Thread(target=_watch_pipe, args=(yt_proc, player_proc), daemon=True).start()
        return True, f"Включила: {title}"

    @staticmethod
    def _clean_sc_query_and_count(raw_query: str) -> tuple[str, int]:
        parts = [p.strip() for p in raw_query.split("|")]
        q = parts[0] if parts else ""
        count = 15

        if len(parts) > 1 and parts[1].isdigit():
            count = max(3, min(25, int(parts[1])))

        m_cnt = re.search(
            r"\b(\d{1,2})\s*(?:tracks?|songs?|трек\w*|пес\w*|композиц\w*|штук\w*)\b",
            q,
            flags=re.IGNORECASE,
        )
        if m_cnt:
            count = max(3, min(25, int(m_cnt.group(1))))
            q = (q[:m_cnt.start()] + " " + q[m_cnt.end():]).strip()

        q = re.sub(
            r"\b(?:разных|подборк\w*|на\s+свой\s+выбор|плейлист\w*|playlist|mix|tracks?|songs?|трек\w*|пес\w*)\b",
            " ",
            q,
            flags=re.IGNORECASE,
        )
        q = re.sub(r"\s+", " ", q).strip(" ,.-|")
        return q or raw_query.strip(), count

    def _run_sc_ytdlp_search(self, query: str, count: int) -> list[tuple[str, str]]:
        tracks: list[tuple[str, str]] = []
        seen: set[str] = set()
        try:
            res = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "yt_dlp",
                    "--flat-playlist",
                    "--no-warnings",
                    "--print",
                    "%(title)s\t%(webpage_url)s",
                    f"scsearch{count}:{query}",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=22,
                check=False,
                **_popen_kwargs(hide_window=True, detached=False),
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if "\t" not in line:
                        continue
                    t, u = line.split("\t", 1)
                    t = t.strip()
                    u = u.strip()
                    if u.startswith("http") and "api.soundcloud.com" not in u and u not in seen:
                        seen.add(u)
                        tracks.append((t or query, u))
        except Exception as e:
            log_warn("SoundCloud queue", f"Ошибка поиска ({query}): {e}")
        return tracks

    def _search_soundcloud_queue(self, query: str, count: int = 15) -> list[tuple[str, str]]:
        words = query.split()
        candidates = [query]
        if len(words) > 3:
            candidates.append(" ".join(words[:3]))
        if len(words) > 2:
            candidates.append(" ".join(words[:2]))
        if len(words) > 1:
            candidates.append(words[0])

        seen_q: set[str] = set()
        for cand in candidates:
            cand_low = cand.lower().strip()
            if not cand_low or cand_low in seen_q:
                continue
            seen_q.add(cand_low)
            tracks = self._run_sc_ytdlp_search(cand, count=count)
            if tracks:
                return tracks

        try:
            from modules.soundcloud import search_soundcloud

            title, webpage_url, _stream = search_soundcloud(candidates[-1])
            if webpage_url:
                return [(title or candidates[-1], webpage_url)]
        except Exception:
            pass
        return []

    def _start_sc_index_locked(self) -> tuple[bool, str]:
        if not self._sc_queue:
            self._sc_active = False
            return False, "Очередь SoundCloud пуста."

        self._sc_index %= len(self._sc_queue)
        title, webpage_url = self._sc_queue[self._sc_index]

        if self.sc_player == "browser":
            self._sc_active = False
            self._open_url(webpage_url)
            return True, f"Включила SoundCloud в браузере: {title}"

        if not self._ffplay:
            self._ffplay = _find_binary("ffplay")
        if not self._mpv:
            self._mpv = _find_binary("mpv")

        if not (self._mpv or self._ffplay):
            self._sc_active = False
            self._open_url(webpage_url)
            return True, f"Включила SoundCloud в браузере: {title}"

        prefer_mpv = (self.sc_player == "mpv" and bool(self._mpv)) or (self.sc_player == "auto" and bool(self._mpv))
        if IS_WINDOWS and not prefer_mpv and self._ffplay:
            try:
                res_u = subprocess.run(
                    [
                        sys.executable, "-m", "yt_dlp",
                        "--no-playlist", "--no-warnings",
                        "-f", "http_mp3_1_0/bestaudio[ext=mp3]/bestaudio/best",
                        "-g", webpage_url,
                    ],
                    stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, timeout=15, check=False,
                    **_popen_kwargs(hide_window=True, detached=False),
                )
                direct_url = next((ln.strip() for ln in res_u.stdout.splitlines() if ln.strip().startswith("http")), "")
                if direct_url:
                    self._manual_stop = True
                    self._kill_proc_locked()
                    self._manual_stop = False
                    self._sc_active = True
                    started_at = time.monotonic()
                    player_proc = subprocess.Popen(
                        [
                            self._ffplay, "-nodisp", "-autoexit", "-loglevel", "error",
                            "-volume", str(self.volume), direct_url,
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                        **_popen_kwargs(hide_window=True, detached=True),
                    )
                    self._proc = player_proc

                    def _watch_win_sc(pp: subprocess.Popen, t0: float) -> None:
                        pp.wait()
                        elapsed = time.monotonic() - t0
                        with self._lock:
                            if self._proc is pp and not self._manual_stop and self._sc_active and len(self._sc_queue) > 1:
                                self._sc_fast_fails = self._sc_fast_fails + 1 if elapsed < 2.5 else 0
                                if self._sc_fast_fails >= 3:
                                    self._sc_active = False
                                    return
                                self._sc_index = (self._sc_index + 1) % len(self._sc_queue)
                                self._start_sc_index_locked()

                    threading.Thread(target=_watch_win_sc, args=(player_proc, started_at), daemon=True).start()
                    return True, f"Включила на SoundCloud: {title}"
            except Exception as e:
                log_warn("SoundCloud Win", f"Фоллбэк на браузер: {e}")
            self._sc_active = False
            self._open_url(webpage_url)
            return True, f"Включила SoundCloud в браузере: {title}"

        yt_cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--no-playlist",
            "--no-warnings",
            "-q",
            "-f",
            "http_mp3_1_0/bestaudio[ext=mp3][protocol=https]/bestaudio[protocol=https]/bestaudio[ext=mp3]/bestaudio/best",
            "-o",
            "-",
            webpage_url,
        ]

        use_mpv = prefer_mpv
        if use_mpv:
            player_cmd = [
                self._mpv,
                "--no-video",
                "--no-terminal",
                "--cache=yes",
                "--audio-buffer=0.5",
                *([] if IS_WINDOWS else [f"--input-ipc-server={self._mpv_ipc}"]),
                f"--volume={self.volume}",
                f"--force-media-title=AURA SC — {title}",
                "-",
            ]
        else:
            player_cmd = [
                self._ffplay,
                "-nodisp",
                "-autoexit",
                "-loglevel",
                "error",
                "-volume",
                str(self.volume),
                "-i",
                "pipe:0",
            ]

        self._manual_stop = True
        self._kill_proc_locked()
        self._manual_stop = False
        self._sc_active = True

        started_at = time.monotonic()
        yt_proc = subprocess.Popen(
            yt_cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **_popen_kwargs(hide_window=True, detached=True),
        )
        player_proc = subprocess.Popen(
            player_cmd,
            stdin=yt_proc.stdout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            **_popen_kwargs(hide_window=True, detached=True),
        )
        if yt_proc.stdout:
            yt_proc.stdout.close()
        self._yt_proc = yt_proc
        self._proc = player_proc

        def _watch_sc(yp: subprocess.Popen, pp: subprocess.Popen, t0: float) -> None:
            pp.wait()
            elapsed = time.monotonic() - t0
            err_p = pp.stderr.read().decode("utf-8", errors="ignore").strip() if pp.stderr else ""
            if yp.poll() is None:
                try:
                    yp.terminate()
                except Exception:
                    pass
            err_y = yp.stderr.read().decode("utf-8", errors="ignore").strip() if yp.stderr else ""
            if err_y:
                log_warn("SoundCloud yt-dlp", err_y)
            if err_p:
                log_warn("SoundCloud player", err_p)

            with self._lock:
                if self._proc is pp and not self._manual_stop and self._sc_active and len(self._sc_queue) > 1:
                    if elapsed < 2.5:
                        self._sc_fast_fails += 1
                    else:
                        self._sc_fast_fails = 0
                    if self._sc_fast_fails >= 3:
                        log_warn("SoundCloud AutoPlay", "Остановлено после 3 быстрых сбоев потока подряд.")
                        self._sc_active = False
                        return
                    self._sc_index = (self._sc_index + 1) % len(self._sc_queue)
                    ok_next, msg_next = self._start_sc_index_locked()
                    if ok_next:
                        log_info("SoundCloud AutoPlay", msg_next)

        threading.Thread(target=_watch_sc, args=(yt_proc, player_proc, started_at), daemon=True).start()
        return True, f"Включила на SoundCloud: {title}"

    def _play_soundcloud(self, query: str) -> tuple[bool, str]:
        from modules.soundcloud import build_search_url

        clean_q, count = self._clean_sc_query_and_count(query)
        if not clean_q:
            return False, "Не указан запрос для SoundCloud."

        queue_tracks = self._search_soundcloud_queue(clean_q, count=count)
        if not queue_tracks:
            self._open_url(build_search_url(clean_q))
            return True, f"Открыла поиск SoundCloud: {clean_q}"

        with self._lock:
            self._sc_queue = queue_tracks
            self._sc_index = 0
            self._sc_fast_fails = 0
            ok, msg = self._start_sc_index_locked()
            if ok and len(queue_tracks) > 1:
                return True, f"{msg} (в очереди ещё {len(queue_tracks) - 1} треков)"
            return ok, msg

    def play_sc_track_list(self, tracks: list[tuple[str, str]], start_index: int = 0) -> tuple[bool, str]:
        if not tracks:
            return False, "Список треков SoundCloud пуст."
        with self._lock:
            self._sc_queue = list(tracks)
            self._sc_index = max(0, min(len(tracks) - 1, int(start_index)))
            self._sc_fast_fails = 0
            ok, msg = self._start_sc_index_locked()
            if ok and len(tracks) > 1:
                return True, f"{msg} (из Избранного, в очереди ещё {len(tracks) - 1})"
            return ok, msg

    def _stop_youtube_window(self) -> tuple[bool, str]:
        with self._lock:
            had_yt = (self._yt_proc is not None and self._yt_proc.poll() is None) or (
                self._proc is not None and self._proc.poll() is None and not self._sc_active
            )
            self._manual_stop = True
            self._sc_active = False
            self._kill_proc_locked()
        if had_yt:
            return True, "Закрыла окно YouTube!"
        return True, "Окно YouTube уже закрыто."

    def _open_app(self, raw_name: str) -> tuple[bool, str]:
        clean = (raw_name or "").strip().strip("\"'«».,!?")
        if not clean:
            return False, "Не указано, какое приложение открыть."
        low = clean.lower()

        if any(k in low for k in ("vscode", "vs code", "вскод", "вс код")):
            return self.execute("open_vscode")

        app_aliases: dict[str, tuple[list[str], list[str]]] = {
            "telegram": (["telegram-desktop", "Telegram", "kotatogram-desktop"], ["Telegram.exe", r"%APPDATA%\Telegram Desktop\Telegram.exe"]),
            "телеграм": (["telegram-desktop", "Telegram"], ["Telegram.exe", r"%APPDATA%\Telegram Desktop\Telegram.exe"]),
            "тг": (["telegram-desktop", "Telegram"], ["Telegram.exe", r"%APPDATA%\Telegram Desktop\Telegram.exe"]),
            "discord": (["discord", "vesktop", "webcord"], ["Discord.exe", r"%LOCALAPPDATA%\Discord\Update.exe"]),
            "дискорд": (["discord", "vesktop", "webcord"], ["Discord.exe", r"%LOCALAPPDATA%\Discord\Update.exe"]),
            "chrome": (["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"], ["chrome.exe"]),
            "хром": (["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"], ["chrome.exe"]),
            "firefox": (["firefox"], ["firefox.exe"]),
            "фаерфокс": (["firefox"], ["firefox.exe"]),
            "лиса": (["firefox"], ["firefox.exe"]),
            "браузер": (["firefox", "google-chrome", "chromium", "brave-browser"], ["msedge.exe", "chrome.exe", "firefox.exe"]),
            "steam": (["steam"], ["steam.exe", r"C:\Program Files (x86)\Steam\steam.exe"]),
            "стим": (["steam"], ["steam.exe", r"C:\Program Files (x86)\Steam\steam.exe"]),
            "spotify": (["spotify"], ["Spotify.exe", r"%APPDATA%\Spotify\Spotify.exe"]),
            "спотифай": (["spotify"], ["Spotify.exe", r"%APPDATA%\Spotify\Spotify.exe"]),
            "obsidian": (["obsidian"], ["Obsidian.exe", r"%LOCALAPPDATA%\Obsidian\Obsidian.exe"]),
            "обсидиан": (["obsidian"], ["Obsidian.exe", r"%LOCALAPPDATA%\Obsidian\Obsidian.exe"]),
            "godot": (["godot", "godot4"], ["godot.exe"]),
            "годот": (["godot", "godot4"], ["godot.exe"]),
            "blender": (["blender"], ["blender.exe"]),
            "блендер": (["blender"], ["blender.exe"]),
            "калькулятор": (["gnome-calculator", "kcalc", "galculator"], ["calc.exe"]),
            "calculator": (["gnome-calculator", "kcalc"], ["calc.exe"]),
            "блокнот": (["gnome-text-editor", "gedit", "kate", "mousepad", "xed"], ["notepad.exe"]),
            "notepad": (["gnome-text-editor", "gedit", "kate"], ["notepad.exe"]),
            "терминал": (["gnome-terminal", "konsole", "kitty", "alacritty", "x-terminal-emulator"], ["wt.exe", "powershell.exe", "cmd.exe"]),
            "terminal": (["gnome-terminal", "konsole", "kitty", "x-terminal-emulator"], ["wt.exe", "powershell.exe"]),
            "проводник": (["nautilus", "dolphin", "thunar", "nemo"], ["explorer.exe"]),
            "файлы": (["nautilus", "dolphin", "thunar", "nemo"], ["explorer.exe"]),
            "paint": (["gimp", "krita", "pinta"], ["mspaint.exe"]),
            "пэйнт": (["gimp", "krita", "pinta"], ["mspaint.exe"]),
            "obs": (["obs"], ["obs64.exe", r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"]),
            "обс": (["obs"], ["obs64.exe", r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"]),
        }

        matched_bins: list[str] = []
        for k, (lin_list, win_list) in app_aliases.items():
            if k == low or k in low:
                matched_bins = win_list if IS_WINDOWS else lin_list
                break
        if not matched_bins:
            matched_bins = [clean]

        if IS_WINDOWS:
            for cand in matched_bins:
                exp = os.path.expandvars(cand)
                p = Path(exp)
                if p.is_file():
                    os.startfile(str(p))
                    return True, f"Открыла {clean}!"
                found = shutil.which(exp)
                if found:
                    subprocess.Popen([found], stdin=subprocess.DEVNULL, **_popen_kwargs(hide_window=False))
                    return True, f"Открыла {clean}!"
            start_dirs = [
                Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
                Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
            ]
            for sdir in start_dirs:
                if not sdir.is_dir():
                    continue
                for lnk in sdir.rglob("*.lnk"):
                    if low in lnk.stem.lower():
                        os.startfile(str(lnk))
                        return True, f"Открыла {lnk.stem}!"
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "", clean],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    **_popen_kwargs(hide_window=True),
                )
                return True, f"Попробовала открыть {clean}!"
            except Exception as e:
                return False, f"Не удалось открыть «{clean}»: {e}"

        for cand in matched_bins:
            found = shutil.which(cand)
            if found:
                subprocess.Popen(
                    [found],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    **_popen_kwargs(hide_window=True, detached=True),
                )
                return True, f"Открыла {clean}!"

        desktop_dirs = [
            Path("/usr/share/applications"),
            Path.home() / ".local" / "share" / "applications",
            Path("/var/lib/flatpak/exports/share/applications"),
        ]
        gtk_launch = shutil.which("gtk-launch")
        if gtk_launch:
            for ddir in desktop_dirs:
                if not ddir.is_dir():
                    continue
                for df in ddir.glob("*.desktop"):
                    if low in df.stem.lower():
                        subprocess.Popen(
                            [gtk_launch, df.stem],
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            **_popen_kwargs(hide_window=True, detached=True),
                        )
                        return True, f"Открыла {clean}!"

        return False, f"Не нашла приложение «{clean}» на ПК."

    def execute(self, cmd: str) -> tuple[bool, str]:
        parts = [p.strip() for p in cmd.split("|", 1)]
        action = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if action == "google_search":
            return self._open_google_ai_search(arg)
        if action == "open_url":
            return self._open_saved_url(arg)
        if action == "open_file":
            return self._open_file(arg)
        if action == "yt_play":
            return self._play_youtube(arg)
        if action == "yt_stop":
            return self._stop_youtube_window()
        if action == "open_app":
            return self._open_app(arg)
        if action == "sc_play":
            return self._play_soundcloud(arg)

        if action == "close_window":
            low_a = arg.strip().lower()
            if any(k in low_a for k in ("ютуб", "youtube", "видео", "ролик", "mpv", "ffplay")):
                with self._lock:
                    has_mini = (self._yt_proc is not None and self._yt_proc.poll() is None) or (
                        self._proc is not None and self._proc.poll() is None and not self._sc_active
                    )
                if has_mini:
                    return self._stop_youtube_window()
            from modules.window_control import close_window_or_app
            return close_window_or_app(arg)

        if action == "open_vscode":
            code_bin = self._find_vscode()
            if not code_bin:
                return False, "VS Code (команда code) не найден в PATH."
            subprocess.Popen(
                [code_bin],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(hide_window=True, detached=True),
            )
            return True, "Открыла VS Code."

        if action in ("music_play", "music_pause", "music_next", "music_prev", "music_stop"):
            with self._lock:
                self._tracks = self._scan_music()
                proc_running = self._proc is not None and self._proc.poll() is None

                if proc_running:
                    if action == "music_pause":
                        if self._paused:
                            self._pause_running_locked(suspend=False)
                            self._paused = False
                            return True, "Сняла с паузы."
                        self._pause_running_locked(suspend=True)
                        self._paused = True
                        return True, "Поставила на паузу."

                    if action == "music_play":
                        if self._paused:
                            self._pause_running_locked(suspend=False)
                            self._paused = False
                            return True, "Продолжаю воспроизведение."
                        return True, "Уже играет."

                    if action == "music_stop":
                        self._manual_stop = True
                        self._sc_active = False
                        self._kill_proc_locked()
                        return True, "Выключила."

                    if self._sc_active and self._sc_queue:
                        if action == "music_next":
                            self._sc_index = (self._sc_index + 1) % len(self._sc_queue)
                            return self._start_sc_index_locked()
                        if action == "music_prev":
                            self._sc_index = (self._sc_index - 1) % len(self._sc_queue)
                            return self._start_sc_index_locked()

                if not self._tracks or (
                    not proc_running and action in ("music_pause", "music_next", "music_prev", "music_stop")
                ):
                    ctl_map = {
                        "music_play": "play",
                        "music_pause": "play-pause",
                        "music_next": "next",
                        "music_prev": "previous",
                        "music_stop": "stop",
                    }
                    if not self._tracks:
                        return self._run_system_player(ctl_map[action])
                    ok, msg = self._run_system_player(ctl_map[action])
                    if ok:
                        return True, msg

                if action in ("music_play", "music_pause"):
                    return self._start_track_locked()
                if action == "music_next":
                    self._index = (self._index + 1) % len(self._tracks)
                    return self._start_track_locked()
                if action == "music_prev":
                    self._index = (self._index - 1) % len(self._tracks)
                    return self._start_track_locked()
                if action == "music_stop":
                    self._manual_stop = True
                    self._kill_proc_locked()
                    return True, "Выключила музыку."

        return False, f"Неизвестная команда: {action}"

    def stop_music(self) -> None:
        with self._lock:
            self._manual_stop = True
            self._kill_proc_locked()
