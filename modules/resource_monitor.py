"""[Модуль] Асинхронный мониторинг CPU, RAM и GPU именно процессом AURA (Windows / Linux) без фризов GUI-потока."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

try:
    import psutil
except ImportError:
    psutil = None

IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class ResourceMonitor:
    """Все тяжёлые замеры (psutil.children, nvidia-smi) выполняются строго в фоновом потоке — 0 мс блокировки UI."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = psutil.Process(os.getpid()) if psutil else None
        self._tracked: dict[int, Any] = {}
        self._nvidia_smi = shutil.which("nvidia-smi")
        self._cache: dict[str, Any] = {
            "cpu_pct": None,
            "ram_mb": None,
            "gpu": None,
            "children": 0,
            "has_psutil": psutil is not None,
        }
        self._cache_ts: float = 0.0
        self._gpu_cache: str | None = None
        self._gpu_ts: float = 0.0
        self._refreshing = False
        self._win_prev_wall: float = 0.0
        self._win_prev_cpu: float = 0.0

        if self._proc:
            try:
                self._tracked[self._proc.pid] = self._proc
                self._proc.cpu_percent(interval=None)
            except Exception:
                pass
        elif IS_WINDOWS:
            self._read_win_self_cpu_and_ram()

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

    def _read_win_self_cpu_and_ram(self) -> tuple[float | None, float | None]:
        """Нативный WinAPI-фоллбэк (работает на Windows даже без psutil, считает именно процесс AURA)."""
        if not IS_WINDOWS:
            return None, None
        cpu_pct: float | None = None
        ram_mb: float | None = None
        try:
            kernel32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            hproc = kernel32.GetCurrentProcess()

            pmc = _PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                ram_mb = round(pmc.WorkingSetSize / (1024.0 * 1024.0), 1)

            ft_create = wintypes.FILETIME()
            ft_exit = wintypes.FILETIME()
            ft_kernel = wintypes.FILETIME()
            ft_user = wintypes.FILETIME()
            if kernel32.GetProcessTimes(
                hproc,
                ctypes.byref(ft_create),
                ctypes.byref(ft_exit),
                ctypes.byref(ft_kernel),
                ctypes.byref(ft_user),
            ):
                k_sec = ((ft_kernel.dwHighDateTime << 32) | ft_kernel.dwLowDateTime) / 1e7
                u_sec = ((ft_user.dwHighDateTime << 32) | ft_user.dwLowDateTime) / 1e7
                total_cpu = k_sec + u_sec
                now = time.monotonic()
                if self._win_prev_wall > 0 and (now - self._win_prev_wall) > 0.15:
                    cores = max(1, os.cpu_count() or 1)
                    delta_cpu = max(0.0, total_cpu - self._win_prev_cpu)
                    delta_wall = now - self._win_prev_wall
                    cpu_pct = round(min(100.0, (delta_cpu / delta_wall) * 100.0 / cores), 1)
                else:
                    cpu_pct = 0.0
                self._win_prev_wall = now
                self._win_prev_cpu = total_cpu
        except Exception:
            pass
        return cpu_pct, ram_mb

    def _read_gpu_usage(self) -> str | None:
        now = time.monotonic()
        if (now - self._gpu_ts) < 6.0:
            return self._gpu_cache

        val_out: str | None = None
        if self._nvidia_smi:
            try:
                kwargs: dict[str, Any] = {
                    "capture_output": True,
                    "text": True,
                    "timeout": 1.2,
                    "check": False,
                }
                if IS_WINDOWS:
                    kwargs["creationflags"] = _CREATE_NO_WINDOW
                res = subprocess.run(
                    [
                        self._nvidia_smi,
                        "--query-gpu=utilization.gpu,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    **kwargs,
                )
                line = res.stdout.strip().splitlines()[0] if res.returncode == 0 and res.stdout.strip() else ""
                if line:
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 2:
                        val_out = f"{parts[0]}% ({parts[1]} МБ)"
                    else:
                        val_out = f"{parts[0]}%"
            except Exception:
                pass
        elif sys.platform.startswith("linux"):
            for busy_file in sorted(Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")):
                try:
                    val = busy_file.read_text(encoding="utf-8").strip()
                    if val.isdigit():
                        val_out = f"{val}%"
                        break
                except Exception:
                    continue

        self._gpu_cache = val_out
        self._gpu_ts = now
        return val_out

    def _collect_sample_bg(self) -> None:
        try:
            cpu_pct: float | None = None
            ram_mb: float | None = None
            child_count = 0

            if self._proc and psutil:
                try:
                    current_procs = [self._proc] + self._proc.children(recursive=True)
                    alive_pids = {p.pid for p in current_procs}
                    for old_pid in list(self._tracked.keys()):
                        if old_pid not in alive_pids:
                            self._tracked.pop(old_pid, None)

                    for p in current_procs:
                        if p.pid not in self._tracked:
                            self._tracked[p.pid] = p
                            try:
                                p.cpu_percent(interval=None)
                            except Exception:
                                pass

                    child_count = max(0, len(self._tracked) - 1)
                    total_cpu = 0.0
                    total_rss = 0
                    for p in list(self._tracked.values()):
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
            elif IS_WINDOWS:
                cpu_pct, ram_mb = self._read_win_self_cpu_and_ram()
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
            with self._lock:
                self._cache = snap
                self._cache_ts = time.monotonic()
        finally:
            with self._lock:
                self._refreshing = False

    def trigger_refresh_async(self, cache_ttl: float = 2.0) -> None:
        now = time.monotonic()
        with self._lock:
            if self._refreshing or (self._cache_ts > 0 and (now - self._cache_ts) < cache_ttl):
                return
            self._refreshing = True
        threading.Thread(target=self._collect_sample_bg, daemon=True).start()

    def get_snapshot(self, cache_ttl: float = 2.0) -> dict[str, Any]:
        """Мгновенно возвращает кэшированный снимок и при устаревании обновляет его в фоне (без фризов UI)."""
        self.trigger_refresh_async(cache_ttl=cache_ttl)
        with self._lock:
            return dict(self._cache)

    def format_summary(self) -> str:
        """Показывает ресурсы именно AURA (главный процесс + дочерние Chromium/аудио) без блокировки UI."""
        snap = self.get_snapshot()
        parts: list[str] = []
        if snap["cpu_pct"] is not None:
            parts.append(f"AURA CPU: {snap['cpu_pct']:.1f}%")
        if snap["ram_mb"] is not None:
            parts.append(f"RAM: {snap['ram_mb']:.0f} МБ")
        if snap["children"] > 0:
            parts.append(f"процессов: {snap['children'] + 1}")
        if snap["gpu"]:
            parts.append(f"GPU: {snap['gpu']}")
        if not parts:
            return "Мониторинг AURA: замеряю..."
        return " | ".join(parts)
