---
tags:
  - rdk-x5
  - nexus
  - cambridge
date: 2026-03-03
---

# CamBridge — 摄像头图传 Python 库

> PC 摄像头 → 板端 BPU 推理 → 结果回传浏览器。全链路 MJPEG，零额外依赖。
>
> **v2.0**: 已从散装脚本重构为可复用 Python 包，`from cambridge import RemoteCamera` 即可使用。

---

## 数据流

```mermaid
flowchart LR
    CAM["🎥 PC 摄像头"] -->|"MJPEG\n:9200/video"| RC["RemoteCamera\n自动发现 PC"]
    RC -->|"numpy frame"| APP["🧠 应用层\nYOLO / 人脸 / 自定义"]
    APP -->|"标注帧"| RS["ResultStreamer\n:8080/video"]
    RS -->|"MJPEG + JSON"| BROWSER["🖥️ 浏览器 Dashboard"]
    SM["SystemMonitor\nCPU/温度/内存"] -.->|"实时指标"| RS

    style RC fill:#0f3460,stroke:#e94560,color:#eee
    style RS fill:#0f3460,stroke:#e94560,color:#eee
```

## 模块清单

| 模块 | 位置 | 职责 |
|------|------|------|
| `server.py` | PC | CamServer 类 — MJPEG HTTP 服务器 + UDP 广播 |
| `discover.py` | 板端 | find_cam_server() 自动发现 + RemoteCamera 封装 |
| `streamer.py` | 板端 | ResultStreamer — 结果 MJPEG 回传 + Dashboard |
| `monitor.py` | 板端 | SystemMonitor — CPU/温度/内存/负载采集 |
| `tros.py` | 板端 | CamBridgePublisher / CamBridgeStreamer — ROS2 节点 |
| `__init__.py` | 通用 | 包入口，v1.0.0，公开 API 导出 |

### 示例

| 示例 | 说明 |
|------|------|
| `examples/yolo_tros_node.py` | TROS + YOLOv8 BPU 推理 + cambridge 全链路演示 |

## 公开 API

```python
from cambridge import (
    CamServer,         # PC 端: MJPEG 摄像头服务器
    RemoteCamera,      # 板端: 自动发现 + 读帧 (兼容 cv2.VideoCapture)
    ResultStreamer,     # 板端: 结果回传 MJPEG + Dashboard
    SystemMonitor,     # 板端: CPU/温度/内存监控
    find_cam_server,   # 板端: UDP + TCP 子网扫描发现 PC
    get_local_ip,      # 工具: 获取本机 IP
    DiscoveryError,    # 异常: 发现失败
    ConnectionError_,  # 异常: 连接失败
)
```

## 关键特性

### RemoteCamera — 后台线程零延迟

```python
with RemoteCamera() as cam:      # 自动发现 PC, 后台线程持续读帧
    ret, frame = cam.read()       # 始终返回最新帧, 无缓冲延迟
```

- 后台 daemon 线程持续 `cap.read()`, 丢弃旧帧
- `read()` 从 `_latest` 取最新帧, 零排队
- 断线自动重连 (`auto_reconnect=True`)

### ResultStreamer — 内嵌 Dashboard

```python
streamer = ResultStreamer(port=8080, monitor=monitor, title="YOLO")
streamer.start()
streamer.update(annotated_frame)        # 推送标注帧
streamer.set_metrics(fps=18, det_count=3)  # 推送指标
```

| 端点 | 内容 |
|------|------|
| `:8080/` | HTML Dashboard (视频 + 监控面板) |
| `:8080/video` | MJPEG 实时流 |
| `:8080/snapshot` | 单帧 JPEG |
| `:8080/status` | JSON 状态 (FPS/检测数/系统指标) |

### find_cam_server — 双重发现

1. **UDP 广播** (快, 但可能被防火墙拦)
2. **子网 TCP 扫描** (慢但可靠, 50 并发探测 254 地址)

## 性能指标

| 指标 | 数值 | 说明 |
|------|------|------|
| BPU YOLOv8 推理 | 18 FPS | 640×640 NV12 模型 |
| BPU YOLOv5 推理 | 47 FPS | 人脸检测 640 模型 |
| 图传带宽 | ~15 Mbps | MJPEG 640×480 |
| 端到端延迟 | ~60 ms | 后台线程优化后 |
| CPU 开销 | ~14% | 含推理 + 回传 |
| 内存占用 | ~700 MB | YOLOv8 + cambridge |

## 使用方法

```bash
# === PC 端 ===
python -m cambridge.server             # 启动 CamServer (:9200)

# === 板端 ===
cd ~/Robo_X5_Project

# 方式 1: YOLO TROS 示例
python3 cambridge/examples/yolo_tros_node.py \
    --model /opt/hobot/model/x5/basic/yolov8_640x640_nv12.bin

# 方式 2: 自定义推理 (只需 ~10 行 cambridge 代码)
python3 your_inference.py

# === 浏览器 ===
http://rdkx5-nexus.local:8080          # 实时标注 + 系统监控
```

### 最简推理模板

```python
from cambridge import RemoteCamera, ResultStreamer, SystemMonitor

# 基础设施 (~6 行)
cam = RemoteCamera()                          # 自动发现 PC
monitor = SystemMonitor(interval=1.0)
monitor.start()
streamer = ResultStreamer(port=8080, monitor=monitor)
streamer.start()

# 业务循环
while True:
    ret, frame = cam.read()
    results = your_model.detect(frame)        # 你的推理代码
    annotated = draw(frame, results)
    streamer.update(annotated)
    streamer.set_metrics(fps=fps, det_count=len(results))
```

## 板端目录结构

```
~/Robo_X5_Project/cambridge/
├── __init__.py          # 包入口 v1.0.0
├── server.py            # PC 端 CamServer
├── discover.py          # find_cam_server + RemoteCamera
├── streamer.py          # ResultStreamer + Dashboard HTML
├── monitor.py           # SystemMonitor
├── tros.py              # ROS2 节点封装
└── examples/
    └── yolo_tros_node.py  # YOLO BPU 推理示例
```

## 与旧版对比

| 维度 | v1 (散装脚本) | v2 (cambridge 库) |
|------|---------------|-------------------|
| 文件 | cam_server.py + cam_discover.py + remote_infer.py | `from cambridge import ...` |
| 复用 | 复制粘贴 | `pip install` 级别 import |
| 推理集成 | 改 remote_infer.py 400 行 | 业务代码 + ~6 行基础设施 |
| 延迟 | OpenCV 缓冲排队 | 后台线程零延迟 |
| ROS2 | 不支持 | tros.py 提供节点封装 |
| YOLO | 仅 YOLOv5 | YOLOv5 + YOLOv8 BPU 自动识别 |
