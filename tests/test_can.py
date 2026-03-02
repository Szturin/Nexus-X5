#!/usr/bin/env python3
"""
RDK X5 CAN 回环测试脚本
- 使用 python-can 库
- 自动配置 can0 回环模式
- 发送 + 接收验证
"""
import subprocess
import sys
import time

def setup_can(bitrate=500000):
    """配置 CAN 接口为回环模式"""
    cmds = [
        "sudo ip link set down can0",
        f"sudo ip link set can0 type can bitrate {bitrate}",
        "sudo ip link set can0 type can loopback on",
        "sudo ip link set up can0",
    ]
    print(f"[配置] can0 回环模式, 波特率 {bitrate}")
    for cmd in cmds:
        ret = subprocess.run(cmd.split(), capture_output=True, text=True)
        if ret.returncode != 0 and "already" not in ret.stderr:
            print(f"  ⚠️  {cmd}: {ret.stderr.strip()}")

    # 确认状态
    ret = subprocess.run("ip link show can0".split(), capture_output=True, text=True)
    if "UP" in ret.stdout:
        print(f"  ✅ can0 已启动")
    else:
        print(f"  ❌ can0 启动失败: {ret.stdout.strip()}")
        sys.exit(1)


def test_python_can():
    """使用 python-can 库测试"""
    import can

    bus = can.interface.Bus(channel='can0', interface='socketcan')
    print("\n[python-can] 库测试")
    print("=" * 50)

    # --- 测试 1: 标准帧 ---
    print("\n📨 测试 1: 发送标准 CAN 帧 (ID=0x123)")
    tx_msg = can.Message(
        arbitration_id=0x123,
        data=[0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x02, 0x03, 0x04],
        is_extended_id=False
    )
    bus.send(tx_msg)
    print(f"  TX → ID: 0x{tx_msg.arbitration_id:03X}  Data: {tx_msg.data.hex(' ')}")

    rx_msg = bus.recv(timeout=1.0)
    if rx_msg:
        print(f"  RX ← ID: 0x{rx_msg.arbitration_id:03X}  Data: {rx_msg.data.hex(' ')}")
        if rx_msg.data == tx_msg.data:
            print("  ✅ 数据匹配！")
        else:
            print("  ❌ 数据不匹配！")
    else:
        print("  ❌ 接收超时！")

    # --- 测试 2: 扩展帧 (29bit ID) ---
    print("\n📨 测试 2: 发送扩展 CAN 帧 (ID=0x18FF50E5)")
    tx_msg2 = can.Message(
        arbitration_id=0x18FF50E5,
        data=[0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88],
        is_extended_id=True
    )
    bus.send(tx_msg2)
    print(f"  TX → ID: 0x{tx_msg2.arbitration_id:08X}  Data: {tx_msg2.data.hex(' ')}")

    rx_msg2 = bus.recv(timeout=1.0)
    if rx_msg2:
        print(f"  RX ← ID: 0x{rx_msg2.arbitration_id:08X}  Data: {rx_msg2.data.hex(' ')}")
        if rx_msg2.data == tx_msg2.data:
            print("  ✅ 数据匹配！")
        else:
            print("  ❌ 数据不匹配！")
    else:
        print("  ❌ 接收超时！")

    # --- 测试 3: 批量发送 (模拟 RoboMaster 电调通信) ---
    print("\n📨 测试 3: 模拟 RoboMaster 电调通信 (ID=0x200, 4电机电流)")
    motor_currents = [1000, -500, 2000, 0]  # 4个电机的电流值
    data = b''
    for cur in motor_currents:
        data += cur.to_bytes(2, byteorder='big', signed=True)

    tx_msg3 = can.Message(
        arbitration_id=0x200,
        data=data,
        is_extended_id=False
    )
    bus.send(tx_msg3)
    print(f"  TX → ID: 0x{tx_msg3.arbitration_id:03X}  电流: {motor_currents}")
    print(f"        Raw: {tx_msg3.data.hex(' ')}")

    rx_msg3 = bus.recv(timeout=1.0)
    if rx_msg3:
        # 解析回来的电流
        rx_currents = []
        for i in range(4):
            val = int.from_bytes(rx_msg3.data[i*2:i*2+2], byteorder='big', signed=True)
            rx_currents.append(val)
        print(f"  RX ← ID: 0x{rx_msg3.arbitration_id:03X}  电流: {rx_currents}")
        if rx_currents == motor_currents:
            print("  ✅ 电调帧解析正确！")
        else:
            print("  ❌ 解析不匹配！")
    else:
        print("  ❌ 接收超时！")

    # --- 测试 4: 连续发送性能测试 ---
    print("\n📨 测试 4: 连续发送 100 帧性能测试")
    success = 0
    start = time.time()
    for i in range(100):
        tx = can.Message(arbitration_id=0x100 + (i % 16), data=[i & 0xFF] * 8, is_extended_id=False)
        bus.send(tx)
        rx = bus.recv(timeout=0.1)
        if rx and rx.data[0] == (i & 0xFF):
            success += 1
    elapsed = time.time() - start
    print(f"  发送: 100 帧")
    print(f"  成功: {success}/100")
    print(f"  耗时: {elapsed:.3f}s ({100/elapsed:.0f} fps)")
    if success == 100:
        print("  ✅ 100% 通过！")
    else:
        print(f"  ⚠️  丢帧 {100 - success} 帧")

    bus.shutdown()


def test_raw_socket():
    """使用原生 SocketCAN（零依赖方案）"""
    import socket
    import struct

    print("\n[原生 SocketCAN] 零依赖测试")
    print("=" * 50)

    sock = socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    sock.bind(('can0',))
    sock.settimeout(1.0)

    # 发送
    can_id = 0x456
    data = b'\xCA\xFE\xBA\xBE'
    can_dlc = len(data)
    # CAN frame: ID(4B) + DLC(1B) + pad(3B) + data(8B)
    frame = struct.pack("=IB3x8s", can_id, can_dlc, data.ljust(8, b'\x00'))
    sock.send(frame)
    print(f"  TX → ID: 0x{can_id:03X}  Data: {data.hex(' ')}")

    # 接收
    try:
        rx_frame = sock.recv(16)
        rx_id, rx_dlc = struct.unpack("=IB", rx_frame[:5])
        rx_data = rx_frame[8:8+rx_dlc]
        print(f"  RX ← ID: 0x{rx_id:03X}  Data: {rx_data.hex(' ')}")
        if rx_data == data:
            print("  ✅ 原生 socket 收发正常！")
        else:
            print("  ❌ 数据不匹配！")
    except socket.timeout:
        print("  ❌ 接收超时！")

    sock.close()


if __name__ == "__main__":
    print("🔌 RDK X5 CAN 回环测试")
    print("=" * 50)
    print(f"硬件: TCAN4550 (CAN FD 控制器)")
    print(f"接口: can0 (SocketCAN)")
    print()

    # 配置 CAN
    setup_can(bitrate=500000)

    # python-can 库测试
    test_python_can()

    # 原生 socket 测试
    test_raw_socket()

    print("\n" + "=" * 50)
    print("🎉 所有测试完成！")
