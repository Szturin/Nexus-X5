"""
RDK X5 一键远程推理 — 自动发现 PC 摄像头 + BPU 推理 + 结果回传 + 系统监控

用法 (板端):
  python3 remote_infer.py                    # 自动发现 PC，同时开启结果回传
  python3 remote_infer.py 192.168.1.100      # 指定 PC IP
  python3 remote_infer.py --headless         # 无显示器模式(仅终端输出)
  python3 remote_infer.py --no-stream        # 不开启结果回传

结果可视化 (PC 端):
  浏览器打开 http://rdkx5.local:8080        # 或 http://<板子IP>:8080
  → 实时查看 BPU 推理标注画面 + CPU/内存/温度监控，PC 零开销

前置条件:
  PC 端已运行 cam_server.py (或已安装开机自启)
"""

import cv2
import sys
import os
import time
import json
import argparse
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

# 添加项目路径
sys.path.insert(0, os.path.expanduser("~/Robo_X5_Project/face_detect_project"))

# 添加 cam_discover（如果已部署到板子）
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)


# ============================================================
#  系统监控 — 零依赖，直接读 /proc 和 /sys
# ============================================================

class SystemMonitor:
    """RDK X5 系统状态采集器（纯 sysfs/procfs，零外部依赖）"""

    def __init__(self, interval=1.0):
        self.interval = interval
        self._stats = {}
        self._lock = threading.Lock()
        self._prev_cpu = None
        self._running = False

    def start(self):
        self._running = True
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def stop(self):
        self._running = False

    def get(self):
        with self._lock:
            return dict(self._stats)

    def _loop(self):
        while self._running:
            try:
                stats = {}

                # CPU 温度 (thermal_zone1 = CPU)
                stats["cpu_temp"] = self._read_thermal(1)
                # DDR 温度 (thermal_zone0 = DDR)
                stats["ddr_temp"] = self._read_thermal(0)

                # CPU 频率
                stats["cpu_freq"] = self._read_cpu_freq()

                # CPU 使用率
                stats["cpu_usage"] = self._calc_cpu_usage()

                # 内存
                stats["mem_total"], stats["mem_used"], stats["mem_avail"] = \
                    self._read_meminfo()

                # 系统负载
                stats["load_1m"], stats["load_5m"] = self._read_loadavg()

                with self._lock:
                    self._stats = stats

            except Exception:
                pass

            time.sleep(self.interval)

    @staticmethod
    def _read_thermal(zone):
        """读取温度（°C）"""
        try:
            with open(f"/sys/class/thermal/thermal_zone{zone}/temp") as f:
                return round(int(f.read().strip()) / 1000, 1)
        except Exception:
            return -1

    @staticmethod
    def _read_cpu_freq():
        """读取 CPU 频率（MHz）"""
        try:
            with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq") as f:
                return int(f.read().strip()) // 1000
        except Exception:
            return -1

    def _calc_cpu_usage(self):
        """通过 /proc/stat 两次采样计算 CPU 使用率"""
        try:
            with open("/proc/stat") as f:
                parts = f.readline().split()
            # user nice system idle iowait irq softirq
            vals = [int(x) for x in parts[1:8]]
            total = sum(vals)
            idle = vals[3] + vals[4]  # idle + iowait

            if self._prev_cpu is not None:
                d_total = total - self._prev_cpu[0]
                d_idle = idle - self._prev_cpu[1]
                usage = ((d_total - d_idle) / d_total * 100) if d_total > 0 else 0
            else:
                usage = 0

            self._prev_cpu = (total, idle)
            return round(usage, 1)
        except Exception:
            return -1

    @staticmethod
    def _read_meminfo():
        """读取内存（MB）: total, used, available"""
        try:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    parts = line.split()
                    key = parts[0].rstrip(":")
                    if key in ("MemTotal", "MemAvailable", "Buffers",
                               "Cached", "MemFree"):
                        info[key] = int(parts[1])  # kB

            total = info.get("MemTotal", 0) // 1024
            avail = info.get("MemAvailable", 0) // 1024
            used = total - avail
            return total, used, avail
        except Exception:
            return -1, -1, -1

    @staticmethod
    def _read_loadavg():
        """读取系统负载"""
        try:
            with open("/proc/loadavg") as f:
                parts = f.read().split()
                return float(parts[0]), float(parts[1])
        except Exception:
            return -1, -1


# ============================================================
#  结果回传 MJPEG 服务器 + 系统监控面板
# ============================================================

class ResultStreamer:
    """
    轻量 MJPEG 服务器 + 系统监控

    端点:
      /         — 首页（视频流 + 实时监控面板）
      /video    — MJPEG 视频流
      /snapshot — 单帧截图
      /status   — JSON 系统状态 + 推理指标
    """

    def __init__(self, port=8080, quality=70, monitor=None):
        self.port = port
        self.quality = quality
        self.monitor = monitor
        self._frame = None
        self._lock = threading.Lock()
        self._server = None
        self._thread = None
        # 推理指标（由主循环更新）
        self.fps = 0
        self.avg_fps = 0
        self.frame_count = 0

    def start(self):
        streamer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/video":
                    self._stream()
                elif self.path == "/snapshot":
                    self._snapshot()
                elif self.path == "/status":
                    self._status()
                else:
                    self._index()

            def _stream(self):
                self.send_response(200)
                self.send_header("Content-Type",
                                 "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                try:
                    while True:
                        jpg = streamer.get_jpeg()
                        if jpg is None:
                            time.sleep(0.03)
                            continue
                        self.wfile.write(b"--frame\r\n")
                        self.wfile.write(b"Content-Type: image/jpeg\r\n")
                        self.wfile.write(
                            f"Content-Length: {len(jpg)}\r\n\r\n".encode())
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                        time.sleep(0.03)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def _snapshot(self):
                jpg = streamer.get_jpeg()
                if jpg is None:
                    self.send_error(503, "No frame yet")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)

            def _status(self):
                data = {"inference": {
                    "fps": streamer.fps,
                    "avg_fps": streamer.avg_fps,
                    "frames": streamer.frame_count,
                }}
                if streamer.monitor:
                    data["system"] = streamer.monitor.get()
                body = json.dumps(data, indent=2).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _index(self):
                host = self.headers.get("Host",
                                        f"localhost:{streamer.port}")
                html = _build_dashboard_html(host)
                body = html.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt, *args):
                pass

        class ThreadedServer(HTTPServer):
            allow_reuse_address = True

            def process_request(self, request, client_address):
                t = threading.Thread(target=self._handle,
                                     args=(request, client_address),
                                     daemon=True)
                t.start()

            def _handle(self, request, client_address):
                try:
                    self.finish_request(request, client_address)
                except Exception:
                    pass
                finally:
                    self.shutdown_request(request)

        self._server = ThreadedServer(("0.0.0.0", self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        daemon=True)
        self._thread.start()

    def update(self, frame):
        _, jpg = cv2.imencode('.jpg', frame,
                              [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        with self._lock:
            self._frame = jpg.tobytes()

    def get_jpeg(self):
        with self._lock:
            return self._frame

    def stop(self):
        if self._server:
            self._server.shutdown()


def _build_dashboard_html(host):
    """生成监控面板 HTML — 视频流 + 系统状态实时刷新"""
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>RDK X5 Inference Dashboard</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
  background: #0d1117; color: #c9d1d9;
  display: flex; flex-direction: column; align-items: center;
  min-height: 100vh; padding: 16px;
}}
h1 {{
  color: #58a6ff; font-size: 1.4em; margin-bottom: 12px;
  text-shadow: 0 0 20px rgba(88,166,255,0.3);
}}
.container {{
  display: flex; flex-wrap: wrap; justify-content: center;
  gap: 16px; max-width: 1200px; width: 100%;
}}
.video-box {{
  flex: 1 1 640px; max-width: 720px;
  background: #161b22; border: 1px solid #30363d;
  border-radius: 12px; overflow: hidden;
}}
.video-box img {{
  width: 100%; display: block;
}}
.panel {{
  flex: 0 0 280px;
  background: #161b22; border: 1px solid #30363d;
  border-radius: 12px; padding: 16px;
}}
.panel h2 {{
  color: #58a6ff; font-size: 1em; margin-bottom: 12px;
  border-bottom: 1px solid #21262d; padding-bottom: 8px;
}}
.metric {{
  display: flex; justify-content: space-between;
  align-items: center; padding: 8px 0;
  border-bottom: 1px solid #21262d;
}}
.metric:last-child {{ border-bottom: none; }}
.metric-label {{
  color: #8b949e; font-size: 0.85em;
}}
.metric-value {{
  font-size: 1.1em; font-weight: bold;
  font-variant-numeric: tabular-nums;
}}
.fps {{ color: #3fb950; }}
.temp {{ color: #f0883e; }}
.mem {{ color: #bc8cff; }}
.cpu {{ color: #79c0ff; }}
.load {{ color: #d2a8ff; }}
.bar-bg {{
  width: 100%; height: 6px; background: #21262d;
  border-radius: 3px; margin-top: 4px;
}}
.bar-fill {{
  height: 100%; border-radius: 3px;
  transition: width 0.5s ease;
}}
.bar-cpu .bar-fill {{ background: linear-gradient(90deg, #238636, #f0883e); }}
.bar-mem .bar-fill {{ background: linear-gradient(90deg, #8957e5, #f778ba); }}
.bar-temp .bar-fill {{ background: linear-gradient(90deg, #3fb950, #f85149); }}
.section {{ margin-bottom: 16px; }}
.footer {{
  color: #484f58; font-size: 0.75em; margin-top: 16px;
  text-align: center;
}}
.badge {{
  display: inline-block; padding: 2px 8px;
  border-radius: 10px; font-size: 0.75em;
  background: #238636; color: #fff; margin-left: 6px;
}}
.badge.warn {{ background: #f0883e; }}
.badge.hot {{ background: #f85149; }}
</style>
</head><body>
<h1>RDK X5 — BPU Inference Dashboard</h1>
<div class="container">
  <div class="video-box">
    <img src="/video" alt="inference stream">
  </div>
  <div class="panel">
    <!-- 推理指标 -->
    <div class="section">
      <h2>Inference</h2>
      <div class="metric">
        <span class="metric-label">BPU FPS</span>
        <span class="metric-value fps" id="fps">--</span>
      </div>
      <div class="metric">
        <span class="metric-label">Avg FPS</span>
        <span class="metric-value fps" id="avg_fps">--</span>
      </div>
      <div class="metric">
        <span class="metric-label">Frames</span>
        <span class="metric-value" id="frames" style="color:#c9d1d9">--</span>
      </div>
    </div>
    <!-- CPU -->
    <div class="section">
      <h2>CPU</h2>
      <div class="metric">
        <span class="metric-label">Usage</span>
        <span class="metric-value cpu" id="cpu_usage">--</span>
      </div>
      <div class="bar-bg bar-cpu"><div class="bar-fill" id="bar_cpu" style="width:0%"></div></div>
      <div class="metric">
        <span class="metric-label">Freq</span>
        <span class="metric-value cpu" id="cpu_freq">--</span>
      </div>
      <div class="metric">
        <span class="metric-label">Load (1m/5m)</span>
        <span class="metric-value load" id="load">--</span>
      </div>
    </div>
    <!-- 温度 -->
    <div class="section">
      <h2>Temperature</h2>
      <div class="metric">
        <span class="metric-label">CPU</span>
        <span class="metric-value temp" id="cpu_temp">--</span>
      </div>
      <div class="bar-bg bar-temp"><div class="bar-fill" id="bar_temp" style="width:0%"></div></div>
      <div class="metric">
        <span class="metric-label">DDR</span>
        <span class="metric-value temp" id="ddr_temp">--</span>
      </div>
    </div>
    <!-- 内存 -->
    <div class="section">
      <h2>Memory</h2>
      <div class="metric">
        <span class="metric-label">Used / Total</span>
        <span class="metric-value mem" id="mem_info">--</span>
      </div>
      <div class="bar-bg bar-mem"><div class="bar-fill" id="bar_mem" style="width:0%"></div></div>
    </div>
  </div>
</div>
<div class="footer">
  Board &rarr; BPU Inference &rarr; MJPEG &rarr; Your Browser &nbsp;|&nbsp;
  Stream: <a href="/video" style="color:#58a6ff">/video</a> &nbsp;
  Status: <a href="/status" style="color:#58a6ff">/status</a>
</div>

<script>
function badge(val, warn, hot) {{
  if (val >= hot) return '<span class="badge hot">' + val.toFixed(1) + '&deg;C</span>';
  if (val >= warn) return '<span class="badge warn">' + val.toFixed(1) + '&deg;C</span>';
  return val.toFixed(1) + '&deg;C';
}}
async function refresh() {{
  try {{
    const r = await fetch('/status');
    const d = await r.json();
    const inf = d.inference || {{}};
    const sys = d.system || {{}};

    // Inference
    document.getElementById('fps').textContent =
      (inf.fps || 0).toFixed(1);
    document.getElementById('avg_fps').textContent =
      (inf.avg_fps || 0).toFixed(1);
    document.getElementById('frames').textContent =
      (inf.frames || 0).toLocaleString();

    // CPU
    const cpuU = sys.cpu_usage || 0;
    document.getElementById('cpu_usage').textContent = cpuU.toFixed(1) + '%';
    document.getElementById('bar_cpu').style.width = Math.min(cpuU, 100) + '%';
    document.getElementById('cpu_freq').textContent =
      (sys.cpu_freq || 0) + ' MHz';
    document.getElementById('load').textContent =
      (sys.load_1m || 0).toFixed(2) + ' / ' + (sys.load_5m || 0).toFixed(2);

    // Temperature
    const cpuT = sys.cpu_temp || 0;
    document.getElementById('cpu_temp').innerHTML = badge(cpuT, 60, 75);
    document.getElementById('bar_temp').style.width =
      Math.min(cpuT / 85 * 100, 100) + '%';
    const ddrT = sys.ddr_temp || 0;
    document.getElementById('ddr_temp').innerHTML = badge(ddrT, 60, 75);

    // Memory
    const total = sys.mem_total || 0;
    const used = sys.mem_used || 0;
    document.getElementById('mem_info').textContent =
      used + ' / ' + total + ' MB';
    document.getElementById('bar_mem').style.width =
      (total > 0 ? (used / total * 100) : 0).toFixed(1) + '%';

  }} catch(e) {{}}
}}
setInterval(refresh, 1000);
refresh();
</script>
</body></html>"""


# ============================================================
#  主程序
# ============================================================

def get_board_ip():
    """获取板子的局域网 IP 地址"""
    try:
        import subprocess
        out = subprocess.check_output(["ip", "-4", "addr"], text=True, timeout=3)
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("inet ") and "127." not in line:
                return line.split()[1].split("/")[0]
    except Exception:
        pass
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "未知"


def main():
    parser = argparse.ArgumentParser(description="RDK X5 远程推理")
    parser.add_argument("host", nargs="?", default=None,
                        help="PC IP 地址 (留空则自动发现)")
    parser.add_argument("--port", type=int, default=9200,
                        help="cam_server 端口")
    parser.add_argument("--model", default=os.path.expanduser(
        "~/Robo_X5_Project/face_detect_project/face_detect_demo_640.bin"),
        help="BPU 模型路径")
    parser.add_argument("--conf", type=float, default=0.4,
                        help="置信度阈值")
    parser.add_argument("--headless", action="store_true",
                        help="无显示器模式")
    parser.add_argument("--no-stream", action="store_true",
                        help="不开启结果回传 MJPEG 服务")
    parser.add_argument("--stream-port", type=int, default=8080,
                        help="结果回传端口 (默认 8080)")
    parser.add_argument("--stream-quality", type=int, default=60,
                        help="回传 JPEG 质量 (默认 60)")
    args = parser.parse_args()

    # 自动检测：没有 DISPLAY 环境变量 → 自动 headless（SSH 远程场景）
    if not args.headless and not os.environ.get("DISPLAY"):
        args.headless = True
        print("未检测到显示器，自动切换 headless 模式")

    # ===== 1. 连接摄像头 =====
    if args.host:
        url = f"http://{args.host}:{args.port}/video"
    else:
        try:
            from cam_discover import find_cam_server
            url = find_cam_server(timeout=8)
            if url is None:
                print("未找到 PC 摄像头，请确认 cam_server.py 已启动")
                print("或手动指定: python3 remote_infer.py <PC-IP>")
                sys.exit(1)
        except ImportError:
            print("cam_discover.py 未部署，请指定 PC IP:")
            print("  python3 remote_infer.py <PC-IP>")
            sys.exit(1)

    print(f"连接摄像头: {url}")
    cap = cv2.VideoCapture(url)
    if not cap.isOpened():
        print(f"无法连接! 请检查 PC 端 cam_server.py 是否运行")
        sys.exit(1)
    print("摄像头已连接 ✓")

    # ===== 2. 加载 BPU 模型 =====
    print(f"加载模型: {args.model}")
    from main import BPU_Detect
    labels = ["Anger", "Contempt", "Disgust", "Fear",
              "Happy", "Neutral", "Sad", "Surprise"]
    infer = BPU_Detect(
        model_path=args.model,
        labelnames=labels,
        conf=args.conf,
        iou=0.4,
        mode=True,
        is_save=False,
        verbose=False,
        enable_perf=True
    )
    print("模型加载完成 ✓")

    # ===== 3. 启动系统监控 =====
    monitor = SystemMonitor(interval=1.0)
    monitor.start()
    print("系统监控已启动 ✓")

    # ===== 4. 启动结果回传 =====
    streamer = None
    if not args.no_stream:
        streamer = ResultStreamer(port=args.stream_port,
                                 quality=args.stream_quality,
                                 monitor=monitor)
        streamer.start()
        board_ip = get_board_ip()
        print(f"""
╔══════════════════════════════════════════════════╗
║  📡 推理结果回传 + 系统监控已开启                ║
║  PC 浏览器打开:                                  ║
║    http://{board_ip}:{args.stream_port:<5d}                        ║
║  实时查看: 推理画面 + CPU/内存/温度面板          ║
╚══════════════════════════════════════════════════╝
""")

    # ===== 5. 推理循环 =====
    print("开始推理... 按 Ctrl+C 停止")
    frame_count = 0
    fps_list = []

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("帧获取失败，重试...")
                time.sleep(0.5)
                cap.release()
                cap = cv2.VideoCapture(url)
                continue

            # BPU 推理
            t0 = time.time()
            infer.detect(frame)
            result_img = infer.detect_result(frame)
            t1 = time.time()

            fps = 1.0 / (t1 - t0) if (t1 - t0) > 0 else 0
            fps_list.append(fps)
            frame_count += 1
            avg_fps = sum(fps_list[-60:]) / min(len(fps_list), 60)

            # 获取系统状态
            sys_stats = monitor.get()

            # 更新回传服务器（帧保持干净，指标走 /status JSON → 浏览器面板）
            if streamer:
                streamer.fps = fps
                streamer.avg_fps = avg_fps
                streamer.frame_count = frame_count
                streamer.update(result_img)

            # 显示（有显示器时）
            if not args.headless:
                cv2.imshow("RDK X5 Remote Inference", result_img)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

            # 每 30 帧打印统计
            if frame_count % 30 == 0:
                cpu_t = sys_stats.get("cpu_temp", -1)
                cpu_u = sys_stats.get("cpu_usage", -1)
                mem_u = sys_stats.get("mem_used", -1)
                stream_s = f" | Stream: :{args.stream_port}" if streamer else ""
                print(f"  #{frame_count:>5d} | {fps:.1f} FPS (avg {avg_fps:.1f})"
                      f" | CPU {cpu_u:.0f}% {cpu_t:.0f}C"
                      f" | Mem {mem_u}MB{stream_s}")

    except KeyboardInterrupt:
        print("\n停止推理")
    finally:
        cap.release()
        monitor.stop()
        if streamer:
            streamer.stop()
        if not args.headless:
            cv2.destroyAllWindows()
        if fps_list:
            avg_fps = sum(fps_list) / len(fps_list)
            print(f"共处理 {frame_count} 帧 | 平均 FPS: {avg_fps:.1f}")


if __name__ == "__main__":
    main()
