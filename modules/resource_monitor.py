"""[Модуль] Отслеживание потребления CPU, RAM и GPU процессом AURA."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

try:
    import psutil
except ImportError:
    psutil = None

MODULE_META = {
    "id": "resource_monitor",
    "title": "Мониторинг ресурсов ПК",
    "description": "Отображение потребления CPU, RAM и GPU процессом приложения в меню настроек.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Мониторинг ресурсов ПК",
    "guide_body": (
        "В окне настроек на вкладке «Общие» в реальном времени показывается нагрузка AURA на CPU, RAM и GPU "
        "(для полной статистики нужен пакет psutil)."
    ),
}

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


class ResourceMonitor:
    def __init__(self):
        self._proc = psutil.Process(os.getpid()) if psutil else None
        self._cache: dict[str, Any] | None = None
        self._cache_ts: float = 0.0
        if self._proc:
            try:
                self._proc.cpu_percent(interval=None)
            except Exception:
                pass

    def _read_linux_rss_mb(self) -> float | None:
        status_path = Path("/proc/self/status")
        if not status_path.exists():
            return None
        try:
            for line in status_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return kb / 1024.0
        except Exception:
            pass
        return None

    def _read_gpu_usage(self) -> str | None:
        nvidia_smi = shutil.which("nvidia-smi")
        if nvidia_smi:
            try:
                kwargs: dict[str, Any] = {
                    "capture_output": True,
                    "text": True,
                    "timeout": 1.5,
                    "check": False,
                }
                if IS_WINDOWS:
                    kwargs["creationflags"] = _CREATE_NO_WINDOW
                res = subprocess.run(
                    [
                        nvidia_smi,
                        "--query-gpu=utilization.gpu,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    **kwargs,
                )
                line = res.stdout.strip().splitlines()[0] if res.returncode == 0 and res.stdout.strip() else ""
                if line:
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 2:
                        return f"{parts[0]}% ({parts[1]} МБ)"
                    return f"{parts[0]}%"
            except Exception:
                pass

        if sys.platform.startswith("linux"):
            for busy_file in sorted(Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")):
                try:
                    val = busy_file.read_text(encoding="utf-8").strip()
                    if val.isdigit():
                        return f"{val}%"
                except Exception:
                    continue
        return None

    def get_snapshot(self, cache_ttl: float = 2.0) -> dict[str, Any]:
        now = time.monotonic()
        if self._cache is not None and (now - self._cache_ts) < cache_ttl:
            return self._cache

        cpu_pct: float | None = None
        ram_mb: float | None = None
        child_count = 0

        if self._proc and psutil:
            try:
                procs = [self._proc] + self._proc.children(recursive=True)
                child_count = max(0, len(procs) - 1)
                total_cpu = 0.0
                total_rss = 0
                for p in procs:
                    try:
                        total_cpu += p.cpu_percent(interval=None)
                        total_rss += p.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue
                cores = max(1, psutil.cpu_count(logical=True) or 1)
                cpu_pct = round(min(100.0, total_cpu / cores), 1)
                ram_mb = round(total_rss / (1024 * 1024), 1)
            except Exception:
                pass
        else:
            ram_mb = self._read_linux_rss_mb()
            if ram_mb is not None:
                ram_mb = round(ram_mb, 1)

        gpu_str = self._read_gpu_usage()
        snap = {
            "cpu_pct": cpu_pct,
            "ram_mb": ram_mb,
            "gpu": gpu_str,
            "children": child_count,
            "has_psutil": psutil is not None,
        }
        self._cache = snap
        self._cache_ts = now
        return snap

    def format_summary(self) -> str:
        """Короткая строка для отображения в меню настроек."""
        snap = self.get_snapshot()
        parts: list[str] = []
        if snap["cpu_pct"] is not None:
            parts.append(f"CPU: {snap['cpu_pct']:.1f}%")
        if snap["ram_mb"] is not None:
            parts.append(f"RAM: {snap['ram_mb']:.0f} МБ")
        if snap["gpu"]:
            parts.append(f"GPU: {snap['gpu']}")
        if not parts:
            return "Мониторинг: установи psutil"
        return " | ".join(parts)
