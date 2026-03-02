"""cambridge.tros -- TROS ROS2 节点封装。

将 CamBridge 图传系统桥接到 ROS2 话题，支持:
- CamBridgePublisher: PC MJPEG 流 → ROS2 CompressedImage 话题
- CamBridgeStreamer: ROS2 图像话题 → HTTP MJPEG 回传浏览器

rclpy 为可选依赖，纯 Python 使用时此模块不可用。

用法 (需要 TROS 环境)::

    # PC 摄像头 → ROS2 话题
    ros2 run cambridge cam_pub --ros-args -p cam_url:=http://pc:9200/video

    # ROS2 话题 → HTTP MJPEG 回传
    ros2 run cambridge cam_stream --ros-args -p sub_topic:=/image_jpeg
"""

import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import CompressedImage

    _RCLPY_AVAILABLE = True
except ImportError:
    _RCLPY_AVAILABLE = False
    Node = object  # type: ignore[assignment,misc]

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:
    _CV2_AVAILABLE = False


def _check_deps() -> None:
    """检查 ROS2 依赖是否可用。

    Raises:
        ImportError: rclpy 或 cv2 未安装。
    """
    if not _RCLPY_AVAILABLE:
        raise ImportError(
            "rclpy 未安装。请在 TROS 环境下使用:\n"
            "  source /opt/tros/humble/setup.bash"
        )
    if not _CV2_AVAILABLE:
        raise ImportError("opencv-python 未安装: pip install opencv-python")


class CamBridgePublisher(Node):  # type: ignore[misc]
    """将 PC MJPEG 流发布为 ROS2 CompressedImage 话题。

    从 RemoteCamera (MJPEG URL) 读取帧，编码为 JPEG 后
    发布到 ``/cambridge/image_jpeg`` 话题。

    ROS2 参数:
        cam_url (str): PC 摄像头 MJPEG URL，默认自动发现。
        cam_port (int): CamBridge 端口，默认 9200。
        pub_topic (str): 发布话题名，默认 "/cambridge/image_jpeg"。
        fps (float): 发布帧率，默认 30.0。
        jpeg_quality (int): JPEG 编码质量，默认 70。
    """

    def __init__(self) -> None:
        _check_deps()
        super().__init__("cambridge_publisher")

        # 声明 ROS2 参数
        self.declare_parameter("cam_url", "")
        self.declare_parameter("cam_port", 9200)
        self.declare_parameter("pub_topic", "/cambridge/image_jpeg")
        self.declare_parameter("fps", 30.0)
        self.declare_parameter("jpeg_quality", 70)

        cam_url = self.get_parameter("cam_url").value
        cam_port = self.get_parameter("cam_port").value
        pub_topic = self.get_parameter("pub_topic").value
        fps = self.get_parameter("fps").value
        self._jpeg_quality = self.get_parameter("jpeg_quality").value

        # 连接摄像头
        from .discover import RemoteCamera

        if cam_url:
            # 从 URL 解析 host
            # URL 格式: http://host:port/video
            host = cam_url.split("//")[1].split(":")[0]
            port = int(cam_url.split(":")[2].split("/")[0])
            self._cam = RemoteCamera(host=host, port=port)
        else:
            self._cam = RemoteCamera(port=cam_port)

        self.get_logger().info(f"摄像头已连接: {self._cam.url}")

        # 创建发布者
        self._pub = self.create_publisher(CompressedImage, pub_topic, 10)

        # 定时器
        period = 1.0 / fps
        self._timer = self.create_timer(period, self._timer_callback)
        self.get_logger().info(
            f"发布话题: {pub_topic} @ {fps:.0f} FPS"
        )

    def _timer_callback(self) -> None:
        """定时读取帧并发布。"""
        ret, frame = self._cam.read()
        if not ret:
            return

        # 编码为 JPEG
        _, jpg = cv2.imencode(
            ".jpg", frame,
            [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality],
        )

        # 构建 CompressedImage 消息
        msg = CompressedImage()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "cambridge"
        msg.format = "jpeg"
        msg.data = jpg.tobytes()

        self._pub.publish(msg)

    def destroy_node(self) -> None:
        """清理资源。"""
        self._cam.release()
        super().destroy_node()


class CamBridgeStreamer(Node):  # type: ignore[misc]
    """订阅 ROS2 图像话题，通过 HTTP MJPEG 回传浏览器。

    订阅 ``CompressedImage`` 话题，解码后通过 ``ResultStreamer``
    提供 HTTP MJPEG 流 + 系统监控仪表盘。

    ROS2 参数:
        sub_topic (str): 订阅话题名，默认 "/cambridge/image_jpeg"。
        port (int): HTTP 服务端口，默认 8080。
        title (str): 仪表盘标题，默认 "RDK X5"。
        enable_monitor (bool): 是否启用系统监控，默认 True。
    """

    def __init__(self) -> None:
        _check_deps()
        super().__init__("cambridge_streamer")

        # 声明参数
        self.declare_parameter("sub_topic", "/cambridge/image_jpeg")
        self.declare_parameter("port", 8080)
        self.declare_parameter("title", "RDK X5")
        self.declare_parameter("enable_monitor", True)

        sub_topic = self.get_parameter("sub_topic").value
        port = self.get_parameter("port").value
        title = self.get_parameter("title").value
        enable_monitor = self.get_parameter("enable_monitor").value

        # 系统监控
        self._monitor: Optional[object] = None
        if enable_monitor:
            from .monitor import SystemMonitor

            self._monitor = SystemMonitor(interval=1.0)
            self._monitor.start()  # type: ignore[attr-defined]

        # 结果回传
        from .streamer import ResultStreamer

        self._streamer = ResultStreamer(
            port=port,
            monitor=self._monitor,
            title=title,
        )
        self._streamer.start()

        # 订阅话题
        self._sub = self.create_subscription(
            CompressedImage, sub_topic, self._callback, 10
        )

        self._frame_count = 0
        self.get_logger().info(
            f"订阅: {sub_topic} → HTTP :{port}"
        )

    def _callback(self, msg: "CompressedImage") -> None:
        """接收 CompressedImage 消息并更新 ResultStreamer。"""
        # 解码 JPEG → numpy
        buf = np.frombuffer(msg.data, dtype=np.uint8)
        frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if frame is None:
            return

        self._frame_count += 1
        self._streamer.update(frame)
        self._streamer.set_metrics(frame_count=self._frame_count)

    def destroy_node(self) -> None:
        """清理资源。"""
        self._streamer.stop()
        if self._monitor:
            self._monitor.stop()  # type: ignore[attr-defined]
        super().destroy_node()


# ---------- ROS2 入口点 ----------

def main_publisher() -> None:
    """CamBridgePublisher 入口（ros2 run cambridge cam_pub）。"""
    _check_deps()
    rclpy.init()
    node = CamBridgePublisher()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


def main_streamer() -> None:
    """CamBridgeStreamer 入口（ros2 run cambridge cam_stream）。"""
    _check_deps()
    rclpy.init()
    node = CamBridgeStreamer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
