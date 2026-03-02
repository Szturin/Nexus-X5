#!/usr/bin/env python3
"""RoboMaster 电机控制示例。

演示 M3508+C620 / M2006+C610 电调的电流控制和反馈读取。
接线: RDK X5 CAN 端口 (port #8) → C620 电调 CAN 总线。
"""

import time
from rdkcan import CANBus, RoboMasterMotor

# 1Mbps 是 RoboMaster 电调标准波特率
BITRATE = 1000000


def read_feedback(bus, timeout=0.01):
    """读取并打印所有电机反馈。"""
    while True:
        msg = bus.recv(timeout=timeout)
        if msg is None:
            break
        fb = RoboMasterMotor.parse_feedback(msg)
        if fb:
            print(f"  电机{fb['motor_id']}: "
                  f"角度={fb['angle_deg']:6.1f}° "
                  f"转速={fb['speed']:+5d}rpm "
                  f"电流={fb['current']:+5d} "
                  f"温度={fb['temperature']}°C")


def main():
    with CANBus(bitrate=BITRATE) as bus:
        print("=== RoboMaster 电机控制 ===\n")

        # --- 读取反馈 ---
        print("[1] 读取电机反馈 (等待 0.5 秒)")
        bus.flush()
        time.sleep(0.5)
        read_feedback(bus)

        # --- 发送电流指令 ---
        print("\n[2] 发送电流指令 (电机1=1000, 其余=0)")
        cmd = RoboMasterMotor.pack_current(0x200, [1000, 0, 0, 0])
        bus.send(cmd)
        print(f"  TX → ID=0x{cmd.arbitration_id:03X}, "
              f"data={cmd.data.hex()}")

        # 等待反馈
        time.sleep(0.1)
        read_feedback(bus)

        # --- 连续控制循环 ---
        print("\n[3] 连续控制 (3 秒, 100Hz)")
        dt = 0.01  # 10ms = 100Hz
        start = time.monotonic()

        try:
            while time.monotonic() - start < 3.0:
                t0 = time.monotonic()

                # 发送电流
                cmd = RoboMasterMotor.pack_current(0x200, [500, 0, 0, 0])
                bus.send(cmd)

                # 读反馈
                read_feedback(bus, timeout=0.005)

                # 精确周期补偿
                elapsed = time.monotonic() - t0
                if elapsed < dt:
                    time.sleep(dt - elapsed)
        except KeyboardInterrupt:
            pass

        # --- 急停 ---
        print("\n[4] 急停 (所有电机零电流)")
        for stop_msg in RoboMasterMotor.stop_all():
            bus.send(stop_msg)
        print("  已发送急停指令")

        # 最终统计
        s = bus.stats()
        print(f"\n统计: TX={s['tx_count']}, RX={s['rx_count']}, "
              f"错误={s['tx_errors']}")


if __name__ == '__main__':
    main()
