"""rdkcan.protocol -- CAN 应用层协议解析器。

内置 RoboMaster 电调协议（M3508+C620 / M2006+C610），
提供电机控制指令打包和反馈帧解析功能。
"""

import struct
from typing import Dict, List, Optional

try:
    from can import Message
except ImportError:
    raise ImportError("rdkcan 依赖 python-can 库，请执行: pip install python-can")

from .utils import CANError


# ============================================================
#  RoboMaster 电调协议
# ============================================================

# --- 常量 ---

# 电流指令帧 ID（发送给电调）
RM_CMD_ID_1_4 = 0x200    # 控制电机 1-4
RM_CMD_ID_5_8 = 0x1FF    # 控制电机 5-8

# 反馈帧 ID 范围（电调发回）: 0x201 ~ 0x208，对应电机 1~8
RM_FEEDBACK_ID_BASE = 0x201

# C620 电调电流范围 (对应 M3508): -16384 ~ +16384
# C610 电调电流范围 (对应 M2006): -10000 ~ +10000
RM_C620_CURRENT_MAX = 16384
RM_C610_CURRENT_MAX = 10000

# 编码器分辨率
RM_ENCODER_RESOLUTION = 8192  # 13 位编码器


class RoboMasterMotor:
    """大疆 RoboMaster 电调 CAN 协议。

    支持 M3508 + C620 以及 M2006 + C610 电调组合。

    电流指令帧格式 (8 bytes, big-endian)::

        Byte 0-1: 电机 1 电流 (int16)
        Byte 2-3: 电机 2 电流 (int16)
        Byte 4-5: 电机 3 电流 (int16)
        Byte 6-7: 电机 4 电流 (int16)

    反馈帧格式 (8 bytes, big-endian)::

        Byte 0-1: 机械角度 (uint16, 0~8191)
        Byte 2-3: 转速 (int16, rpm)
        Byte 4-5: 实际电流 (int16)
        Byte 6:   电机温度 (uint8, Celsius)
        Byte 7:   保留

    用法::

        from rdkcan import CANBus, RoboMasterMotor

        with CANBus(bitrate=1000000) as bus:
            # 发送电流指令
            cmd = RoboMasterMotor.pack_current(0x200, [1000, -500, 2000, 0])
            bus.send(cmd)

            # 接收并解析反馈
            fb = bus.recv(timeout=0.01)
            if fb:
                data = RoboMasterMotor.parse_feedback(fb)
                if data:
                    print(f"电机{data['motor_id']}: "
                          f"{data['speed']}rpm {data['temperature']}C")
    """

    @staticmethod
    def pack_current(
        group_id: int,
        currents: List[int],
    ) -> Message:
        """打包电流控制指令帧。

        Args:
            group_id: 指令帧 ID。
                0x200 — 控制电机 1~4。
                0x1FF — 控制电机 5~8。
            currents: 四个电机的电流值列表 (int)。
                M3508+C620 范围: [-16384, +16384]。
                M2006+C610 范围: [-10000, +10000]。

        Returns:
            封装好的 CAN Message 对象。

        Raises:
            ValueError: 电流列表长度不为 4 或 group_id 无效。
        """
        if group_id not in (RM_CMD_ID_1_4, RM_CMD_ID_5_8):
            raise ValueError(
                f"无效的 group_id: 0x{group_id:X}，"
                f"应为 0x{RM_CMD_ID_1_4:X} 或 0x{RM_CMD_ID_5_8:X}"
            )
        if len(currents) != 4:
            raise ValueError(f"电流列表长度必须为 4，当前: {len(currents)}")

        data = struct.pack(">hhhh", *currents)
        return Message(
            arbitration_id=group_id,
            data=data,
            is_extended_id=False,
        )

    @staticmethod
    def parse_feedback(msg: Message) -> Optional[Dict]:
        """解析电调反馈帧。

        Args:
            msg: 接收到的 CAN Message。

        Returns:
            解析成功返回字典:
            - motor_id (int): 电机编号 (1~8)
            - angle (int): 机械角度 (0~8191)
            - angle_deg (float): 机械角度 (0~360.0)
            - speed (int): 转速 (rpm)
            - current (int): 实际电流 (原始值)
            - temperature (int): 温度 (Celsius)

            ID 不在反馈范围内返回 None。
        """
        can_id = msg.arbitration_id
        motor_id = can_id - RM_FEEDBACK_ID_BASE + 1
        if motor_id < 1 or motor_id > 8:
            return None

        if len(msg.data) < 7:
            return None

        angle, speed, current = struct.unpack(">Hhh", msg.data[0:6])
        temperature = msg.data[6]

        return {
            "motor_id": motor_id,
            "angle": angle,
            "angle_deg": round(angle * 360.0 / RM_ENCODER_RESOLUTION, 2),
            "speed": speed,
            "current": current,
            "temperature": temperature,
        }

    @staticmethod
    def motor_id_to_feedback_id(motor_id: int) -> int:
        """电机编号 (1~8) 转换为对应的反馈帧 CAN ID。

        Args:
            motor_id: 电机编号。

        Returns:
            反馈帧 CAN ID (0x201 ~ 0x208)。
        """
        if motor_id < 1 or motor_id > 8:
            raise ValueError(f"电机编号超出范围 (1~8): {motor_id}")
        return RM_FEEDBACK_ID_BASE + motor_id - 1

    @staticmethod
    def stop_all() -> List[Message]:
        """生成全电机零电流指令（急停）。

        Returns:
            两帧 CAN Message 列表 (0x200 + 0x1FF)，发送后所有电机停转。
        """
        zero = [0, 0, 0, 0]
        return [
            RoboMasterMotor.pack_current(RM_CMD_ID_1_4, zero),
            RoboMasterMotor.pack_current(RM_CMD_ID_5_8, zero),
        ]


# ============================================================
#  通用协议工具
# ============================================================

class GenericProtocol:
    """通用 CAN 协议辅助工具。

    提供常见的数据编解码方法，适用于自定义协议开发。
    """

    @staticmethod
    def pack_int16_be(values: List[int]) -> bytes:
        """将整数列表打包为大端序 int16 字节串。

        Args:
            values: 整数列表，每个值占 2 字节。

        Returns:
            打包后的 bytes 对象。
        """
        return struct.pack(f">{len(values)}h", *values)

    @staticmethod
    def unpack_int16_be(data: bytes, count: int = 0) -> List[int]:
        """从大端序字节串解析 int16 列表。

        Args:
            data: 原始字节数据。
            count: 解析数量，0 表示自动推断。

        Returns:
            解析出的整数列表。
        """
        if count <= 0:
            count = len(data) // 2
        return list(struct.unpack(f">{count}h", data[:count * 2]))

    @staticmethod
    def pack_uint16_be(values: List[int]) -> bytes:
        """将整数列表打包为大端序 uint16 字节串。"""
        return struct.pack(f">{len(values)}H", *values)

    @staticmethod
    def unpack_uint16_be(data: bytes, count: int = 0) -> List[int]:
        """从大端序字节串解析 uint16 列表。"""
        if count <= 0:
            count = len(data) // 2
        return list(struct.unpack(f">{count}H", data[:count * 2]))
