#!/usr/bin/env python3
"""rdkcan 库综合验证脚本。"""
import sys
sys.path.insert(0, '/home/sunrise')

from rdkcan import CANBus, RoboMasterMotor, selftest, get_status, list_interfaces
from rdkcan.utils import configure
from can import Message

passed = 0
total = 0

def check(name, condition):
    global passed, total
    total += 1
    if condition:
        passed += 1
        print(f'  [OK] {name}')
    else:
        print(f'  [FAIL] {name}')

print('=== rdkcan v1.0.0 综合验证 ===')
print()

# 1. 接口发现
print('[1] 接口发现')
ifaces = list_interfaces()
check('list_interfaces 返回 can0', 'can0' in ifaces)

# 2. 回环自检 (100帧)
print('[2] 回环自检 (100帧)')
r = selftest('can0', bitrate=500000, count=100)
check('sent == 100', r['sent'] == 100)
check('received == 100', r['received'] == 100)
check('match == 100', r['match'] == 100)
check('passed == True', r['passed'] is True)
check('lost == 0', r['lost'] == 0)
print(f'     fps = {r["fps"]}')

# 3. CANBus 类收发
print('[3] CANBus 类收发')
configure('can0', bitrate=1000000, loopback=True)
with CANBus('can0', bitrate=1000000, auto_configure=False) as bus:
    # RoboMaster 电流指令
    cmd = RoboMasterMotor.pack_current(0x200, [1000, -500, 2000, 0])
    bus.send(cmd)
    rx = bus.recv(timeout=1.0)
    check('RM 帧收发', rx is not None and rx.arbitration_id == 0x200)
    check('RM 数据一致', rx is not None and rx.data == cmd.data)

    # 原始帧
    bus.send_raw(0x123, b'\xDE\xAD\xBE\xEF')
    rx2 = bus.recv(timeout=1.0)
    check('原始帧收发', rx2 is not None and rx2.arbitration_id == 0x123)
    check('原始帧数据', rx2 is not None and rx2.data[:4] == b'\xDE\xAD\xBE\xEF')

    # 统计
    s = bus.stats()
    check('TX 计数 == 2', s['tx_count'] == 2)
    check('RX 计数 == 2', s['rx_count'] == 2)
    check('TX 错误 == 0', s['tx_errors'] == 0)

    # flush
    bus.send_raw(0x100, b'\x01\x02')
    flushed = bus.flush()
    check('flush 清空缓冲', flushed >= 1)

    # repr
    r_str = repr(bus)
    check('repr 包含 open', 'open' in r_str)

# 4. RoboMaster 协议解析
print('[4] RoboMaster 协议解析')
fb_msg = Message(
    arbitration_id=0x201,
    data=bytes([0x10, 0x00, 0x00, 0x64, 0x03, 0xE8, 0x28, 0x00]),
)
data = RoboMasterMotor.parse_feedback(fb_msg)
check('motor_id == 1', data['motor_id'] == 1)
check('angle == 4096', data['angle'] == 0x1000)
check('speed == 100', data['speed'] == 100)
check('current == 1000', data['current'] == 1000)
check('temperature == 40', data['temperature'] == 40)

# 非反馈帧返回 None
none_msg = Message(arbitration_id=0x100, data=b'\x00' * 8)
check('非反馈帧返回 None', RoboMasterMotor.parse_feedback(none_msg) is None)

# 急停
stops = RoboMasterMotor.stop_all()
check('急停返回 2 帧', len(stops) == 2)
check('急停帧 ID 正确', stops[0].arbitration_id == 0x200 and stops[1].arbitration_id == 0x1FF)

# motor_id 转换
check('motor 1 -> 0x201', RoboMasterMotor.motor_id_to_feedback_id(1) == 0x201)
check('motor 8 -> 0x208', RoboMasterMotor.motor_id_to_feedback_id(8) == 0x208)

# 5. GenericProtocol
print('[5] GenericProtocol')
from rdkcan import GenericProtocol
packed = GenericProtocol.pack_int16_be([100, -200, 300])
check('pack_int16_be 长度', len(packed) == 6)
unpacked = GenericProtocol.unpack_int16_be(packed)
check('unpack_int16_be 还原', unpacked == [100, -200, 300])

# 6. 接口状态
print('[6] 接口状态')
status = get_status('can0')
check('状态包含 channel', status['channel'] == 'can0')
check('状态包含 state', status['state'] in ('UP', 'DOWN'))

# 汇总
print()
print(f'=== 结果: {passed}/{total} 通过 ===')
if passed == total:
    print('ALL PASSED')
else:
    print(f'FAILED: {total - passed} 项未通过')
    sys.exit(1)
