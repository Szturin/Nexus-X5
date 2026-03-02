"""cambridge.monitor -- RDK X5 系统状态采集。

基于 sysfs/procfs 的零外部依赖系统监控，提供 CPU 温度/频率/使用率、
内存、系统负载等实时指标采集。

典型用法::

    from cambridge import SystemMonitor

    # 后台持续采集
    mon = SystemMonitor(interval=1.0)
    mon.start()
    stats = mon.get()          # {'cpu_temp': 52.3, 'mem_used': 1024, ...}
    mon.stop()

    # 单次采集（无需 start/stop）
    stats = SystemMonitor.snapshot()
"""

import logging
import threading
import time
from typing import Dict, Tuple

logger = logging.getLogger(__name__)


class SystemMonitor:
    """RDK X5 系统状态采集器（纯 sysfs/procfs，零外部依赖）。

    支持两种使用模式:

    1. 后台线程模式: ``start()`` → ``get()`` → ``stop()``
    2. 单次采集模式: ``snapshot()`` (类方法，无需实例化后台线程)

    Args:
        interval: 后台采集间隔（秒），默认 1.0。
    """

    def __init__(self, interval: float = 1.0) -> None:
        self.interval = interval
        self._stats: Dict = {}
        self._lock = threading.Lock()
        self._prev_cpu: Tuple[int, int] | None = None
        self._running = False

    def start(self) -> None:
        """启动后台采集线程。"""
        if self._running:
            return
        self._running = True
        t = threading.Thread(target=self._loop, daemon=True, name="cambridge-monitor")
        t.start()
        logger.info("系统监控已启动 (间隔 %.1fs)", self.interval)

    def stop(self) -> None:
        """停止后台采集线程。"""
        self._running = False
        logger.info("系统监控已停止")

    def get(self) -> Dict:
        """获取最近一次采集结果。

        Returns:
            字典，包含 cpu_temp, ddr_temp, cpu_freq, cpu_usage,
            mem_total, mem_used, mem_avail, load_1m, load_5m 等字段。
            后台线程未启动时返回空字典。
        """
        with self._lock:
            return dict(self._stats)

    @classmethod
    def snapshot(cls) -> Dict:
        """单次采集系统状态（不依赖后台线程）。

        Returns:
            与 ``get()`` 相同格式的字典。
        """
        stats: Dict = {}

        # CPU 温度 (thermal_zone1 = CPU)
        stats["cpu_temp"] = cls._read_thermal(1)
        # DDR 温度 (thermal_zone0 = DDR)
        stats["ddr_temp"] = cls._read_thermal(0)
        # CPU 频率
        stats["cpu_freq"] = cls._read_cpu_freq()
        # CPU 使用率 — 单次采集无法差分，返回 -1
        stats["cpu_usage"] = -1
        # 内存
        stats["mem_total"], stats["mem_used"], stats["mem_avail"] = (
            cls._read_meminfo()
        )
        # 系统负载
        stats["load_1m"], stats["load_5m"] = cls._read_loadavg()

        return stats

    # ---- 内部方法 ----

    def _loop(self) -> None:
        """后台采集循环。"""
        while self._running:
            stats: Dict = {}

            # 每个指标独立 try/except，不因一个失败影响其他
            try:
                stats["cpu_temp"] = self._read_thermal(1)
            except Exception:
                stats["cpu_temp"] = -1

            try:
                stats["ddr_temp"] = self._read_thermal(0)
            except Exception:
                stats["ddr_temp"] = -1

            try:
                stats["cpu_freq"] = self._read_cpu_freq()
            except Exception:
                stats["cpu_freq"] = -1

            try:
                stats["cpu_usage"] = self._calc_cpu_usage()
            except Exception:
                stats["cpu_usage"] = -1

            try:
                stats["mem_total"], stats["mem_used"], stats["mem_avail"] = (
                    self._read_meminfo()
                )
            except Exception:
                stats["mem_total"] = stats["mem_used"] = stats["mem_avail"] = -1

            try:
                stats["load_1m"], stats["load_5m"] = self._read_loadavg()
            except Exception:
                stats["load_1m"] = stats["load_5m"] = -1

            with self._lock:
                self._stats = stats

            time.sleep(self.interval)

    @staticmethod
    def _read_thermal(zone: int) -> float:
        """读取温度（°C）。

        Args:
            zone: thermal_zone 编号 (0=DDR, 1=CPU)。

        Returns:
            温度值，读取失败返回 -1。
        """
        try:
            with open(f"/sys/class/thermal/thermal_zone{zone}/temp") as f:
                return round(int(f.read().strip()) / 1000, 1)
        except Exception:
            return -1

    @staticmethod
    def _read_cpu_freq() -> int:
        """读取 CPU 频率（MHz）。

        Returns:
            频率值，读取失败返回 -1。
        """
        try:
            with open(
                "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"
            ) as f:
                return int(f.read().strip()) // 1000
        except Exception:
            return -1

    def _calc_cpu_usage(self) -> float:
        """通过 /proc/stat 两次采样差分计算 CPU 使用率。

        Returns:
            CPU 使用率百分比 (0-100)，首次采样或失败返回 -1/0。
        """
        try:
            with open("/proc/stat") as f:
                parts = f.readline().split()
            # user nice system idle iowait irq softirq
            vals = [int(x) for x in parts[1:8]]
            total = sum(vals)
            idle = vals[3] + vals[4]  # idle + iowait

            if self._prev_cpu is not None:
                d_total = total - self._prev_cpu[0]
                d_idle = idle - self._prev_cpu[1]
                usage = (
                    ((d_total - d_idle) / d_total * 100) if d_total > 0 else 0
                )
            else:
                usage = 0

            self._prev_cpu = (total, idle)
            return round(usage, 1)
        except Exception:
            return -1

    @staticmethod
    def _read_meminfo() -> Tuple[int, int, int]:
        """读取内存信息（MB）。

        Returns:
            (total, used, available) 三元组，读取失败返回 (-1, -1, -1)。
        """
        try:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    parts = line.split()
                    key = parts[0].rstrip(":")
                    if key in (
                        "MemTotal", "MemAvailable", "Buffers",
                        "Cached", "MemFree",
                    ):
                        info[key] = int(parts[1])  # kB

            total = info.get("MemTotal", 0) // 1024
            avail = info.get("MemAvailable", 0) // 1024
            used = total - avail
            return total, used, avail
        except Exception:
            return -1, -1, -1

    @staticmethod
    def _read_loadavg() -> Tuple[float, float]:
        """读取系统负载。

        Returns:
            (1 分钟, 5 分钟) 负载值，读取失败返回 (-1, -1)。
        """
        try:
            with open("/proc/loadavg") as f:
                parts = f.read().split()
                return float(parts[0]), float(parts[1])
        except Exception:
            return -1, -1
