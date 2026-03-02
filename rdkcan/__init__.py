"""rdkcan -- RDK X5 CAN 通信库。

基于 Linux SocketCAN 和 python-can 的 CAN/CAN FD 通信封装，
为 RDK X5 (TCAN4550) 提供开箱即用的收发接口和协议解析能力。

硬件要求:
    - RDK X5 开发板 (TCAN4550 CAN FD 控制器)
    - Linux SocketCAN 驱动已加载 (can0)

依赖:
    - python-can >= 4.0

快速开始::

    from rdkcan import CANBus, selftest

    # 回环自检
    result = selftest('can0', count=50)
    assert result['passed']

    # 收发通信
    with CANBus(bitrate=500000) as bus:
        bus.send_raw(0x123, b'\\x11\\x22\\x33\\x44')
        msg = bus.recv(timeout=1.0)

    # RoboMaster 电调控制
    from rdkcan import RoboMasterMotor

    with CANBus(bitrate=1000000) as bus:
        cmd = RoboMasterMotor.pack_current(0x200, [1000, 0, 0, 0])
        bus.send(cmd)
"""

__version__ = "1.0.0"
__author__ = "shizhao"

from .bus import CANBus
from .protocol import (
    GenericProtocol,
    RoboMasterMotor,
    RM_CMD_ID_1_4,
    RM_CMD_ID_5_8,
    RM_FEEDBACK_ID_BASE,
)
from .utils import (
    CANError,
    ConfigurationError,
    InterfaceNotFoundError,
    BITRATE_PRESETS,
    configure,
    get_status,
    list_interfaces,
    selftest,
    shutdown,
)

__all__ = [
    # 核心类
    "CANBus",
    # 协议
    "RoboMasterMotor",
    "GenericProtocol",
    # 工具函数
    "configure",
    "shutdown",
    "selftest",
    "get_status",
    "list_interfaces",
    # 异常
    "CANError",
    "ConfigurationError",
    "InterfaceNotFoundError",
    # 常量
    "BITRATE_PRESETS",
    "RM_CMD_ID_1_4",
    "RM_CMD_ID_5_8",
    "RM_FEEDBACK_ID_BASE",
]
