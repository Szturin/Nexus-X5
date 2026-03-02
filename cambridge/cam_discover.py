"""
RDK X5 板端 — 自动发现 PC 摄像头服务器并连接

黑科技用法：
  1. PC 端运行 cam_server.py
  2. 板端运行: python3 cam_discover.py
  → 自动发现 PC，打开摄像头流，可直接用于 BPU 推理

也可作为模块导入:
  from cam_discover import find_cam_server, RemoteCamera
  cam = RemoteCamera()
  frame = cam.read()
"""

import cv2
import socket
import sys
import time


def _scan_subnet(port=9200, timeout=1):
    """扫描本机所有子网，探测 CamBridge 服务"""
    import concurrent.futures
    import json

    # 获取本机所有网段（兼容 Linux/Windows）
    candidates = set()
    local_ips = []
    try:
        # Linux: 解析 ip addr 输出
        import subprocess
        out = subprocess.check_output(["ip", "-4", "addr"], text=True, timeout=3)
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
    for ip in local_ips:
        prefix = ".".join(ip.split(".")[:3])
        for last in list(range(1, 30)) + list(range(100, 120)):
            candidates.add(f"{prefix}.{last}")

    def probe(ip):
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

    print(f"  扫描 {len(candidates)} 个地址...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
        results = pool.map(probe, candidates)
        for ip in results:
            if ip:
                return ip
    return None


def find_cam_server(timeout=5, broadcast_port=9101, cam_port=9200):
    """
    自动发现 PC 摄像头服务器（UDP 广播 + 子网扫描双保险）

    Returns:
        str: MJPEG 流 URL (如 "http://192.168.1.100:9200/video")
        None: 未发现
    """
    # 方式一：UDP 广播发现（快，但可能被防火墙拦）
    print(f"[1/2] UDP 广播搜索 (等待 {timeout}s)...")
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
            print(f"  发现 PC: {url}")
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

    # 方式二：子网扫描（慢但可靠，不受防火墙影响）
    print(f"[2/2] 子网扫描搜索...")
    ip = _scan_subnet(port=cam_port)
    if ip:
        url = f"http://{ip}:{cam_port}/video"
        print(f"  发现 PC: {url}")
        return url

    print("  未发现 CamBridge 服务器")
    return None


class RemoteCamera:
    """
    远程摄像头封装 — 自动发现 + 断线重连

    用法:
        cam = RemoteCamera()           # 自动发现
        cam = RemoteCamera("192.168.1.100")  # 指定 IP
        cam = RemoteCamera("192.168.1.100", 9200)  # 指定 IP 和端口

        while True:
            ret, frame = cam.read()
            if ret:
                # 用 frame 做推理
                ...

        cam.release()
    """

    def __init__(self, host=None, port=9200, auto_reconnect=True):
        self.port = port
        self.auto_reconnect = auto_reconnect
        self.cap = None

        if host is None:
            url = find_cam_server()
            if url is None:
                raise ConnectionError("未找到 PC 摄像头服务器！请确认 cam_server.py 已启动")
            self.url = url
        else:
            self.url = f"http://{host}:{port}/video"

        self._connect()

    def _connect(self):
        """连接到摄像头流"""
        print(f"连接: {self.url}")
        self.cap = cv2.VideoCapture(self.url)
        if self.cap.isOpened():
            print("摄像头已连接 ✓")
        else:
            raise ConnectionError(f"无法连接: {self.url}")

    def read(self):
        """
        读取一帧

        Returns:
            tuple: (ret, frame) 与 cv2.VideoCapture.read() 一致
        """
        if self.cap is None or not self.cap.isOpened():
            if self.auto_reconnect:
                try:
                    self._connect()
                except ConnectionError:
                    return False, None
            else:
                return False, None

        ret, frame = self.cap.read()

        if not ret and self.auto_reconnect:
            print("连接中断，尝试重连...")
            time.sleep(1)
            try:
                self._connect()
                ret, frame = self.cap.read()
            except ConnectionError:
                return False, None

        return ret, frame

    def isOpened(self):
        return self.cap is not None and self.cap.isOpened()

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def __del__(self):
        self.release()


def demo():
    """演示：自动发现 PC 摄像头并显示"""
    # 支持命令行指定 IP
    if len(sys.argv) > 1:
        cam = RemoteCamera(host=sys.argv[1])
    else:
        cam = RemoteCamera()  # 自动发现

    print("按 'q' 退出")

    frame_count = 0
    t0 = time.time()

    try:
        while True:
            ret, frame = cam.read()
            if not ret:
                print("等待帧...")
                time.sleep(0.5)
                continue

            frame_count += 1
            elapsed = time.time() - t0
            fps = frame_count / elapsed if elapsed > 0 else 0

            # 叠加 FPS
            cv2.putText(frame, f"Remote FPS: {fps:.1f}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)

            cv2.imshow("RDK X5 - Remote Camera", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    finally:
        cam.release()
        cv2.destroyAllWindows()
        print(f"共接收 {frame_count} 帧, 平均 FPS: {fps:.1f}")


if __name__ == "__main__":
    demo()
