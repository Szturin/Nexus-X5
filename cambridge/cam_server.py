"""
PC 摄像头 MJPEG 网络服务器 — 让 RDK X5 直接"看到"你的电脑摄像头

原理：PC 变成一台"网络摄像头(IP Camera)"，板子用 OpenCV 直接读取 HTTP 流。
黑科技：板端只需一行 cv2.VideoCapture("http://pc-ip:9200/video") 即可使用！

用法:
  python cam_server.py                          # 默认参数启动
  python cam_server.py --port 9200 --quality 70  # 自定义端口和画质
  pythonw cam_server.py                          # Windows 后台静默运行

板端使用:
  cap = cv2.VideoCapture("http://192.168.x.x:9200/video")
"""

import sys
import os
# Windows GBK 终端兼容：强制 UTF-8 输出
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import cv2
import socket
import struct
import threading
import argparse
import time
from http.server import HTTPServer, BaseHTTPRequestHandler

# ===== 全局配置 =====
camera = None
camera_lock = threading.Lock()
JPEG_QUALITY = 70
FRAME_WIDTH = 640
FRAME_HEIGHT = 480


class MJPEGHandler(BaseHTTPRequestHandler):
    """MJPEG over HTTP 流处理器"""

    def do_GET(self):
        if self.path == "/video":
            self._stream_mjpeg()
        elif self.path == "/snapshot":
            self._send_snapshot()
        elif self.path == "/status":
            self._send_status()
        else:
            self._send_index()

    def _stream_mjpeg(self):
        """推送 MJPEG 流 — 板端 OpenCV 可直接读取"""
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        print(f"[+] 客户端连接: {self.client_address[0]}")
        frame_count = 0
        t_start = time.time()

        try:
            while True:
                with camera_lock:
                    if camera is None or not camera.isOpened():
                        break
                    ret, frame = camera.read()

                if not ret:
                    time.sleep(0.01)
                    continue

                # JPEG 编码
                _, jpg = cv2.imencode('.jpg', frame,
                                     [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
                jpg_bytes = jpg.tobytes()

                # MJPEG boundary 格式（HTTP multipart 标准）
                self.wfile.write(b"--frame\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(jpg_bytes)}\r\n\r\n".encode())
                self.wfile.write(jpg_bytes)
                self.wfile.write(b"\r\n")

                frame_count += 1
                elapsed = time.time() - t_start
                if frame_count % 100 == 0:
                    fps = frame_count / elapsed if elapsed > 0 else 0
                    print(f"    已推送 {frame_count} 帧 | FPS: {fps:.1f}")

        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            elapsed = time.time() - t_start
            fps = frame_count / elapsed if elapsed > 0 else 0
            print(f"[-] 客户端断开: {self.client_address[0]} "
                  f"(共 {frame_count} 帧, {fps:.1f} FPS)")

    def _send_snapshot(self):
        """返回单帧 JPEG"""
        with camera_lock:
            if camera is None or not camera.isOpened():
                self.send_error(503, "Camera not available")
                return
            ret, frame = camera.read()

        if not ret:
            self.send_error(503, "Failed to capture frame")
            return

        _, jpg = cv2.imencode('.jpg', frame,
                             [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])

        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(jpg)))
        self.end_headers()
        self.wfile.write(jpg.tobytes())

    def _send_status(self):
        """返回服务器状态 JSON"""
        import json
        status = {
            "server": "CamBridge",
            "camera": camera is not None and camera.isOpened(),
            "resolution": f"{FRAME_WIDTH}x{FRAME_HEIGHT}",
            "quality": JPEG_QUALITY,
            "endpoints": {
                "/video": "MJPEG 视频流 (OpenCV 可直接读取)",
                "/snapshot": "单帧 JPEG 截图",
                "/status": "服务器状态"
            }
        }
        body = json.dumps(status, indent=2, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_index(self):
        """首页 — 浏览器打开可预览"""
        host = self.headers.get("Host", "localhost:9200")
        html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>CamBridge - RDK X5 摄像头桥接</title>
<style>
body {{ font-family: monospace; background: #1a1a2e; color: #e0e0e0; padding: 20px; }}
h1 {{ color: #00d4ff; }} a {{ color: #00ff88; }}
img {{ border: 2px solid #333; border-radius: 8px; }}
.info {{ background: #16213e; padding: 15px; border-radius: 8px; margin: 10px 0; }}
</style></head><body>
<h1>🎥 CamBridge — PC Webcam → RDK X5</h1>
<div class="info">
<p>📡 MJPEG 流地址: <a href="/video">http://{host}/video</a></p>
<p>📷 单帧截图: <a href="/snapshot">http://{host}/snapshot</a></p>
<p>📊 状态: <a href="/status">http://{host}/status</a></p>
</div>
<h2>实时预览</h2>
<img src="/video" width="640" alt="webcam stream">
<div class="info">
<h3>🤖 板端一行调用</h3>
<pre>cap = cv2.VideoCapture("http://{host}/video")</pre>
</div>
</body></html>"""
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        """静默 HTTP 日志（只保留关键输出）"""
        pass


class ThreadedHTTPServer(HTTPServer):
    """多线程 HTTP 服务器 — 支持多个客户端同时连接"""
    allow_reuse_address = True

    def process_request(self, request, client_address):
        thread = threading.Thread(target=self.process_request_thread,
                                  args=(request, client_address), daemon=True)
        thread.start()

    def process_request_thread(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)


def udp_broadcast(port, interval=3):
    """UDP 广播自身存在 — 板端自动发现用"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    local_ip = get_local_ip()
    message = f"CAMBRIDGE:{local_ip}:{port}".encode()

    while True:
        try:
            sock.sendto(message, ("<broadcast>", port + 1))
        except Exception:
            pass
        time.sleep(interval)


def get_local_ip():
    """获取本机局域网 IP"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    global camera, JPEG_QUALITY, FRAME_WIDTH, FRAME_HEIGHT

    parser = argparse.ArgumentParser(description="CamBridge - PC 摄像头网络服务器")
    parser.add_argument("--port", type=int, default=9200, help="HTTP 端口 (默认 9200)")
    parser.add_argument("--quality", type=int, default=70, help="JPEG 质量 1-100 (默认 70)")
    parser.add_argument("--width", type=int, default=640, help="画面宽度 (默认 640)")
    parser.add_argument("--height", type=int, default=480, help="画面高度 (默认 480)")
    parser.add_argument("--camera", type=int, default=0, help="摄像头编号 (默认 0)")
    args = parser.parse_args()

    JPEG_QUALITY = args.quality
    FRAME_WIDTH = args.width
    FRAME_HEIGHT = args.height

    # 打开摄像头
    print(f"正在打开摄像头 {args.camera}...")
    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        print("错误: 无法打开摄像头!")
        sys.exit(1)

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

    actual_w = int(camera.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(camera.get(cv2.CAP_PROP_FRAME_HEIGHT))

    local_ip = get_local_ip()

    # 启动 UDP 广播（后台线程）
    broadcast_thread = threading.Thread(target=udp_broadcast,
                                        args=(args.port,), daemon=True)
    broadcast_thread.start()

    # 启动 HTTP 服务
    server = ThreadedHTTPServer(("0.0.0.0", args.port), MJPEGHandler)

    print(f"""
╔══════════════════════════════════════════════════╗
║  🎥 CamBridge - PC 摄像头网络服务器              ║
╠══════════════════════════════════════════════════╣
║  分辨率: {actual_w}x{actual_h}  |  JPEG 质量: {JPEG_QUALITY}          ║
║  本机 IP: {local_ip:<20s}                ║
╠══════════════════════════════════════════════════╣
║  📡 MJPEG 流:  http://{local_ip}:{args.port}/video      ║
║  📷 单帧截图:  http://{local_ip}:{args.port}/snapshot   ║
║  📊 状态信息:  http://{local_ip}:{args.port}/status     ║
╠══════════════════════════════════════════════════╣
║  🤖 板端调用:                                    ║
║  cap = cv2.VideoCapture(                         ║
║      "http://{local_ip}:{args.port}/video")              ║
╠══════════════════════════════════════════════════╣
║  🌐 浏览器预览:  http://localhost:{args.port}          ║
║  按 Ctrl+C 停止服务                              ║
╚══════════════════════════════════════════════════╝
""")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.shutdown()
        if camera is not None:
            camera.release()


if __name__ == "__main__":
    main()
