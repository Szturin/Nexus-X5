#!/usr/bin/env python3
"""CamBridge 摄像头推理示例。

演示完整的 PC 摄像头 → 板端 BPU 推理 → 浏览器查看 流程。

使用方法:
    1. PC 端启动摄像头服务:
       python cambridge/cam_server.py

    2. 板端运行推理 (自动发现 PC):
       python3 cambridge/remote_infer.py

    3. 浏览器打开:
       http://rdkx5-nexus.local:8080
"""

# 本文件仅作使用说明，实际代码在 cambridge/ 目录下。
# 以下是简化的调用流程示例:

print("""
CamBridge 图传系统使用指南
========================

1. PC 端 (Windows):
   > python cambridge/cam_server.py
   - 启动 MJPEG 服务器 (端口 9200)
   - 启动 UDP 广播 (端口 9201, 供板端自动发现)
   - 浏览器 http://localhost:9200 可预览

2. 板端 (RDK X5):
   $ python3 cambridge/remote_infer.py
   - 自动发现 PC 的 cam_server
   - 读取 MJPEG 视频流
   - BPU 推理 (YOLOv5, ~47 FPS)
   - 回传标注帧到 :8080

3. 查看结果:
   浏览器打开 http://rdkx5-nexus.local:8080
   - 左侧: 实时推理画面
   - 右侧: CPU/温度/内存/FPS 监控面板

架构:
   PC 摄像头 ──MJPEG:9200──→ BPU 推理 ──MJPEG:8080──→ 浏览器
""")
