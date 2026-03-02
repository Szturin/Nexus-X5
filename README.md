<div align="center">

# Nexus X5

**RDK X5 远程开发平台 — Remote Development Platform for RDK X5**

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-RDK%20X5-orange.svg)](https://developer.d-robotics.cc/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[中文](#概述) · [English](#overview) · [快速开始](#快速开始) · [Quick Start](#quick-start)

</div>

---

## 概述

Nexus X5 是基于地瓜机器人 **RDK X5** (Sunrise 5 / BPU 10 TOPS) 构建的远程开发平台，提供：

- **rdkcan** — CAN/CAN FD 通信库，内置 RoboMaster 电调协议
- **CamBridge** — PC 摄像头 → 板端 BPU 推理 → 浏览器实时查看
- **DevLink** — WSL SSH 桥接，mDNS 自动发现，断电重连
- **SysForge** — 系统优化工具（MOTD、镜像源、环境配置）

## Overview

Nexus X5 is a remote development platform built on the D-Robotics **RDK X5** (Sunrise 5 / BPU 10 TOPS), featuring:

- **rdkcan** — CAN/CAN FD communication library with RoboMaster ESC protocol support
- **CamBridge** — PC camera → on-board BPU inference → browser live view
- **DevLink** — WSL SSH bridge with mDNS auto-discovery and seamless reconnection
- **SysForge** — System optimization tools (MOTD, mirrors, environment setup)

---

## 硬件要求 / Hardware

| 组件 | 规格 |
|------|------|
| 开发板 | RDK X5 (Sunrise 5, 8-core A55, 8GB RAM) |
| BPU | Bayes-e, 10 TOPS (INT8) |
| CAN | TCAN4550 SPI-to-CAN FD 控制器 |
| 网络 | Wi-Fi 5 或千兆以太网 |
| PC | Windows 10/11 + WSL2 |

---

## 项目结构 / Structure

```
nexus-x5/
├── rdkcan/                 # CAN 总线通信库
│   ├── __init__.py         #   包入口 + 公开 API
│   ├── bus.py              #   CANBus 类 (收发/周期/统计)
│   ├── protocol.py         #   RoboMaster 电调协议
│   └── utils.py            #   接口配置 / 自检 / 状态查询
│
├── cambridge/              # 摄像头图传 Python 库 (v1.0.0)
│   ├── __init__.py         #   包入口 + 公开 API
│   ├── server.py           #   PC 端 CamServer (MJPEG :9200 + UDP 广播)
│   ├── discover.py         #   find_cam_server() + RemoteCamera (零延迟)
│   ├── streamer.py         #   ResultStreamer (MJPEG 回传 + Dashboard :8080)
│   ├── monitor.py          #   SystemMonitor (CPU/温度/内存)
│   ├── tros.py             #   ROS2 节点封装 (CamBridgePublisher/Streamer)
│   └── examples/
│       └── yolo_tros_node.py  # YOLO BPU 推理完整示例
│
├── tools/                  # 系统工具
│   ├── ssh_x5.sh           #   SSH 命令封装
│   ├── motd_setup.sh       #   登录界面 (MOTD v3.1)
│   └── mirror_optimize.sh  #   镜像源一键优化
│
├── scripts/                # 辅助脚本
│   ├── setup_board.sh      #   板端交互式部署向导 (7 步)
│   ├── cam_autostart_setup.bat  # PC CamServer 开机自启安装
│   ├── cam_autostart_remove.bat # PC CamServer 开机自启卸载
│   └── fix_ssh_config.ps1  #   Windows SSH 配置修复
│
├── tests/                  # 测试
│   ├── test_can.py         #   CAN 回环测试
│   ├── test_rdkcan.py      #   rdkcan 综合验证
│   └── test_cam.py         #   摄像头连通性测试
│
├── examples/               # 使用示例
│   ├── basic_can.py        #   CAN 基础收发
│   ├── motor_control.py    #   RoboMaster 电机控制
│   └── camera_infer.py     #   摄像头推理流程
│
├── docs/                   # 文档
│   └── architecture.md     #   架构设计文档
│
├── README.md
├── LICENSE                 # MIT
└── pyproject.toml          # Python 包配置
```

---

## 快速开始

### 1. PC 端配置（Windows）

```bash
# 克隆仓库
git clone https://github.com/Szturin/Nexus-X5.git
cd nexus-x5

# 配置 WSL SSH 免密连接（首次）
wsl ssh-keygen -t ed25519 -f ~/.ssh/id_rdk_x5 -N ""
wsl ssh-copy-id -i ~/.ssh/id_rdk_x5.pub sunrise@<板子IP>

# 在 WSL ~/.ssh/config 中添加:
#   Host nexus
#       HostName rdkx5-nexus.local
#       User sunrise
#       IdentityFile ~/.ssh/id_rdk_x5
#       StrictHostKeyChecking no

# 验证连接
wsl ssh nexus "echo ok"
```

**摄像头开机自启（可选）**:

```bash
# 安装: 开机后 PC 自动后台运行 cambridge.server (CamServer)
scripts\cam_autostart_setup.bat

# 卸载
scripts\cam_autostart_remove.bat
```

### 2. 板端部署（在 PC 的 WSL 中运行）

```bash
# 进入 WSL
wsl

# 交互式 7 步部署向导 — 脚本通过 SSH 自动操作板子
cd /mnt/s/0_Obsidian/my_study_library/my_blog/Linux开发/nexus-x5
bash scripts/setup_board.sh          # 默认连接 Host nexus
bash scripts/setup_board.sh nexus    # 或指定目标

# 手动部署 rdkcan（替代方案）
scp -r rdkcan/ nexus:~/Robo_X5_Project/can/
```

> 部署向导 7 步：连通性检查 → 主机名配置 → rdkcan 部署 → MOTD 安装 → 镜像源优化 → 环境配置 → 验证报告。每步显示当前状态，可 Y/n 跳过。

### 3. CAN 通信（板端）

```python
from rdkcan import CANBus, RoboMasterMotor, selftest

# 回环自检
result = selftest('can0', count=100)
print(f"通过率: {result['received']}/{result['sent']}, {result['fps']} fps")

# 电调控制
with CANBus(bitrate=1000000) as bus:
    cmd = RoboMasterMotor.pack_current(0x200, [1000, -500, 2000, 0])
    bus.send(cmd)

    msg = bus.recv(timeout=0.01)
    if msg:
        fb = RoboMasterMotor.parse_feedback(msg)
        print(f"电机{fb['motor_id']}: {fb['speed']}rpm, {fb['temperature']}°C")
```

### 4. 摄像头推理

```bash
# PC 端: 启动摄像头服务 (或已通过 bat 开机自启)
python -m cambridge.server

# 板端: YOLO 推理 + Dashboard
python3 cambridge/examples/yolo_tros_node.py \
    --model /opt/hobot/model/x5/basic/yolov8_640x640_nv12.bin

# 浏览器打开: http://rdkx5-nexus.local:8080
```

```
PC 摄像头 ──MJPEG:9200──→ RemoteCamera(自动发现)
                           ↓
                     BPU 推理 (18 FPS)
                           ↓
               ResultStreamer ──MJPEG:8080──→ 浏览器 Dashboard
                                  │
                           /status JSON ──→ JS 面板
                           (CPU/温度/内存/FPS/检测数)
```

## Quick Start

### 1. PC Setup (Windows)

```bash
git clone https://github.com/Szturin/Nexus-X5.git
cd nexus-x5

# Set up WSL SSH key auth (first time)
wsl ssh-keygen -t ed25519 -f ~/.ssh/id_rdk_x5 -N ""
wsl ssh-copy-id -i ~/.ssh/id_rdk_x5.pub sunrise@<board-ip>

# Auto-start camera server on boot (optional)
scripts\cam_autostart_setup.bat
```

### 2. Deploy to Board (run in WSL on PC)

```bash
wsl
cd /mnt/.../nexus-x5
bash scripts/setup_board.sh    # deploys to board via SSH automatically
```

### 3. CAN Communication (on board)

```python
from rdkcan import CANBus, RoboMasterMotor, selftest

# Loopback self-test
result = selftest('can0', count=100)
assert result['passed']

# Motor control
with CANBus(bitrate=1000000) as bus:
    cmd = RoboMasterMotor.pack_current(0x200, [1000, -500, 2000, 0])
    bus.send(cmd)
```

### 4. Camera Inference

```bash
# PC: start camera server (or auto-started via bat)
python -m cambridge.server

# Board: YOLO inference + dashboard
python3 cambridge/examples/yolo_tros_node.py \
    --model /opt/hobot/model/x5/basic/yolov8_640x640_nv12.bin

# Browser: http://rdkx5-nexus.local:8080
```

---

## rdkcan API

### CANBus

| 方法 | 说明 |
|------|------|
| `CANBus(channel, bitrate, fd, loopback)` | 构造，自动配置接口 |
| `send(msg)` | 发送 CAN Message |
| `send_raw(can_id, data)` | 发送原始帧 |
| `recv(timeout)` | 接收一帧 |
| `recv_match(can_id, timeout)` | 接收指定 ID |
| `send_periodic(msg, period)` | 周期发送 |
| `flush()` | 清空接收缓冲区 |
| `stats()` | 收发统计 |
| `close()` | 关闭 (支持 `with` 语句) |

### RoboMasterMotor

| 方法 | 说明 |
|------|------|
| `pack_current(group_id, currents)` | 打包电流指令 (0x200 / 0x1FF) |
| `parse_feedback(msg)` | 解析反馈帧 → {motor_id, angle, speed, current, temperature} |
| `stop_all()` | 生成全电机急停帧 |
| `motor_id_to_feedback_id(id)` | 电机编号 → CAN ID |

### 工具函数

| 函数 | 说明 |
|------|------|
| `selftest(channel, count)` | 回环自检 |
| `configure(channel, bitrate)` | 配置接口 |
| `get_status(channel)` | 查询接口状态 |
| `list_interfaces()` | 列出所有 CAN 接口 |
| `shutdown(channel)` | 关闭接口 |

---

## 系统架构

```
Windows PC                              RDK X5 (rdkx5-nexus)
┌─────────────┐                    ┌──────────────────────┐
│ WSL2        │───SSH (mDNS)──────→│ sshd                 │
│ CamServer   │───MJPEG :9200─────→│ cambridge (BPU)      │
│ Browser     │←──MJPEG :8080──────│   └─ ResultStreamer   │
│ Obsidian    │                    │ rdkcan               │
│ Claude Code │                    │   └─ CAN Bus ──→ ESC │
└─────────────┘                    └──────────────────────┘
```

详细架构文档: [docs/architecture.md](docs/architecture.md)

---

## 测试

```bash
# 板端执行
cd ~/Robo_X5_Project/can
python3 -m pytest tests/ -v

# 或直接运行
python3 tests/test_rdkcan.py
```

---

## 依赖 / Dependencies

**板端 (RDK X5)**:
- Python >= 3.10
- python-can >= 4.0
- OpenCV >= 4.0
- NumPy >= 1.20

**PC 端 (Windows)**:
- Windows 10/11 + WSL2 (SSH 桥接 + mDNS 解析)
- Python >= 3.8
- OpenCV >= 4.0 (摄像头图传)
- SSH 密钥对 (ED25519，WSL 内生成)

---

## 贡献 / Contributing

欢迎 Issue 和 PR。请确保：

1. 代码风格遵循 PEP 8
2. Docstring 使用 Google 风格
3. 注释使用中文，变量名使用英文
4. 新功能附带测试

---

## 许可 / License

[MIT License](LICENSE) - 随便用，注明出处即可。

---

## 致谢 / Acknowledgments

- [D-Robotics](https://developer.d-robotics.cc/) — RDK X5 硬件与文档
- [python-can](https://github.com/hardbyte/python-can) — CAN 总线 Python 封装
- [RDK Model Zoo](https://github.com/D-Robotics/rdk_model_zoo) — BPU 模型样例

---

<div align="center">

**Nexus X5** — 连接 PC 与边缘 AI 的开发枢纽

*Built with RDK X5 · Powered by BPU Bayes-e · Made in China*

</div>
