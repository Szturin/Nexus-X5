"""cambridge -- RDK X5 摄像头图传库。

PC 摄像头 → MJPEG → 板端读取 → BPU 推理 → 结果回传浏览器。
将图传基础设施封装为可复用的 Python 包，用户只需关注推理逻辑。

硬件要求:
    - PC 端: USB/笔记本摄像头 + opencv-python
    - 板端: RDK X5 + opencv-python + numpy

快速开始::

    # ---- PC 端 ----
    from cambridge import CamServer

    server = CamServer(camera_id=0, port=9200)
    server.start()

    # ---- 板端 ----
    from cambridge import RemoteCamera, ResultStreamer, SystemMonitor

    cam = RemoteCamera()                          # 自动发现 PC
    monitor = SystemMonitor(); monitor.start()
    streamer = ResultStreamer(monitor=monitor); streamer.start()

    while True:
        ret, frame = cam.read()
        result = my_model.infer(frame)            # 用户自己的推理
        streamer.update(result)
        streamer.set_metrics(fps=30, det_count=5)

TROS ROS2 节点::

    # rclpy 为可选依赖，纯 Python 使用无需安装
    from cambridge.tros import CamBridgePublisher, CamBridgeStreamer
"""

__version__ = "1.0.0"
__author__ = "shizhao"

from .discover import (
    ConnectionError_,
    DiscoveryError,
    RemoteCamera,
    find_cam_server,
)
from .monitor import SystemMonitor
from .server import CamServer, get_local_ip
from .streamer import ResultStreamer

__all__ = [
    # 核心类
    "CamServer",
    "RemoteCamera",
    "ResultStreamer",
    "SystemMonitor",
    # 工具函数
    "find_cam_server",
    "get_local_ip",
    # 异常
    "DiscoveryError",
    "ConnectionError_",
]
