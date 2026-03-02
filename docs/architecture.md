---
tags:
  - rdk-x5
  - nexus
  - architecture
date: 2026-03-03
version: v1.2
---

# Nexus X5 — 系统架构总览

> **Nexus X5** 是基于地瓜机器人 RDK X5 构建的远程开发平台，实现 Windows PC 与边缘 AI 开发板的无缝协作。
> 本文档是整个系统的蓝图，定义子系统边界、数据流向和设计原则。

---

## 命名体系

| 层级      | 术语        | 含义             | 示例                             |
| ------- | --------- | -------------- | ------------------------------ |
| **平台**  | Nexus X5  | 整个开发平台         | —                              |
| **子系统** | Subsystem | 解决一个独立领域的完整方案  | DevLink, CamBridge, rdkcan     |
| **模块**  | Module    | 子系统内的单个可执行文件或库 | ssh_x5.sh, cambridge.server    |
| **服务**  | Service   | 板端长驻进程         | ResultStreamer, avahi-daemon  |

---

## 子系统一览

```mermaid
graph TB
    subgraph NEXUS["🔷 Nexus X5 Platform"]
        direction TB
        DL["🔗 DevLink<br/>远程连接基础设施"]
        CB["📷 CamBridge<br/>摄像头图传与推理"]
        CAN["⚡ rdkcan<br/>CAN 总线通信库"]
        SF["🔧 SysForge<br/>系统配置与运维"]
        DH["📚 DocHub<br/>文档与知识体系"]
    end

    PC["💻 Windows PC"] --> DL
    DL --> BOARD["🧠 RDK X5 Board"]
    PC --> CB
    CB --> BOARD
    CAN --> ESC["🔩 C620 电调 / 外设"]
    SF --> BOARD
    DH --> PC

    style NEXUS fill:#1a1a2e,stroke:#e94560,color:#eee
    style DL fill:#0f3460,stroke:#53a8b6,color:#eee
    style CB fill:#0f3460,stroke:#53a8b6,color:#eee
    style CAN fill:#0f3460,stroke:#53a8b6,color:#eee
    style SF fill:#0f3460,stroke:#53a8b6,color:#eee
    style DH fill:#0f3460,stroke:#53a8b6,color:#eee
```

| 子系统           | 职责              | 核心模块                                                   | 详细文档                                               |
| ------------- | --------------- | ------------------------------------------------------ | -------------------------------------------------- |
| **DevLink**   | PC ↔ 板子的连接通道    | ssh_x5.sh, SSH Config, mDNS, 密钥对                       | [[Linux开发/RDK_X5_Doc/nexus/DevLink 子系统]]           |
| **CamBridge** | 摄像头图传 Python 库  | CamServer, RemoteCamera, ResultStreamer, SystemMonitor | [[Linux开发/nexus-x5/docs/subsystems/CamBridge 子系统]] |
| **rdkcan**    | CAN/CAN FD 总线通信 | CANBus, RoboMasterMotor, selftest                      | [[Linux开发/RDK_X5_Doc/nexus/rdkcan 子系统]]            |
| **SysForge**  | 系统优化与运维工具       | motd_setup, mirror_optimize, hostname                  | [[Linux开发/RDK_X5_Doc/nexus/SysForge 子系统]]          |
| **DocHub**    | 离线文档 + AI 上下文   | rdk_doc_repo, CLAUDE.md, Skill                         | [[Linux开发/RDK_X5_Doc/nexus/DocHub 子系统]]            |

---

## 全局数据流

```mermaid
flowchart LR
    subgraph PC["💻 Windows PC"]
        CAM[摄像头]
        WSL[WSL2]
        BROWSER[浏览器]
        VAULT[Obsidian Vault]
        CLAUDE[Claude Agent]
    end

    subgraph BOARD["🧠 RDK X5  ·  rdkx5-nexus"]
        SSH_D[sshd]
        AVAHI[avahi-daemon]
        MOTD[MOTD v3.1]
        BPU[BPU Bayes-e]
        INFER[cambridge 推理应用]
        CANBUS[rdkcan · CANBus]
        SOCKETCAN[SocketCAN · can0]
    end

    subgraph FIELD["🔩 外设"]
        ESC[C620 电调]
        MOTOR[M3508 电机]
        SENSOR[传感器]
    end

    %% DevLink 数据流
    CLAUDE -->|"命令"| WSL
    WSL -->|"SSH (mDNS)"| SSH_D
    AVAHI -.->|"rdkx5-nexus.local"| WSL

    %% CamBridge 数据流
    CAM -->|"MJPEG :9200"| INFER
    INFER -->|"BPU 推理"| BPU
    INFER -->|"ResultStreamer :8080"| BROWSER

    %% CAN 数据流
    CANBUS -->|"电流指令"| SOCKETCAN
    SOCKETCAN -->|"CAN 帧"| ESC
    ESC -->|"驱动"| MOTOR
    ESC -->|"反馈帧"| SOCKETCAN
    SOCKETCAN -->|"角度/转速/温度"| CANBUS

    %% 文档流
    VAULT -.->|"CLAUDE.md"| CLAUDE

    %% MOTD
    SSH_D -->|"登录触发"| MOTD
```

---

## 技术栈

### 硬件层

| 组件 | 规格 |
|------|------|
| SoC | 旭日 5 (Sunrise 5)，8 核 Cortex-A55 @ 1.2 GHz |
| BPU | Bayes-e 架构，10 TOPS (INT8) |
| 内存 | 8 GB LPDDR4x |
| 存储 | 57 GB eMMC |
| CAN | TCAN4550 SPI-to-CAN FD 控制器 |
| 网络 | 千兆以太网 + Wi-Fi 5 (802.11ac) |
| USB | USB 3.0 Type-C (OTG + Gadget 网络) |

### 软件层

| 层级 | 技术 | 版本 |
|------|------|------|
| 内核 | Linux (aarch64) | 6.1.83 |
| 发行版 | Ubuntu | 22.04.5 LTS |
| BSP | D-Robotics hobot 全家桶 | 3.0.x |
| 推理运行时 | hobot-dnn / bpu_infer_lib | 3.0.1 / 1.0.2 |
| 机器人 OS | TROS (ROS2 Humble 超集) | 2.4.5 |
| CAN 驱动 | Linux SocketCAN | 内核内置 |
| 服务发现 | avahi-daemon (mDNS) | 系统自带 |
| Python | CPython | 3.10 |
| 视觉 | OpenCV | 4.10.0 |
| CAN 库 | python-can | 4.6.1 |

### 开发侧 (Windows PC)

| 工具 | 用途 |
|------|------|
| WSL2 (Ubuntu) | SSH 桥接层，解决 Claude 沙盒限制 |
| Obsidian | 知识管理 + 文档中心 |
| Claude Code | AI 辅助开发 + rdkx5 Skill |
| PowerShell 7 | Windows 端脚本 |

---

## 连接拓扑

```mermaid
graph LR
    subgraph WIN["Windows"]
        PS[PowerShell]
        WSLBOX[WSL2 Ubuntu]
    end

    subgraph NET["局域网"]
        WIFI["Wi-Fi (DHCP)"]
        USB["USB Gadget<br/>192.168.128.10"]
        MDNS["mDNS 广播<br/>rdkx5-nexus.local"]
    end

    subgraph RDK["RDK X5"]
        WLAN["wlan0<br/>动态 IP"]
        USB0["usb0<br/>192.168.128.10"]
        AVAHI2["avahi-daemon"]
        SSHD2["sshd :22"]
    end

    PS -->|"wsl -e ssh nexus"| WSLBOX
    WSLBOX -->|"mDNS 解析"| MDNS
    MDNS -.->|"rdkx5-nexus.local → IP"| WIFI
    WSLBOX -->|"SSH 密钥认证"| SSHD2
    WIFI --- WLAN
    USB --- USB0
    AVAHI2 -->|"广播"| MDNS

    style RDK fill:#1a1a2e,stroke:#e94560,color:#eee
    style NET fill:#16213e,stroke:#533483,color:#eee
```

**双通道冗余**:
- **主通道**: Wi-Fi → mDNS (`rdkx5-nexus.local`) → SSH，IP 随便变
- **备用通道**: USB Type-C → 固定 `192.168.128.10` → SSH，断网也能连

**认证体系**:
- 你 → 板子: ED25519 私钥 (`id_rdk_x5`)，板子 `authorized_keys` 已注册
- 板子 → 你: 主机指纹 `SHA256:FZosL+VH...`，冒充会被 SSH 警告

---

## 板端目录结构

```
/home/sunrise/
├── Robo_X5_Project/              ← 所有项目根目录
│   ├── can/                      ← CAN 通信
│   │   ├── rdkcan/               ← rdkcan v1.0.0 库
│   │   │   ├── __init__.py
│   │   │   ├── bus.py            ← CANBus 类
│   │   │   ├── protocol.py       ← RoboMaster 电调协议
│   │   │   └── utils.py          ← 接口配置 / 自检 / 状态
│   │   ├── test_can.py           ← 原始回环测试
│   │   └── test_rdkcan.py        ← 库综合验证 (28/29 pass)
│   ├── cambridge/                  ← 摄像头图传 Python 库 (v1.0.0)
│   │   ├── __init__.py             ←   包入口, 公开 API
│   │   ├── server.py               ←   PC 端 CamServer
│   │   ├── discover.py             ←   find_cam_server + RemoteCamera
│   │   ├── streamer.py             ←   ResultStreamer + Dashboard
│   │   ├── monitor.py              ←   SystemMonitor
│   │   ├── tros.py                 ←   ROS2 节点封装
│   │   └── examples/
│   │       └── yolo_tros_node.py   ←   YOLO BPU 推理示例
│   ├── face_detect_project/        ← 人脸情绪检测
│   │   ├── main.py                 ← BPU_Detect 类 (YOLOv5)
│   │   └── face_detect_demo_640.bin  ← BPU 模型 (8类情绪)
│   └── rdk_model_zoo/            ← D-Robotics 模型仓库
│       └── demos/                ← 分类/检测/LLM/OCR/...
└── .bashrc                       ← PYTHONPATH 已配置 rdkcan
```

---

## 设计原则

### 1. 分层解耦

```
┌─────────────────────────────────────────┐
│         应用层 (Application)             │  ← 你写的业务逻辑
│   PID 控制器 · 目标跟踪 · 路径规划         │
├─────────────────────────────────────────┤
│         通信层 (Communication)            │  ← rdkcan / CamBridge
│   CANBus 收发 · MJPEG 图传 · 协议解析      │
├─────────────────────────────────────────┤
│         基础设施层 (Infrastructure)        │  ← DevLink / SysForge
│   SSH 桥接 · mDNS · 镜像源 · MOTD          │
├─────────────────────────────────────────┤
│         硬件抽象层 (HAL)                   │  ← Linux 内核
│   SocketCAN · V4L2 · GPIO · BPU Driver    │
├─────────────────────────────────────────┤
│         硬件 (Hardware)                    │  ← RDK X5 Board
│   Sunrise 5 · TCAN4550 · Wi-Fi · USB      │
└─────────────────────────────────────────┘
```

每层只依赖下一层，上层变化不影响下层。rdkcan 不关心你用它做 PID 还是数据采集；DevLink 不关心你连上板子后要干什么。

### 2. 大脑-肌肉分离

RDK X5 是大脑（感知 + 决策），不是肌肉（实时控制）：

| 职责 | 执行者 | 频率 |
|------|--------|------|
| 视觉感知 | BPU (10 TOPS) | 30-50 Hz |
| 运动决策 | Python PID | 100-200 Hz |
| 速度/位置环 | Python + rdkcan | 100-200 Hz |
| 电流环 | **C620 电调内部** | 10 kHz |
| FOC 换相 | **电调硬件** | 20+ kHz |

> RDK X5 通过 CAN 总线发"目标电流值"，电调内部完成 10kHz 电流环闭环。
> 你不需要在 Linux 上跑微秒级中断——那是电调的活。

### 3. 零配置连接

开机即用，不依赖固定 IP、手动配置或特殊驱动：

- **mDNS**: 板子自动广播 `rdkx5-nexus.local`，IP 怎么变都能找到
- **SSH 密钥**: 双向认证，多块板子也不会连错
- **PYTHONPATH**: `.bashrc` 已配置，任何目录都能 `import rdkcan`
- **CAN 自动配置**: `CANBus(bitrate=1000000)` 构造时自动执行 `ip link set`

### 4. 奥卡姆剃刀

每个子系统用最简单的方案解决问题：

| 需求     | 没选的方案              | 选的方案           | 理由                |
| ------ | ------------------ | -------------- | ----------------- |
| 图传     | H.264/RTSP         | MJPEG/HTTP     | OpenCV 原生支持，零额外依赖 |
| 设备发现   | 静态 IP              | mDNS + avahi   | 零配置，IP 变化透明       |
| CAN 通信 | 自己撸 socket         | python-can 封装  | 成熟库，省 500 行代码     |
| 监控面板   | Grafana/Prometheus | 内嵌 HTML + JSON | 零安装，一个 .py 搞定     |
| 远程执行   | Ansible/SaltStack  | 一个 shell 脚本    | 就一块板子，不需要集群工具     |

---

## 版本演进

| 版本   | 日期         | 里程碑                                                   |
| ---- | ---------- | ----------------------------------------------------- |
| v1.0 | 2026-03-02 | DevLink + CamBridge + SysForge + DocHub               |
| v1.1 | 2026-03-02 | + rdkcan CAN 通信库 · MOTD v3.1 · hostname `rdkx5-nexus` |
| v1.2 | 2026-03-03 | cambridge 重构为 Python 库 · RemoteCamera 零延迟 · YOLOv8 BPU DFL 解码 |
| v2.0 | 规划中        | PID 控制器模块 · 多模型热切换 · systemd 服务化                      |
|      |            |                                                       |

---

## 快速入门

```bash
# 1. 进入 WSL
wsl

# 2. 连接板子
ssh nexus

# 3. CAN 自检
cd ~/Robo_X5_Project/can
python3 -c "from rdkcan import selftest; print(selftest('can0'))"

# 4. 摄像头推理 (PC 先启动 python -m cambridge.server)
cd ~/Robo_X5_Project
python3 cambridge/examples/yolo_tros_node.py --model /opt/hobot/model/x5/basic/yolov8_640x640_nv12.bin
# 浏览器打开 http://rdkx5-nexus.local:8080
```
