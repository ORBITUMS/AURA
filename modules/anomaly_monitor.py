"""[Модуль] Монитор аномалий системы (JARVIS Diagnostics) для AURA 5.9.1:
- Следит за скачками CPU (>= 92%), RAM (>= 90%) и низким зарядом батареи (<= 15%).
- Реагирует только на устойчивую нагрузку (2 проверки подряд), чтобы не спамить от секундных пиков.
- Находит главный «прожорливый» процесс и позволяет закрыть его одной фразой («убей его» / «закрой процесс»).
- Защищает системные процессы ОС и саму AURA от случайного закрытия."""

import os
import time

try:
    import psutil
except ImportError:
    psutil = None

from core.module_manager import is_module_enabled
from core.settings import load_settings

MODULE_META = {
    "id": "anomaly_monitor",
    "title": "Монитор аномалий ПК (JARVIS)",
    "description": "Предупреждает при критической нагрузке CPU/RAM (>90%) или низком заряде батареи (<15%) и предлагает закрыть зависший процесс.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Монитор аномалий ПК",
    "guide_body": (
        "Работает в фоне через psutil:\n"
        "• Если CPU или оперативная память держатся выше порога (по умолчанию 92% / 90%), Аура предупреждает и называет самый тяжёлый процесс.\n"
        "• Если заряд ноутбука упал ниже 15% без зарядки — мягко напоминает подключить питание.\n"
        "• На предупреждение о зависшем процессе можно ответить «закрой его» — процесс аккуратно завершится."
    ),
    "settings": [
        {
            "key": "anom_cpu_pct",
            "label": "Порог тревоги CPU (%)",
            "type": "choice",
            "default": 92,
            "options": [(80, "80%"), (85, "85%"), (92, "92% (стандарт)"), (97, "97%")],
        },
        {
            "key": "anom_ram_pct",
            "label": "Порог тревоги RAM (%)",
            "type": "choice",
            "default": 90,
            "options": [(80, "80%"), (85, "85%"), (90, "90% (стандарт)"), (95, "95%")],
        },
        {
            "key": "anom_bat_pct",
            "label": "Порог низкого заряда батареи (%)",
            "type": "choice",
            "default": 15,
            "options": [(10, "10%"), (15, "15% (стандарт)"), (20, "20%"), (25, "25%")],
        },
    ],
}

_PROTECTED_PROCS: set[str] = {
    "system", "idle", "system idle process", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "smss.exe", "explorer.exe", "dwm.exe",
    "systemd", "init", "kthreadd", "xorg", "xwayland", "gnome-shell", "kwin_wayland",
    "kwin_x11", "plasmashell", "pipewire", "pulseaudio", "dbus-daemon",
}


class SystemAnomalyMonitor:
    def __init__(self) -> None:
        self._my_pid = os.getpid()
        self._cpu_streak = 0
        self._ram_streak = 0
        self._last_alert_ts: dict[str, float] = {}
        self._cooldown_sec = 600.0  # не чаще 1 раза в 10 мин на один тип тревоги
        self._last_culprit: tuple[int, str] | None = None
        self._last_culprit_ts: float = 0.0

    def _can_alert(self, kind: str) -> bool:
        return (time.monotonic() - self._last_alert_ts.get(kind, 0.0)) >= self._cooldown_sec

    def _mark_alerted(self, kind: str) -> None:
        self._last_alert_ts[kind] = time.monotonic()

    def _top_process(self, by: str = "cpu") -> tuple[int, str, float] | None:
        if psutil is None:
            return None
        best: tuple[int, str, float] | None = None
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                pid = int(p.info["pid"])
                if pid == self._my_pid or pid <= 4:
                    continue
                name = str(p.info.get("name") or "").strip()
                if not name or name.lower() in _PROTECTED_PROCS:
                    continue
                if by == "cpu":
                    val = float(p.info.get("cpu_percent") or 0.0)
                else:
                    mi = p.info.get("memory_info")
                    val = (float(mi.rss) / (1024 * 1024)) if mi else 0.0
                if best is None or val > best[2]:
                    best = (pid, name, val)
            except Exception:
                continue
        return best

    def poll(self) -> tuple[str, str] | None:
        """Вызывается раз в ~15–20 сек из UI-таймера. Возвращает (emotion, alert_text) или None."""
        if psutil is None or not is_module_enabled("anomaly_monitor"):
            return None

        s = load_settings()
        cpu_thr = int(s.get("anom_cpu_pct", 92))
        ram_thr = int(s.get("anom_ram_pct", 90))
        bat_thr = int(s.get("anom_bat_pct", 15))

        # 1. CPU
        try:
            cpu = float(psutil.cpu_percent(interval=None))
            if cpu >= cpu_thr:
                self._cpu_streak += 1
            else:
                self._cpu_streak = 0
            if self._cpu_streak >= 2 and self._can_alert("cpu"):
                self._cpu_streak = 0
                self._mark_alerted("cpu")
                top = self._top_process("cpu")
                if top:
                    self._last_culprit = (top[0], top[1])
                    self._last_culprit_ts = time.monotonic()
                    return (
                        "surprised",
                        f"Ой, процессор загружен на {cpu:.0f}%! Больше всех грузит «{top[1]}». Закрыть его? (скажи «убей процесс»)",
                    )
                return "surprised", f"Процессор загружен уже на {cpu:.0f}% — проверь тяжёлые задачи!"
        except Exception:
            pass

        # 2. RAM
        try:
            ram = float(psutil.virtual_memory().percent)
            if ram >= ram_thr:
                self._ram_streak += 1
            else:
                self._ram_streak = 0
            if self._ram_streak >= 2 and self._can_alert("ram"):
                self._ram_streak = 0
                self._mark_alerted("ram")
                top = self._top_process("ram")
                if top:
                    self._last_culprit = (top[0], top[1])
                    self._last_culprit_ts = time.monotonic()
                    return (
                        "surprised",
                        f"Оперативка забита на {ram:.0f}%! Главный прожора — «{top[1]}» ({top[2]:.0f} МБ). Закрыть его?",
                    )
                return "surprised", f"Оперативная память почти полная ({ram:.0f}%)!"
        except Exception:
            pass

        # 3. Батарея (ноутбуки)
        try:
            bat = psutil.sensors_battery()
            if bat is not None and not bat.power_plugged and bat.percent <= bat_thr and self._can_alert("battery"):
                self._mark_alerted("battery")
                return (
                    "sad",
                    f"Заряд батареи упал до {bat.percent:.0f}%! Подключи зарядку, чтобы мы внезапно не выключились ♡",
                )
        except Exception:
            pass

        return None

    def kill_last_culprit(self) -> tuple[bool, str]:
        """Завершает последний обнаруженный проблемный процесс (если тревога была недавно)."""
        if psutil is None:
            return False, "Библиотека psutil не установлена."
        if not self._last_culprit or (time.monotonic() - self._last_culprit_ts) > 180.0:
            return False, "Сейчас нет недавнего перегруженного процесса для закрытия."

        pid, name = self._last_culprit
        self._last_culprit = None
        if name.lower() in _PROTECTED_PROCS or pid == self._my_pid:
            return False, f"Процесс «{name}» защищён системой безопасности."

        try:
            proc = psutil.Process(pid)
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except psutil.TimeoutExpired:
                proc.kill()
            return True, f"Закрыла прожорливый процесс «{name}» (PID {pid})!"
        except psutil.NoSuchProcess:
            return True, f"Процесс «{name}» уже завершился сам."
        except Exception as e:
            return False, f"Не удалось закрыть «{name}»: {e}"


anomaly_monitor = SystemAnomalyMonitor()
