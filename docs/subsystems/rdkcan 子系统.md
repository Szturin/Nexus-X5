---
tags:
  - rdk-x5
  - nexus
  - can
date: 2026-03-02
---

# rdkcan — CAN 总线通信库

> 基于 SocketCAN + python-can 的 CAN/CAN FD 通信封装。为 RDK X5 提供开箱即用的收发接口和 RoboMaster 电调协议支持。

---

## 数据流

```mermaid
flowchart LR
    APP["应用层\nPID / 遥控 / 采集"] -->|"目标电流"| BUS["CANBus\nrdkcan.bus"]
    BUS -->|"CAN 帧"| SOCK["SocketCAN\ncan0"]
    SOCK -->|"SPI"| TCAN["TCAN4550\nCAN FD 控制器"]
    TCAN -->|"CAN 总线"| ESC["C620 电调"]
    ESC -->|"反馈帧"| TCAN
    TCAN -->|"SPI"| SOCK
    SOCK -->|"CAN Message"| BUS
    BUS -->|"角度/转速/温度"| APP

    PROTO["RoboMasterMotor\nrdkcan.protocol"] -.->|"打包/解析"| BUS

    style BUS fill:#0f3460,stroke:#e94560,color:#eee
    style PROTO fill:#16213e,stroke:#533483,color:#eee
```

## 模块清单

| 模块 | 文件 | 职责 |
|------|------|------|
| **CANBus** | [[Linux开发/RDK_X5_Doc/rdkcan/bus.py]] | 核心收发、周期发送、统计、上下文管理 |
| **RoboMasterMotor** | [[Linux开发/RDK_X5_Doc/rdkcan/protocol.py]] | M3508+C620 电调协议打包/解析 |
| **GenericProtocol** | [[Linux开发/RDK_X5_Doc/rdkcan/protocol.py]] | 通用 int16/uint16 编解码工具 |
| **utils** | [[Linux开发/RDK_X5_Doc/rdkcan/utils.py]] | 接口配置、状态查询、回环自检 |
| **test_can.py** | [[Linux开发/RDK_X5_Doc/test_can.py]] | 原始回环测试 (1023 fps) |
| **test_rdkcan.py** | [[Linux开发/RDK_X5_Doc/test_rdkcan.py]] | 库综合验证 (28/29 pass) |

## API 速查

```python
from rdkcan import CANBus, RoboMasterMotor, selftest

# 回环自检
result = selftest('can0', count=100)   # {'passed': True, 'fps': 792.8}

# 收发通信
with CANBus(bitrate=1000000) as bus:
    # 发送电调指令
    cmd = RoboMasterMotor.pack_current(0x200, [1000, -500, 2000, 0])
    bus.send(cmd)

    # 接收反馈
    msg = bus.recv(timeout=0.01)
    fb = RoboMasterMotor.parse_feedback(msg)
    # → {'motor_id': 1, 'speed': 100, 'angle_deg': 180.0, 'temperature': 40}

    # 急停
    for stop_msg in RoboMasterMotor.stop_all():
        bus.send(stop_msg)
```

## RoboMaster 协议帧格式

**电流指令帧** (TX → 电调):

| CAN ID | Byte 0-1 | Byte 2-3 | Byte 4-5 | Byte 6-7 |
|--------|----------|----------|----------|----------|
| `0x200` | 电机1 电流 | 电机2 电流 | 电机3 电流 | 电机4 电流 |
| `0x1FF` | 电机5 电流 | 电机6 电流 | 电机7 电流 | 电机8 电流 |

> int16 big-endian，C620 范围 [-16384, +16384]，C610 范围 [-10000, +10000]

**反馈帧** (电调 → RX):

| CAN ID | Byte 0-1 | Byte 2-3 | Byte 4-5 | Byte 6 |
|--------|----------|----------|----------|--------|
| `0x201`~`0x208` | 机械角度 (uint16) | 转速 rpm (int16) | 实际电流 (int16) | 温度 °C |

## 板端路径

```
~/Robo_X5_Project/can/
├── rdkcan/            ← 库 (PYTHONPATH 已配置)
├── test_can.py        ← 原始测试
└── test_rdkcan.py     ← 综合验证
```
