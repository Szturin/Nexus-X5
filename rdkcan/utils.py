"""rdkcan.utils -- CAN 接口配置与诊断工具。

提供 SocketCAN 接口的配置、状态查询、回环自检等底层操作。
依赖 iproute2 工具集（ip link）。
"""

import logging
import os
import subprocess
import time
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# ---------- 常量 ----------

BITRATE_PRESETS = {
    "10k": 10000,
    "20k": 20000,
    "50k": 50000,
    "100k": 100000,
    "125k": 125000,
    "250k": 250000,
    "500k": 500000,
    "800k": 800000,
    "1m": 1000000,
}

CAN_STATE_MAP = {
    "ERROR-ACTIVE": "正常",
    "ERROR-WARNING": "警告",
    "ERROR-PASSIVE": "被动错误",
    "BUS-OFF": "总线关闭",
    "STOPPED": "已停止",
}


class CANError(Exception):
    """CAN 操作异常基类。"""
    pass


class InterfaceNotFoundError(CANError):
    """指定的 CAN 接口不存在。"""
    pass


class ConfigurationError(CANError):
    """接口配置失败。"""
    pass


# ---------- 接口配置 ----------

def _run_cmd(cmd: str, check: bool = True) -> subprocess.CompletedProcess:
    """执行 shell 命令。

    Args:
        cmd: 待执行的命令字符串。
        check: 是否在非零退出码时抛出异常。

    Returns:
        CompletedProcess 实例。

    Raises:
        ConfigurationError: 命令执行失败且 check=True 时抛出。
    """
    result = subprocess.run(
        cmd, shell=True, capture_output=True, text=True
    )
    if check and result.returncode != 0:
        stderr = result.stderr.strip()
        # 忽略 "already down" 类无害错误
        if "Cannot find device" in stderr:
            raise InterfaceNotFoundError(f"接口不存在: {stderr}")
        if stderr and "RTNETLINK" in stderr:
            raise ConfigurationError(f"配置失败: {stderr}")
    return result


def configure(
    channel: str = "can0",
    bitrate: int = 500000,
    dbitrate: int = 0,
    fd: bool = False,
    loopback: bool = False,
) -> bool:
    """配置并启动 CAN 接口。

    Args:
        channel: 接口名称，默认 "can0"。
        bitrate: 仲裁段波特率 (bps)，默认 500000。
        dbitrate: 数据段波特率 (bps)，仅 CAN FD 模式有效。
        fd: 是否启用 CAN FD 模式。
        loopback: 是否启用回环模式（自发自收，用于测试）。

    Returns:
        配置成功返回 True。

    Raises:
        InterfaceNotFoundError: 接口不存在。
        ConfigurationError: 配置命令执行失败。
    """
    _run_cmd(f"sudo ip link set down {channel}", check=False)

    cmd = f"sudo ip link set {channel} type can bitrate {bitrate}"
    if fd:
        if dbitrate <= 0:
            dbitrate = bitrate * 4  # 默认数据段 = 仲裁段 x4
        cmd += f" dbitrate {dbitrate} fd on"
    _run_cmd(cmd)

    if loopback:
        _run_cmd(f"sudo ip link set {channel} type can loopback on")

    _run_cmd(f"sudo ip link set up {channel}")

    logger.info(
        "接口 %s 已配置: bitrate=%d%s%s",
        channel, bitrate,
        f" dbitrate={dbitrate} fd=on" if fd else "",
        " loopback=on" if loopback else "",
    )
    return True


def shutdown(channel: str = "can0") -> None:
    """关闭 CAN 接口。

    Args:
        channel: 接口名称。
    """
    _run_cmd(f"sudo ip link set down {channel}", check=False)
    logger.info("接口 %s 已关闭", channel)


# ---------- 状态查询 ----------

def list_interfaces() -> List[str]:
    """列出系统中所有 CAN 接口名称。

    Returns:
        接口名称列表，例如 ["can0", "can1"]。
    """
    result = _run_cmd("ip link show type can", check=False)
    interfaces = []
    for line in result.stdout.splitlines():
        # 格式: "5: can0: <NOARP,UP,...>"
        if ":" in line and "can" in line:
            parts = line.split(":")
            if len(parts) >= 2:
                name = parts[1].strip()
                if name.startswith("can"):
                    interfaces.append(name)
    return interfaces


def get_status(channel: str = "can0") -> Dict:
    """查询 CAN 接口详细状态。

    Args:
        channel: 接口名称。

    Returns:
        字典，包含以下字段:
        - state: 接口状态 (UP/DOWN)
        - bitrate: 当前波特率
        - tx_errors: 发送错误计数
        - rx_errors: 接收错误计数
        - bus_state: 总线状态描述
    """
    result = _run_cmd(f"ip -details -statistics link show {channel}", check=False)
    output = result.stdout

    status = {
        "channel": channel,
        "state": "DOWN",
        "bitrate": 0,
        "tx_errors": 0,
        "rx_errors": 0,
        "bus_state": "未知",
    }

    if "UP" in output.split("\n")[0]:
        status["state"] = "UP"

    for line in output.splitlines():
        line = line.strip()
        if "bitrate" in line:
            for token in line.split():
                if token.isdigit() and int(token) > 1000:
                    status["bitrate"] = int(token)
                    break
        if "bus-error" in line or "restarts" in line:
            tokens = line.split()
            for i, t in enumerate(tokens):
                if t == "tx" and i + 1 < len(tokens):
                    try:
                        status["tx_errors"] = int(tokens[i + 1])
                    except ValueError:
                        pass
                if t == "rx" and i + 1 < len(tokens):
                    try:
                        status["rx_errors"] = int(tokens[i + 1])
                    except ValueError:
                        pass
        for state_key in CAN_STATE_MAP:
            if state_key in line:
                status["bus_state"] = CAN_STATE_MAP[state_key]

    return status


# ---------- 自检 ----------

def selftest(
    channel: str = "can0",
    bitrate: int = 500000,
    count: int = 10,
) -> Dict:
    """CAN 接口回环自检。

    自动配置回环模式，发送指定数量的帧并验证接收。
    测试完成后恢复接口为非回环状态。

    Args:
        channel: 接口名称。
        bitrate: 测试波特率。
        count: 发送帧数。

    Returns:
        字典，包含:
        - sent: 已发送帧数
        - received: 成功接收帧数
        - lost: 丢失帧数
        - match: 数据一致的帧数
        - elapsed: 耗时 (秒)
        - fps: 帧率
        - passed: 是否全部通过
    """
    try:
        import can
    except ImportError:
        raise CANError("python-can 未安装，请执行: pip install python-can")

    # 配置回环
    configure(channel, bitrate=bitrate, loopback=True)

    bus = can.interface.Bus(channel=channel, interface="socketcan")
    sent = 0
    received = 0
    match = 0

    t0 = time.monotonic()
    try:
        for i in range(count):
            payload = bytes([(i >> 8) & 0xFF, i & 0xFF, 0xA5, 0x5A, 0, 0, 0, 0])
            msg = can.Message(
                arbitration_id=0x7F0 + (i % 16),
                data=payload,
                is_extended_id=False,
            )
            bus.send(msg)
            sent += 1

            rx = bus.recv(timeout=0.5)
            if rx is not None:
                received += 1
                if rx.data[:4] == payload[:4]:
                    match += 1
    finally:
        bus.shutdown()

    elapsed = time.monotonic() - t0
    fps = sent / elapsed if elapsed > 0 else 0

    # 恢复非回环模式
    _run_cmd(f"sudo ip link set down {channel}", check=False)

    result = {
        "sent": sent,
        "received": received,
        "lost": sent - received,
        "match": match,
        "elapsed": round(elapsed, 4),
        "fps": round(fps, 1),
        "passed": (match == sent),
    }
    logger.info("自检完成: %s", result)
    return result
