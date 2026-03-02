"""cambridge.discover -- 板端自动发现 PC 摄像头 + 远程摄像头客户端。

提供 UDP 广播 + 子网 TCP 扫描双重发现机制，以及兼容 cv2.VideoCapture
接口的远程摄像头封装。

典型用法::

    from cambridge import find_cam_server, RemoteCamera

    # 自动发现
    url = find_cam_server(timeout=5)

    # 远程摄像头（自动发现 + 断线重连）
    with RemoteCamera() as cam:
        while True:
            ret, frame = cam.read()
"""

import logging
import socket
import threading
import time
from typing import Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


# ---------- 异常 ----------

class DiscoveryError(Exception):
    """摄像头服务发现失败。"""
    pass


class ConnectionError_(Exception):
    """摄像头连接失败。"""
    pass


# ---------- 内部工具 ----------

def _scan_subnet(port: int = 9200, timeout: float = 1.0) -> Optional[str]:
    """扫描本机所有子网，探测 CamBridge 服务。

    Args:
        port: CamBridge HTTP 端口。
        timeout: 每个地址的连接超时（秒）。

    Returns:
        发现的服务器 IP，未找到返回 None。
    """
    import concurrent.futures
    import subprocess

    # 获取本机所有网段
    local_ips = []
    try:
        out = subprocess.check_output(
            ["ip", "-4", "addr"], text=True, timeout=3
        )
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("inet ") and "127." not in line:
                ip = line.split()[1].split("/")[0]
                local_ips.append(ip)
    except Exception:
        pass

    if not local_ips:
        # 回退: 通过 UDP 连接获取
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ips.append(s.getsockname()[0])
            s.close()
        except Exception:
            pass

    candidates = set()
    for ip in local_ips:
        prefix = ".".join(ip.split(".")[:3])
        # 扫描全子网 1-254（50 并发，足够快）
        for last in range(1, 255):
            candidates.add(f"{prefix}.{last}")

    def probe(ip: str) -> Optional[str]:
        try:
            s = socket.socket()
            s.settimeout(timeout)
            s.connect((ip, port))
            s.sendall(f"GET /status HTTP/1.0\r\nHost: {ip}\r\n\r\n".encode())
            data = s.recv(4096).decode(errors="ignore")
            s.close()
            if "CamBridge" in data:
                return ip
        except Exception:
            pass
        return None

    logger.debug("子网扫描: %d 个候选地址", len(candidates))
    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
        results = pool.map(probe, candidates)
        for ip in results:
            if ip:
                return ip
    return None


# ---------- 公开 API ----------

def find_cam_server(
    timeout: float = 5.0,
    broadcast_port: int = 9101,
    cam_port: int = 9200,
) -> Optional[str]:
    """自动发现 PC 摄像头服务器（UDP 广播 + 子网扫描双保险）。

    Args:
        timeout: UDP 广播等待超时（秒）。
        broadcast_port: UDP 广播监听端口。
        cam_port: CamBridge HTTP 端口。

    Returns:
        MJPEG 流 URL (如 ``"http://192.168.1.100:9200/video"``)，
        未发现返回 None。
    """
    # 方式一: UDP 广播发现（快，但可能被防火墙拦）
    logger.info("[1/2] UDP 广播搜索 (等待 %.0fs)...", timeout)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(timeout)
        sock.bind(("", broadcast_port))
        data, addr = sock.recvfrom(256)
        message = data.decode()
        if message.startswith("CAMBRIDGE:"):
            parts = message.split(":")
            ip, port = parts[1], parts[2]
            url = f"http://{ip}:{port}/video"
            logger.info("  UDP 发现 PC: %s", url)
            sock.close()
            return url
    except socket.timeout:
        pass
    except Exception:
        pass
    finally:
        try:
            sock.close()
        except Exception:
            pass

    # 方式二: 子网扫描（慢但可靠）
    logger.info("[2/2] 子网扫描搜索...")
    ip = _scan_subnet(port=cam_port)
    if ip:
        url = f"http://{ip}:{cam_port}/video"
        logger.info("  扫描发现 PC: %s", url)
        return url

    logger.warning("未发现 CamBridge 服务器")
    return None


class RemoteCamera:
    """远程摄像头客户端，兼容 cv2.VideoCapture 接口。

    使用后台线程持续读帧，read() 始终返回最新帧，消除 OpenCV 缓冲延迟。

    Args:
        host: PC IP 地址，None 时自动发现。
        port: CamBridge HTTP 端口。
        auto_reconnect: 断线后是否自动重连。
        timeout: 自动发现超时（秒）。

    Raises:
        DiscoveryError: 自动发现失败。
        ConnectionError_: 无法连接到指定地址。

    用法::

        # 自动发现
        with RemoteCamera() as cam:
            ret, frame = cam.read()

        # 指定地址
        cam = RemoteCamera("192.168.1.100")
        ret, frame = cam.read()
        cam.release()
    """

    def __init__(
        self,
        host: Optional[str] = None,
        port: int = 9200,
        auto_reconnect: bool = True,
        timeout: float = 8.0,
    ) -> None:
        self.port = port
        self.auto_reconnect = auto_reconnect
        self.timeout = timeout
        self.cap: Optional[cv2.VideoCapture] = None

        # 后台线程状态
        self._lock = threading.Lock()
        self._latest: Optional[np.ndarray] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

        if host is None:
            url = find_cam_server(timeout=timeout)
            if url is None:
                raise DiscoveryError(
                    "未找到 PC 摄像头服务器！请确认 cam_server.py 已启动"
                )
            self.url = url
        else:
            self.url = f"http://{host}:{port}/video"

        self._connect()

    def _connect(self) -> None:
        """连接到摄像头 MJPEG 流并启动后台读帧线程。"""
        # 停止旧线程
        self._stop_reader()

        logger.info("连接: %s", self.url)
        self.cap = cv2.VideoCapture(self.url)
        if not self.cap.isOpened():
            raise ConnectionError_(f"无法连接: {self.url}")

        # 尝试缩小 OpenCV 内部缓冲
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        # 启动后台读帧线程（始终丢弃旧帧，只保留最新）
        self._running = True
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()
        logger.info("摄像头已连接 (后台读帧)")

    def _reader_loop(self) -> None:
        """后台线程：持续读帧，只保留最新一帧。"""
        while self._running:
            cap = self.cap
            if cap is None or not cap.isOpened():
                break
            ret, frame = cap.read()
            if ret:
                with self._lock:
                    self._latest = frame
            else:
                # 读取失败，短暂等待后重试
                time.sleep(0.01)

    def _stop_reader(self) -> None:
        """停止后台读帧线程。"""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        """返回最新一帧，兼容 cv2.VideoCapture.read() 接口。

        Returns:
            (success, frame) 元组。success 为 False 时 frame 为 None。
        """
        with self._lock:
            frame = self._latest

        if frame is not None:
            return True, frame

        # 尚未收到帧或连接断开
        if not self._running and self.auto_reconnect:
            logger.warning("连接中断，尝试重连...")
            time.sleep(1)
            try:
                self._connect()
                # 等待第一帧到达
                for _ in range(50):
                    time.sleep(0.02)
                    with self._lock:
                        if self._latest is not None:
                            return True, self._latest
            except (ConnectionError_, Exception):
                pass

        return False, None

    def isOpened(self) -> bool:
        """检查连接是否打开。"""
        return self._running and self.cap is not None and self.cap.isOpened()

    def release(self) -> None:
        """释放摄像头连接。"""
        self._stop_reader()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            logger.debug("摄像头连接已释放")

    def __enter__(self) -> "RemoteCamera":
        return self

    def __exit__(self, *args) -> None:
        self.release()

    def __del__(self) -> None:
        self.release()
