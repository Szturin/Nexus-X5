#!/usr/bin/env python3
"""rdkcan 基础收发示例。

演示 CAN 帧的发送、接收和接口状态查询。
需要 RDK X5 开发板 + TCAN4550 CAN 控制器。
"""

from rdkcan import CANBus, selftest, get_status, list_interfaces

# 列出可用接口
print("可用 CAN 接口:", list_interfaces())

# 回环自检 (无需外部设备)
print("\n--- 回环自检 ---")
result = selftest('can0', bitrate=500000, count=50)
print(f"发送: {result['sent']}, 接收: {result['received']}, "
      f"帧率: {result['fps']} fps, 通过: {result['passed']}")

# 查询接口状态
status = get_status('can0')
print(f"\n--- 接口状态 ---")
print(f"接口: {status['channel']}, 状态: {status['state']}, "
      f"波特率: {status['bitrate']}")

# 标准收发 (回环模式演示)
print("\n--- 收发测试 ---")
with CANBus(bitrate=500000, loopback=True) as bus:
    # 发送
    bus.send_raw(0x123, b'\xDE\xAD\xBE\xEF')
    print(f"TX → ID=0x123, data=DEADBEEF")

    # 接收
    msg = bus.recv(timeout=1.0)
    if msg:
        print(f"RX ← ID=0x{msg.arbitration_id:03X}, "
              f"data={msg.data.hex()}")

    # 统计
    s = bus.stats()
    print(f"\n统计: TX={s['tx_count']}, RX={s['rx_count']}, "
          f"错误={s['tx_errors']}")
