"""cambridge.streamer -- 板端推理结果 MJPEG 回传 + 系统监控仪表盘。

将推理标注帧通过 HTTP MJPEG 流回传到 PC 浏览器，同时集成系统监控
面板实时显示 CPU/内存/温度等指标。

端点:
    /         首页（视频流 + 实时监控面板）
    /video    MJPEG 视频流
    /snapshot 单帧 JPEG 截图
    /status   JSON 状态（推理指标 + 系统状态）

典型用法::

    from cambridge import ResultStreamer, SystemMonitor

    monitor = SystemMonitor()
    monitor.start()

    streamer = ResultStreamer(port=8080, monitor=monitor)
    streamer.start()

    # 推理循环
    streamer.update(result_frame)
    streamer.set_metrics(fps=30.0, det_count=5)
"""

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class ResultStreamer:
    """板端推理结果 MJPEG HTTP 服务 + 系统监控仪表盘。

    Args:
        port: HTTP 服务端口，默认 8080。
        quality: JPEG 编码质量 (1-100)，默认 70。
        monitor: SystemMonitor 实例，用于仪表盘系统指标显示。
        title: 仪表盘标题，默认 "RDK X5"。
    """

    def __init__(
        self,
        port: int = 8080,
        quality: int = 70,
        monitor: Optional[Any] = None,
        title: str = "RDK X5",
    ) -> None:
        self.port = port
        self.quality = quality
        self.monitor = monitor
        self.title = title
        self._frame: Optional[bytes] = None
        self._lock = threading.Lock()
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        # 推理指标
        self._metrics: Dict = {
            "fps": 0,
            "avg_fps": 0,
            "frame_count": 0,
        }

    def start(self) -> None:
        """启动 HTTP 服务器。"""
        streamer = self

        class Handler(BaseHTTPRequestHandler):
            """MJPEG + 仪表盘 HTTP 请求处理器。"""

            def do_GET(self) -> None:
                if self.path == "/video":
                    self._stream()
                elif self.path == "/snapshot":
                    self._snapshot()
                elif self.path == "/status":
                    self._status()
                else:
                    self._index()

            def _stream(self) -> None:
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "multipart/x-mixed-replace; boundary=frame",
                )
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
                            f"Content-Length: {len(jpg)}\r\n\r\n".encode()
                        )
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                        time.sleep(0.03)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def _snapshot(self) -> None:
                jpg = streamer.get_jpeg()
                if jpg is None:
                    self.send_error(503, "No frame yet")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)

            def _status(self) -> None:
                data: Dict = {"inference": dict(streamer._metrics)}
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

            def _index(self) -> None:
                host = self.headers.get(
                    "Host", f"localhost:{streamer.port}"
                )
                html = _build_dashboard_html(host, streamer.title)
                body = html.encode()
                self.send_response(200)
                self.send_header(
                    "Content-Type", "text/html; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt: str, *args: Any) -> None:
                pass  # 静默 HTTP 日志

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
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
            name="cambridge-streamer",
        )
        self._thread.start()
        logger.info(
            "ResultStreamer 已启动: http://0.0.0.0:%d (标题: %s)",
            self.port, self.title,
        )

    def stop(self) -> None:
        """停止 HTTP 服务器。"""
        if self._server:
            self._server.shutdown()
            logger.info("ResultStreamer 已停止")

    def update(self, frame: np.ndarray) -> None:
        """更新当前推理结果帧。

        Args:
            frame: BGR numpy 数组（OpenCV 格式）。
        """
        _, jpg = cv2.imencode(
            ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.quality]
        )
        with self._lock:
            self._frame = jpg.tobytes()

    def get_jpeg(self) -> Optional[bytes]:
        """获取当前帧的 JPEG 字节。

        Returns:
            JPEG 字节数据，无帧时返回 None。
        """
        with self._lock:
            return self._frame

    def set_metrics(self, **kwargs: Any) -> None:
        """更新推理指标。

        支持任意键值对，常用字段:
            fps: 当前帧率
            avg_fps: 平均帧率
            det_count: 检测目标数
            frame_count: 已处理帧数

        Args:
            **kwargs: 指标键值对。

        用法::

            streamer.set_metrics(fps=30.0, avg_fps=28.5, det_count=3)
        """
        self._metrics.update(kwargs)

    @property
    def frame_count(self) -> int:
        """已处理帧数。"""
        return self._metrics.get("frame_count", 0)

    @frame_count.setter
    def frame_count(self, value: int) -> None:
        self._metrics["frame_count"] = value


def _build_dashboard_html(host: str, title: str = "RDK X5") -> str:
    """生成监控面板 HTML — 视频流 + 系统状态实时刷新。

    Args:
        host: HTTP Host 头（用于生成链接）。
        title: 页面标题。

    Returns:
        完整 HTML 字符串。
    """
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>{title} — Inference Dashboard</title>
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
.video-box img {{ width: 100%; display: block; }}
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
.metric-label {{ color: #8b949e; font-size: 0.85em; }}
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
<h1>{title} — BPU Inference Dashboard</h1>
<div class="container">
  <div class="video-box">
    <img src="/video" alt="inference stream">
  </div>
  <div class="panel">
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

    document.getElementById('fps').textContent =
      (inf.fps || 0).toFixed(1);
    document.getElementById('avg_fps').textContent =
      (inf.avg_fps || 0).toFixed(1);
    document.getElementById('frames').textContent =
      (inf.frame_count || inf.frames || 0).toLocaleString();

    const cpuU = sys.cpu_usage || 0;
    document.getElementById('cpu_usage').textContent = cpuU.toFixed(1) + '%';
    document.getElementById('bar_cpu').style.width = Math.min(cpuU, 100) + '%';
    document.getElementById('cpu_freq').textContent =
      (sys.cpu_freq || 0) + ' MHz';
    document.getElementById('load').textContent =
      (sys.load_1m || 0).toFixed(2) + ' / ' + (sys.load_5m || 0).toFixed(2);

    const cpuT = sys.cpu_temp || 0;
    document.getElementById('cpu_temp').innerHTML = badge(cpuT, 60, 75);
    document.getElementById('bar_temp').style.width =
      Math.min(cpuT / 85 * 100, 100) + '%';
    const ddrT = sys.ddr_temp || 0;
    document.getElementById('ddr_temp').innerHTML = badge(ddrT, 60, 75);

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
