---
tags:
  - rdk-x5
  - nexus
  - cambridge
date: 2026-03-02
---

# CamBridge — 摄像头图传与推理流水线

> PC 摄像头 → 板端 BPU 推理 → 结果回传浏览器。全链路 MJPEG，零额外依赖。

---

## 数据流

```mermaid
flowchart LR
    CAM["🎥 PC 摄像头"] -->|"MJPEG\n:9200/video"| INFER["🧠 remote_infer.py\nBPU 推理"]
    INFER -->|"标注帧\n:8080/video"| BROWSER["🖥️ 浏览器"]
    INFER -->|"/status JSON"| DASH["📊 Dashboard\nCPU/温度/FPS"]
    DISCOVER["cam_discover.py\nUDP+TCP 扫描"] -.->|"自动发现 PC IP"| INFER

    style INFER fill:#0f3460,stroke:#e94560,color:#eee
```

## 模块清单

| 模块 | 运行位置 | 职责 |
|------|----------|------|
| [[Linux开发/RDK_X5_Doc/cam_server.py]] | PC | MJPEG HTTP 服务器 + UDP 广播 |
| [[Linux开发/RDK_X5_Doc/cam_discover.py]] | 板端 | 自动发现 PC（UDP + 子网扫描双保险） |
| [[Linux开发/RDK_X5_Doc/remote_infer.py]] | 板端 | 一键推理 + 结果回传 + 系统监控 |
| [[Linux开发/RDK_X5_Doc/inference_server.py]] | 板端 | TCP 推理服务 (v1 方案) |
| [[Linux开发/RDK_X5_Doc/pc_client.py]] | PC | TCP 推理客户端 (v1 方案) |
| [[Linux开发/RDK_X5_Doc/cam_autostart_setup.bat]] | PC | cam_server 开机自启安装 |
| [[Linux开发/RDK_X5_Doc/test_cam.py]] | 板端 | 摄像头连通性测试 |

## 性能指标

| 指标 | 数值 |
|------|------|
| BPU 推理帧率 | 47 FPS |
| 图传带宽 | ~15 Mbps (MJPEG) |
| 端到端延迟 | 50-100 ms |
| CPU 开销 (含回传) | 9-10% |
| 内存占用 | ~1420 MB |

## 使用方法

```bash
# PC 端: 启动摄像头服务
python cam_server.py

# 板端: 一键推理
python3 ~/Robo_X5_Project/face_detect_project/remote_infer.py

# 浏览器查看: http://rdkx5-nexus.local:8080
```
