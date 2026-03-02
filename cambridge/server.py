"""cambridge.server -- PC 端 MJPEG 摄像头服务器。

将本地 USB/笔记本摄像头封装为 HTTP MJPEG 流 + UDP 广播自动发现，
板端通过 ``cv2.VideoCapture`` 或 ``RemoteCamera`` 直接读取。

端点:
    /         首页（浏览器预览 + 使用说明）
    /video    MJPEG 视频流（OpenCV 可直接读取）
    /snapshot 单帧 JPEG 截图
    /status   JSON 服务器状态

典型用法::

    from cambridge import CamServer

    server = CamServer(camera_id=0, port=9200)
    server.start()       # 启动 HTTP 服务 + UDP 广播
    print(server.url)    # "http://192.168.1.100:9200/video"
    # ... Ctrl+C 停止
    server.stop()

命令行::

    python -m cambridge.server                    # 默认参数
    python -m cambridge.server --port 9200 --quality 70
"""

import argparse
import json
import logging
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Optional

import cv2

logger = logging.getLogger(__name__)


def get_local_ip() -> str:
    """获取本机局域网 IP 地址。

    Returns:
        局域网 IP 字符串，失败返回 "127.0.0.1"。
    """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class CamServer:
    """PC 端摄像头 MJPEG HTTP 服务器。

    将本地摄像头画面通过 HTTP MJPEG 流提供给板端读取，
    同时通过 UDP 广播让板端自动发现。

    Args:
        camera_id: 摄像头设备编号，默认 0。
        port: HTTP 服务端口，默认 9200。
        width: 画面宽度，默认 640。
        height: 画面高度，默认 480。
        jpeg_quality: JPEG 编码质量 (1-100)，默认 70。
        broadcast: 是否启用 UDP 广播自动发现，默认 True。
    """

    def __init__(
        self,
        camera_id: int = 0,
        port: int = 9200,
        width: int = 640,
        height: int = 480,
        jpeg_quality: int = 70,
        broadcast: bool = True,
    ) -> None:
        self.camera_id = camera_id
        self.port = port
        self.width = width
        self.height = height
        self.jpeg_quality = jpeg_quality
        self._broadcast = broadcast
        self._camera: Optional[cv2.VideoCapture] = None
        self._camera_lock = threading.Lock()
        self._server: Optional[HTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None
        self._broadcast_thread: Optional[threading.Thread] = None
        self._running = False
        self._frame_count = 0

    def start(self) -> None:
        """启动摄像头 + HTTP 服务 + UDP 广播。

        Raises:
            RuntimeError: 摄像头打开失败。
        """
        # 打开摄像头
        self._camera = cv2.VideoCapture(self.camera_id)
        if not self._camera.isOpened():
            raise RuntimeError(
                f"无法打开摄像头 {self.camera_id}！"
            )
        self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)

        self._running = True

        # 启动 HTTP 服务
        cam_server = self  # Handler 闭包引用

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/video":
                    self._stream_mjpeg()
                elif self.path == "/snapshot":
                    self._send_snapshot()
                elif self.path == "/status":
                    self._send_status()
                else:
                    self._send_index()

            def _stream_mjpeg(self) -> None:
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "multipart/x-mixed-replace; boundary=frame",
                )
                self.send_header(
                    "Cache-Control", "no-cache, no-store, must-revalidate"
                )
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                logger.info("客户端连接: %s", self.client_address[0])
                count = 0
                t_start = time.time()

                try:
                    while cam_server._running:
                        with cam_server._camera_lock:
                            if (
                                cam_server._camera is None
                                or not cam_server._camera.isOpened()
                            ):
                                break
                            ret, frame = cam_server._camera.read()

                        if not ret:
                            time.sleep(0.01)
                            continue

                        _, jpg = cv2.imencode(
                            ".jpg", frame,
                            [cv2.IMWRITE_JPEG_QUALITY,
                             cam_server.jpeg_quality],
                        )
                        jpg_bytes = jpg.tobytes()

                        self.wfile.write(b"--frame\r\n")
                        self.wfile.write(b"Content-Type: image/jpeg\r\n")
                        self.wfile.write(
                            f"Content-Length: {len(jpg_bytes)}\r\n\r\n".encode()
                        )
                        self.wfile.write(jpg_bytes)
                        self.wfile.write(b"\r\n")

                        count += 1
                        cam_server._frame_count += 1

                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    elapsed = time.time() - t_start
                    fps = count / elapsed if elapsed > 0 else 0
                    logger.info(
                        "客户端断开: %s (共 %d 帧, %.1f FPS)",
                        self.client_address[0], count, fps,
                    )

            def _send_snapshot(self) -> None:
                with cam_server._camera_lock:
                    if (
                        cam_server._camera is None
                        or not cam_server._camera.isOpened()
                    ):
                        self.send_error(503, "Camera not available")
                        return
                    ret, frame = cam_server._camera.read()

                if not ret:
                    self.send_error(503, "Failed to capture frame")
                    return

                _, jpg = cv2.imencode(
                    ".jpg", frame,
                    [cv2.IMWRITE_JPEG_QUALITY, cam_server.jpeg_quality],
                )
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg.tobytes())

            def _send_status(self) -> None:
                actual_w = int(
                    cam_server._camera.get(cv2.CAP_PROP_FRAME_WIDTH)
                ) if cam_server._camera else 0
                actual_h = int(
                    cam_server._camera.get(cv2.CAP_PROP_FRAME_HEIGHT)
                ) if cam_server._camera else 0

                status = {
                    "server": "CamBridge",
                    "camera": (
                        cam_server._camera is not None
                        and cam_server._camera.isOpened()
                    ),
                    "resolution": f"{actual_w}x{actual_h}",
                    "quality": cam_server.jpeg_quality,
                    "frame_count": cam_server._frame_count,
                    "endpoints": {
                        "/video": "MJPEG 视频流",
                        "/snapshot": "单帧 JPEG 截图",
                        "/status": "服务器状态",
                    },
                }
                body = json.dumps(
                    status, indent=2, ensure_ascii=False
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_index(self) -> None:
                host = self.headers.get(
                    "Host", f"localhost:{cam_server.port}"
                )
                html = _build_server_html(host)
                body = html.encode()
                self.send_response(200)
                self.send_header(
                    "Content-Type", "text/html; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt: str, *args: Any) -> None:
                pass

        class ThreadedServer(HTTPServer):
            allow_reuse_address = True

            def process_request(self, request, client_address) -> None:
                t = threading.Thread(
                    target=self._handle,
                    args=(request, client_address),
                    daemon=True,
                )
                t.start()

            def _handle(self, request, client_address) -> None:
                try:
                    self.finish_request(request, client_address)
                except Exception:
                    pass
                finally:
                    self.shutdown_request(request)

        self._server = ThreadedServer(("0.0.0.0", self.port), Handler)
        self._server_thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
            name="cambridge-cam-server",
        )
        self._server_thread.start()

        # 启动 UDP 广播
        if self._broadcast:
            self._broadcast_thread = threading.Thread(
                target=self._udp_broadcast,
                daemon=True,
                name="cambridge-broadcast",
            )
            self._broadcast_thread.start()

        local_ip = get_local_ip()
        logger.info(
            "CamServer 已启动: http://%s:%d/video (quality=%d)",
            local_ip, self.port, self.jpeg_quality,
        )

    def stop(self) -> None:
        """停止服务。"""
        self._running = False
        if self._server:
            self._server.shutdown()
        if self._camera is not None:
            self._camera.release()
            self._camera = None
        logger.info("CamServer 已停止")

    @property
    def url(self) -> str:
        """MJPEG 流完整 URL。"""
        return f"http://{get_local_ip()}:{self.port}/video"

    @property
    def frame_count(self) -> int:
        """已推送总帧数。"""
        return self._frame_count

    def is_running(self) -> bool:
        """服务是否在运行。"""
        return self._running

    def _udp_broadcast(self, interval: float = 3.0) -> None:
        """UDP 广播线程 — 板端自动发现用。"""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

        local_ip = get_local_ip()
        message = f"CAMBRIDGE:{local_ip}:{self.port}".encode()
        broadcast_port = self.port + 1  # 默认 9201

        while self._running:
            try:
                sock.sendto(message, ("<broadcast>", broadcast_port))
            except Exception:
                pass
            time.sleep(interval)

        sock.close()


def _build_server_html(host: str) -> str:
    """生成 PC 端摄像头服务首页 HTML。"""
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>CamBridge - PC Webcam Server</title>
<style>
body {{ font-family: monospace; background: #1a1a2e; color: #e0e0e0; padding: 20px; }}
h1 {{ color: #00d4ff; }}
a {{ color: #00ff88; }}
img {{ border: 2px solid #333; border-radius: 8px; }}
.info {{ background: #16213e; padding: 15px; border-radius: 8px; margin: 10px 0; }}
</style></head><body>
<h1>CamBridge — PC Webcam Server</h1>
<div class="info">
<p>MJPEG: <a href="/video">http://{host}/video</a></p>
<p>Snapshot: <a href="/snapshot">http://{host}/snapshot</a></p>
<p>Status: <a href="/status">http://{host}/status</a></p>
</div>
<h2>Preview</h2>
<img src="/video" width="640" alt="webcam stream">
<div class="info">
<h3>Board Usage</h3>
<pre>cap = cv2.VideoCapture("http://{host}/video")</pre>
</div>
</body></html>"""


def main() -> None:
    """命令行入口。"""
    # Windows GBK 终端兼容
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="CamBridge - PC 摄像头 MJPEG 网络服务器"
    )
    parser.add_argument(
        "--port", type=int, default=9200, help="HTTP 端口 (默认 9200)"
    )
    parser.add_argument(
        "--quality", type=int, default=70, help="JPEG 质量 1-100 (默认 70)"
    )
    parser.add_argument(
        "--width", type=int, default=640, help="画面宽度 (默认 640)"
    )
    parser.add_argument(
        "--height", type=int, default=480, help="画面高度 (默认 480)"
    )
    parser.add_argument(
        "--camera", type=int, default=0, help="摄像头编号 (默认 0)"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    server = CamServer(
        camera_id=args.camera,
        port=args.port,
        width=args.width,
        height=args.height,
        jpeg_quality=args.quality,
    )

    local_ip = get_local_ip()
    server.start()

    print(f"""
=============================================
  CamBridge - PC Webcam Server
---------------------------------------------
  MJPEG:    http://{local_ip}:{args.port}/video
  Snapshot: http://{local_ip}:{args.port}/snapshot
  Status:   http://{local_ip}:{args.port}/status
---------------------------------------------
  Board:  cap = cv2.VideoCapture("{server.url}")
  Press Ctrl+C to stop
=============================================
""")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        server.stop()


if __name__ == "__main__":
    main()
