"""rdkcan.bus -- CAN 总线核心封装。

提供 CANBus 类，封装 python-can 的 Bus 接口，
支持标准 CAN / CAN FD 帧的收发、周期发送、统计和上下文管理。
"""

import logging
import threading
import time
from typing import Dict, List, Optional, Union

try:
    import can
    from can import Message
except ImportError:
    raise ImportError(
        "rdkcan 依赖 python-can 库，请执行: pip install python-can"
    )

from .utils import CANError, ConfigurationError, configure, shutdown

logger = logging.getLogger(__name__)


class CANBus:
    """SocketCAN 总线封装，支持标准 CAN 和 CAN FD。

    自动管理接口生命周期（配置 → 使用 → 关闭），
    线程安全，支持上下文管理器。

    用法::

        with CANBus(bitrate=500000) as bus:
            bus.send_raw(0x123, b'\\xDE\\xAD\\xBE\\xEF')
            msg = bus.recv(timeout=1.0)

        # 或手动管理
        bus = CANBus(channel='can0', bitrate=1000000)
        bus.send(some_message)
        bus.close()

    Args:
        channel: SocketCAN 接口名称，默认 "can0"。
        bitrate: 仲裁段波特率 (bps)。
        dbitrate: 数据段波特率 (bps)，仅 CAN FD 有效，默认自动计算。
        fd: 是否启用 CAN FD 模式。
        loopback: 是否启用回环（自检用途）。
        auto_configure: 是否在构造时自动配置接口。
            设为 False 时需要手动调用 utils.configure()。
    """

    def __init__(
        self,
        channel: str = "can0",
        bitrate: int = 500000,
        dbitrate: int = 0,
        fd: bool = False,
        loopback: bool = False,
        auto_configure: bool = True,
    ):
        self._channel = channel
        self._bitrate = bitrate
        self._fd = fd
        self._lock = threading.Lock()
        self._bus: Optional[can.Bus] = None
        self._periodic_tasks: List = []
        self._stats = {
            "tx_count": 0,
            "rx_count": 0,
            "tx_errors": 0,
            "rx_timeouts": 0,
        }

        if auto_configure:
            configure(
                channel=channel,
                bitrate=bitrate,
                dbitrate=dbitrate,
                fd=fd,
                loopback=loopback,
            )

        try:
            self._bus = can.interface.Bus(
                channel=channel,
                interface="socketcan",
                fd=fd,
            )
        except can.CanError as e:
            raise CANError(f"无法打开总线 {channel}: {e}") from e

        logger.info(
            "CANBus 已初始化: channel=%s bitrate=%d fd=%s",
            channel, bitrate, fd,
        )

    # ---------- 发送 ----------

    def send(self, msg: Message) -> None:
        """发送一帧 CAN 消息。

        Args:
            msg: python-can Message 对象。

        Raises:
            CANError: 发送失败。
        """
        with self._lock:
            try:
                self._bus.send(msg)
                self._stats["tx_count"] += 1
            except can.CanError as e:
                self._stats["tx_errors"] += 1
                raise CANError(f"发送失败 (ID=0x{msg.arbitration_id:X}): {e}") from e

    def send_raw(
        self,
        can_id: int,
        data: Union[bytes, bytearray, List[int]],
        extended: bool = False,
        fd: bool = False,
    ) -> None:
        """发送原始 CAN 帧（便捷方法）。

        Args:
            can_id: CAN 仲裁 ID。
            data: 数据载荷，标准帧最多 8 字节，FD 帧最多 64 字节。
            extended: 是否使用 29 位扩展 ID。
            fd: 是否作为 CAN FD 帧发送。

        Raises:
            ValueError: 数据长度超出限制。
            CANError: 发送失败。
        """
        if isinstance(data, list):
            data = bytes(data)

        max_len = 64 if fd else 8
        if len(data) > max_len:
            raise ValueError(
                f"数据长度 {len(data)} 超出限制 ({max_len} bytes)"
            )

        msg = Message(
            arbitration_id=can_id,
            data=data,
            is_extended_id=extended,
            is_fd=fd,
        )
        self.send(msg)

    def send_periodic(
        self,
        msg: Message,
        period: float,
    ) -> can.CyclicSendTaskABC:
        """启动周期性发送任务。

        Args:
            msg: 待周期发送的消息。
            period: 发送间隔 (秒)。

        Returns:
            CyclicSendTask 对象，可调用 .stop() 停止。

        Raises:
            CANError: 启动失败。
        """
        try:
            task = self._bus.send_periodic(msg, period)
            self._periodic_tasks.append(task)
            logger.info(
                "周期发送已启动: ID=0x%X period=%.3fs",
                msg.arbitration_id, period,
            )
            return task
        except can.CanError as e:
            raise CANError(f"周期发送启动失败: {e}") from e

    # ---------- 接收 ----------

    def recv(self, timeout: float = 1.0) -> Optional[Message]:
        """接收一帧 CAN 消息。

        Args:
            timeout: 超时时间 (秒)，None 表示永久等待。

        Returns:
            收到的 Message 对象，超时返回 None。
        """
        with self._lock:
            msg = self._bus.recv(timeout=timeout)
            if msg is not None:
                self._stats["rx_count"] += 1
            else:
                self._stats["rx_timeouts"] += 1
            return msg

    def recv_match(
        self,
        can_id: int,
        timeout: float = 1.0,
        mask: int = 0x7FF,
    ) -> Optional[Message]:
        """接收指定 ID 的消息（过滤其他 ID）。

        Args:
            can_id: 目标 CAN ID。
            timeout: 总超时时间 (秒)。
            mask: ID 掩码，默认 0x7FF（精确匹配 11 位标准 ID）。

        Returns:
            匹配的 Message，超时返回 None。
        """
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            msg = self.recv(timeout=remaining)
            if msg is None:
                return None
            if (msg.arbitration_id & mask) == (can_id & mask):
                return msg

    def flush(self) -> int:
        """清空接收缓冲区中的所有待读消息。

        Returns:
            丢弃的消息数量。
        """
        count = 0
        while True:
            msg = self._bus.recv(timeout=0)
            if msg is None:
                break
            count += 1
        if count > 0:
            logger.debug("已清空 %d 条缓冲消息", count)
        return count

    # ---------- 统计与状态 ----------

    @property
    def channel(self) -> str:
        """当前绑定的接口名称。"""
        return self._channel

    @property
    def bitrate(self) -> int:
        """当前配置的波特率。"""
        return self._bitrate

    def stats(self) -> Dict:
        """获取收发统计信息。

        Returns:
            字典，包含 tx_count, rx_count, tx_errors, rx_timeouts。
        """
        return dict(self._stats)

    def reset_stats(self) -> None:
        """重置统计计数器。"""
        for key in self._stats:
            self._stats[key] = 0

    # ---------- 生命周期 ----------

    def close(self) -> None:
        """关闭总线连接，停止所有周期发送任务。"""
        for task in self._periodic_tasks:
            try:
                task.stop()
            except Exception:
                pass
        self._periodic_tasks.clear()

        if self._bus is not None:
            try:
                self._bus.shutdown()
            except Exception:
                pass
            self._bus = None

        logger.info(
            "CANBus 已关闭: channel=%s (TX:%d RX:%d ERR:%d)",
            self._channel,
            self._stats["tx_count"],
            self._stats["rx_count"],
            self._stats["tx_errors"],
        )

    def __enter__(self) -> "CANBus":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "open" if self._bus is not None else "closed"
        return (
            f"CANBus(channel='{self._channel}', "
            f"bitrate={self._bitrate}, state={state})"
        )
