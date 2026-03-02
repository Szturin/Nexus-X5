"""YOLO TROS 检测节点 — cambridge 库 + BPU 推理 + 浏览器实时可视化。

演示 cambridge 库的完整使用：PC 摄像头 → 自动发现 → BPU YOLO 推理
→ ROS2 话题发布 → HTTP 仪表盘回传浏览器。

数据链路:
    PC cam_server :9200 → RemoteCamera → BPU YOLO → ResultStreamer :8080
                                                  → ROS2 /yolo/detections
                                                  → ROS2 /yolo/result_jpeg

用法 (TROS 模式):
    source /opt/tros/humble/setup.bash
    cd ~/Robo_X5_Project
    python3 cambridge/examples/yolo_tros_node.py \\
        --ros-args -p model:=yolov5.bin

用法 (纯 Python，无需 ROS2):
    cd ~/Robo_X5_Project
    python3 cambridge/examples/yolo_tros_node.py --model yolov5.bin

浏览器:
    http://rdkx5.local:8080
"""

import argparse
import json
import logging
import os
import sys
import time
from typing import Dict, List, Optional

import cv2
import numpy as np

# cambridge 库（板端已部署到 ~/Robo_X5_Project/cambridge/）
sys.path.insert(0, os.path.expanduser("~/Robo_X5_Project"))
from cambridge import RemoteCamera, ResultStreamer, SystemMonitor

# BPU 推理引擎
from hobot_dnn import pyeasy_dnn as dnn

# ROS2 可选依赖
try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import CompressedImage
    from std_msgs.msg import String

    _ROS2 = True
except ImportError:
    _ROS2 = False
    Node = object  # type: ignore

log = logging.getLogger("yolo_tros")

# ============================================================
#  COCO 80 类标签
# ============================================================

COCO_LABELS = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep",
    "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv",
    "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
]

# 每个类别一个颜色
COLORS = [
    (56, 56, 255), (151, 157, 255), (31, 112, 255), (29, 178, 255),
    (49, 210, 207), (10, 249, 72), (23, 204, 146), (134, 219, 61),
    (182, 219, 61), (221, 211, 48), (255, 191, 0), (255, 140, 0),
    (255, 99, 71), (255, 48, 48), (210, 50, 160), (154, 50, 205),
    (95, 0, 255), (0, 120, 255), (0, 180, 255), (0, 255, 170),
]


# ============================================================
#  YOLODetector — BPU 推理
# ============================================================

class YOLODetector:
    """BPU YOLO 目标检测器，支持 YOLOv5/v8 自动识别。

    Args:
        model_path: BPU .bin 模型路径。
        conf: 置信度阈值。
        nms_thresh: NMS IoU 阈值。
        labels: 类别名称列表。
    """

    def __init__(
        self,
        model_path: str,
        conf: float = 0.5,
        nms_thresh: float = 0.45,
        labels: Optional[List[str]] = None,
    ) -> None:
        self.conf = conf
        self.nms_thresh = nms_thresh
        self.labels = labels or COCO_LABELS

        log.info("加载模型: %s", model_path)
        self._model = dnn.load(model_path)[0]

        inp = self._model.inputs[0]
        self.input_h = inp.properties.shape[2]
        self.input_w = inp.properties.shape[3]
        self._inp_type = inp.properties.tensor_type

        log.info("模型输入: %dx%d, type=%s", self.input_w, self.input_h, self._inp_type)

    def detect(self, frame: np.ndarray) -> List[Dict]:
        """检测单帧，返回 [{bbox, confidence, class_id, label}, ...]。"""
        h_orig, w_orig = frame.shape[:2]
        img, ratio, pad = self._preprocess(frame)
        outputs = self._model.forward(img)
        raw = self._decode(outputs)
        if len(raw) == 0:
            return []
        kept = self._nms(raw)
        results = []
        for x1, y1, x2, y2, conf, cid in kept:
            x1 = max(0, min(int((x1 - pad[0]) / ratio), w_orig))
            y1 = max(0, min(int((y1 - pad[1]) / ratio), h_orig))
            x2 = max(0, min(int((x2 - pad[0]) / ratio), w_orig))
            y2 = max(0, min(int((y2 - pad[1]) / ratio), h_orig))
            cid = int(cid)
            results.append({
                "bbox": [x1, y1, x2, y2],
                "confidence": round(float(conf), 3),
                "class_id": cid,
                "label": self.labels[cid] if cid < len(self.labels) else f"cls_{cid}",
            })
        return results

    def _preprocess(self, frame):
        """Letterbox 等比缩放 + 灰色填充。"""
        h, w = frame.shape[:2]
        ratio = min(self.input_w / w, self.input_h / h)
        new_w, new_h = int(w * ratio), int(h * ratio)
        resized = cv2.resize(frame, (new_w, new_h))
        canvas = np.full((self.input_h, self.input_w, 3), 128, dtype=np.uint8)
        px, py = (self.input_w - new_w) // 2, (self.input_h - new_h) // 2
        canvas[py:py + new_h, px:px + new_w] = resized
        if "NV12" in str(self._inp_type):
            h_, w_ = canvas.shape[:2]
            yuv = cv2.cvtColor(canvas, cv2.COLOR_BGR2YUV_I420)
            y = yuv[:h_, :]
            u = yuv[h_:h_ + h_ // 4].reshape(h_ // 2, w_ // 2)
            v = yuv[h_ + h_ // 4:].reshape(h_ // 2, w_ // 2)
            uv = np.zeros((h_ // 2, w_), dtype=np.uint8)
            uv[:, 0::2] = u
            uv[:, 1::2] = v
            canvas = np.concatenate([y, uv], axis=0)
        return canvas, ratio, (px, py)

    def _decode(self, outputs) -> np.ndarray:
        """解码 BPU 输出，自动识别 YOLOv5(3输出) / YOLOv8(6输出)。"""
        n = len(outputs)

        # BPU YOLOv8: 6 输出 = 3 × (cls_f32 + bbox_i32_DFL)
        if n == 6 and outputs[0].buffer.squeeze().shape[-1] == len(self.labels):
            return self._decode_bpu_v8(outputs)

        # BPU YOLOv5: 3 输出，每个 reshape 成 (N, 5+nc)
        if n == 3:
            return self._decode_bpu_v5(outputs)

        # 单输出 ONNX 格式 (兜底)
        if n == 1:
            buf = outputs[0].buffer.squeeze()
            if buf.ndim < 2:
                return np.zeros((0, 6), dtype=np.float32)
            if buf.shape[0] < buf.shape[1]:
                buf = buf.T
            nc = len(self.labels)
            if buf.shape[1] == 5 + nc:
                return self._decode_v5_raw(buf, nc)
            elif buf.shape[1] == 4 + nc:
                return self._decode_v8_raw(buf, nc)

        return np.zeros((0, 6), dtype=np.float32)

    # ---- BPU YOLOv8 (6 输出, anchor-free DFL) ----

    def _decode_bpu_v8(self, outputs) -> np.ndarray:
        """解码 BPU YOLOv8: 3 检测头 × (cls_f32 + bbox_i32_DFL)。

        输出格式 (实测):
            [0] (H,W,80) float32  cls   stride=8
            [1] (H,W,64) int32    bbox  stride=8   scale_data=[64]
            [2] (H,W,80) float32  cls   stride=16
            [3] (H,W,64) int32    bbox  stride=16
            [4] (H,W,80) float32  cls   stride=32
            [5] (H,W,64) int32    bbox  stride=32
        """
        all_dets = []
        arange16 = np.arange(16, dtype=np.float32)

        for head in range(3):
            cls_out = outputs[head * 2]
            box_out = outputs[head * 2 + 1]

            cls_buf = cls_out.buffer.squeeze()    # (H, W, 80)
            box_buf = box_out.buffer.squeeze()    # (H, W, 64)
            scale = np.array(box_out.properties.scale_data, dtype=np.float32)

            H, W = cls_buf.shape[0], cls_buf.shape[1]
            stride = self.input_w // W

            # sigmoid 分类分数
            scores = 1.0 / (1.0 + np.exp(-cls_buf.astype(np.float32)))
            max_scores = scores.max(axis=-1)          # (H, W)

            # 置信度阈值过滤
            mask = max_scores > self.conf
            if not np.any(mask):
                continue

            gy, gx = np.where(mask)
            conf = max_scores[mask]
            cls_ids = scores[mask].argmax(axis=-1).astype(np.float32)

            # bbox 反量化: int32 × scale_data → float32
            box_masked = box_buf[mask].astype(np.float32) * scale  # (N, 64)

            # DFL: (N, 64) → (N, 4, 16) → softmax → 加权求和 → 4 距离
            dfl = box_masked.reshape(-1, 4, 16)
            dfl -= dfl.max(axis=2, keepdims=True)     # 数值稳定
            dfl_exp = np.exp(dfl)
            dfl_soft = dfl_exp / dfl_exp.sum(axis=2, keepdims=True)
            dist = (dfl_soft * arange16).sum(axis=2)  # (N, 4) = l,t,r,b

            # 网格坐标 → 像素坐标
            cx = (gx + 0.5) * stride
            cy = (gy + 0.5) * stride
            x1 = cx - dist[:, 0] * stride
            y1 = cy - dist[:, 1] * stride
            x2 = cx + dist[:, 2] * stride
            y2 = cy + dist[:, 3] * stride

            dets = np.stack([x1, y1, x2, y2, conf, cls_ids], axis=1)
            all_dets.append(dets)

        if not all_dets:
            return np.zeros((0, 6), dtype=np.float32)
        return np.concatenate(all_dets, axis=0)

    # ---- BPU YOLOv5 (3 输出, anchor-based) ----

    def _decode_bpu_v5(self, outputs) -> np.ndarray:
        """解码 BPU YOLOv5: 3 个输出头，每个 reshape 成 (N, 5+nc)。

        参考 face_detect_project/BPU_Detect.PostProcess() 的解码方式。
        """
        nc = len(self.labels)
        strides = [8, 16, 32]
        all_dets = []

        for i, out in enumerate(outputs):
            pred = out.buffer.reshape(-1, 5 + nc)
            stride = strides[i]
            H = self.input_h // stride
            W = self.input_w // stride

            # obj_conf × cls_conf (YOLOv5 风格)
            raw_cls_max = np.max(pred[:, 5:], axis=1)
            scores = 1.0 / ((1 + np.exp(-pred[:, 4])) * (1 + np.exp(-raw_cls_max)))
            valid = scores >= self.conf
            if not np.any(valid):
                continue

            cls_ids = np.argmax(pred[valid, 5:], axis=1).astype(np.float32)
            conf = scores[valid]

            # anchor 解码 (sigmoid → grid offset → scale by anchor)
            dxywh = 1.0 / (1.0 + np.exp(-pred[valid, :4]))

            # 生成网格
            grid_x = np.tile(np.arange(W), H)
            grid_y = np.repeat(np.arange(H), W)
            grid = np.stack([grid_x, grid_y], axis=1)
            grid = np.tile(grid, (3, 1))  # 3 anchors
            grid_valid = grid[valid]

            cx = (dxywh[:, 0] * 2.0 + grid_valid[:, 0] - 1.0) * stride
            cy = (dxywh[:, 1] * 2.0 + grid_valid[:, 1] - 1.0) * stride

            # anchors (需与模型训练时匹配)
            anchors_layer = np.array([
                [10, 13], [16, 30], [33, 23],    # P3/8
                [30, 61], [62, 45], [59, 119],   # P4/16
                [116, 90], [156, 198], [373, 326] # P5/32
            ])
            a = np.tile(anchors_layer[i * 3:(i + 1) * 3], (H * W, 1))
            a_valid = a[valid]

            w = (dxywh[:, 2] * 2.0) ** 2 * a_valid[:, 0]
            h = (dxywh[:, 3] * 2.0) ** 2 * a_valid[:, 1]

            x1 = cx - w * 0.5
            y1 = cy - h * 0.5
            x2 = cx + w * 0.5
            y2 = cy + h * 0.5

            dets = np.stack([x1, y1, x2, y2, conf, cls_ids], axis=1)
            all_dets.append(dets)

        if not all_dets:
            return np.zeros((0, 6), dtype=np.float32)
        return np.concatenate(all_dets, axis=0)

    # ---- 单输出 ONNX 兜底 ----

    def _decode_v5_raw(self, buf, nc):
        obj = buf[:, 4]
        cls_s = buf[:, 5:5 + nc]
        cids = np.argmax(cls_s, axis=1)
        confs = obj * np.max(cls_s, axis=1)
        m = confs > self.conf
        if not np.any(m):
            return np.zeros((0, 6), dtype=np.float32)
        cx, cy, w, h = buf[m, 0], buf[m, 1], buf[m, 2], buf[m, 3]
        return np.stack([cx - w/2, cy - h/2, cx + w/2, cy + h/2,
                         confs[m], cids[m].astype(np.float32)], axis=1)

    def _decode_v8_raw(self, buf, nc):
        cls_s = buf[:, 4:4 + nc]
        cids = np.argmax(cls_s, axis=1)
        confs = np.max(cls_s, axis=1)
        m = confs > self.conf
        if not np.any(m):
            return np.zeros((0, 6), dtype=np.float32)
        cx, cy, w, h = buf[m, 0], buf[m, 1], buf[m, 2], buf[m, 3]
        return np.stack([cx - w/2, cy - h/2, cx + w/2, cy + h/2,
                         confs[m], cids[m].astype(np.float32)], axis=1)

    def _nms(self, dets):
        x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
        areas = (x2 - x1) * (y2 - y1)
        order = scores.argsort()[::-1]
        keep = []
        while len(order):
            i = order[0]
            keep.append(i)
            if len(order) == 1:
                break
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
            iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
            order = order[np.where(iou <= self.nms_thresh)[0] + 1]
        return dets[keep]


# ============================================================
#  可视化
# ============================================================

def draw_detections(frame: np.ndarray, dets: List[Dict]) -> np.ndarray:
    """绘制检测框 + 标签。"""
    out = frame.copy()
    for d in dets:
        x1, y1, x2, y2 = d["bbox"]
        color = COLORS[d["class_id"] % len(COLORS)]
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        txt = f'{d["label"]} {d["confidence"]:.2f}'
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(out, (x1, y1 - th - 6), (x1 + tw, y1), color, -1)
        cv2.putText(out, txt, (x1, y1 - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return out


# ============================================================
#  TROS 节点 / 纯 Python 模式
# ============================================================

class YoloDetectNode(Node):  # type: ignore[misc]
    """TROS YOLO 检测节点。

    ROS2 参数:
        model:       BPU .bin 模型路径 (必填)
        conf:        置信度阈值 (默认 0.5)
        nms:         NMS IoU 阈值 (默认 0.45)
        cam_host:    PC IP，空则自动发现
        cam_port:    PC 摄像头端口 (默认 9200)
        stream_port: HTTP 仪表盘端口 (默认 8080)
    """

    def __init__(self, model: str = "", **kwargs) -> None:
        if _ROS2:
            super().__init__("yolo_detect")
            self.declare_parameter("model", model)
            self.declare_parameter("conf", 0.5)
            self.declare_parameter("nms", 0.45)
            self.declare_parameter("cam_host", "")
            self.declare_parameter("cam_port", 9200)
            self.declare_parameter("stream_port", 8080)

            model = self.get_parameter("model").value
            conf = self.get_parameter("conf").value
            nms_t = self.get_parameter("nms").value
            cam_host = self.get_parameter("cam_host").value or None
            cam_port = self.get_parameter("cam_port").value
            stream_port = self.get_parameter("stream_port").value
            _log = self.get_logger().info
        else:
            conf = kwargs.get("conf", 0.5)
            nms_t = kwargs.get("nms", 0.45)
            cam_host = kwargs.get("cam_host") or None
            cam_port = kwargs.get("cam_port", 9200)
            stream_port = kwargs.get("stream_port", 8080)
            _log = log.info

        if not model:
            msg = "必须指定模型路径! --ros-args -p model:=xxx.bin 或 --model xxx.bin"
            if _ROS2:
                self.get_logger().error(msg)
            raise ValueError(msg)

        # --- cambridge 基础设施 (仅 4 行!) ---
        _log("连接 PC 摄像头...")
        self._cam = RemoteCamera(host=cam_host, port=cam_port)
        self._monitor = SystemMonitor(interval=1.0)
        self._monitor.start()
        self._streamer = ResultStreamer(
            port=stream_port, monitor=self._monitor, title="YOLO Detection"
        )
        self._streamer.start()
        _log(f"HTTP 仪表盘: http://0.0.0.0:{stream_port}")

        # --- YOLO 检测器 ---
        self._detector = YOLODetector(model, conf=conf, nms_thresh=nms_t)

        # --- ROS2 话题发布 ---
        if _ROS2:
            self._det_pub = self.create_publisher(String, "/yolo/detections", 10)
            self._img_pub = self.create_publisher(
                CompressedImage, "/yolo/result_jpeg", 10
            )
            self._timer = self.create_timer(0.01, self._tick)
            self.get_logger().info("TROS 节点就绪，发布: /yolo/detections, /yolo/result_jpeg")

        # --- 统计 ---
        self._frame_count = 0
        self._fps_list: List[float] = []

    def _tick(self) -> None:
        """定时回调（TROS 模式）。"""
        dets, annotated, fps = self._process_frame()
        if annotated is None:
            return

        # 发布检测结果 JSON
        det_json = json.dumps(dets, ensure_ascii=False)
        self._det_pub.publish(String(data=det_json))

        # 发布标注图像
        _, jpg = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 70])
        msg = CompressedImage()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "yolo"
        msg.format = "jpeg"
        msg.data = jpg.tobytes()
        self._img_pub.publish(msg)

    def _process_frame(self):
        """读帧 → 推理 → 更新仪表盘。返回 (dets, annotated, fps)。"""
        ret, frame = self._cam.read()
        if not ret:
            return [], None, 0

        t0 = time.time()
        dets = self._detector.detect(frame)
        fps = 1.0 / max(time.time() - t0, 1e-6)

        self._frame_count += 1
        self._fps_list.append(fps)
        if len(self._fps_list) > 60:
            self._fps_list = self._fps_list[-60:]
        avg_fps = sum(self._fps_list) / len(self._fps_list)

        annotated = draw_detections(frame, dets)

        # cambridge 回传
        self._streamer.update(annotated)
        self._streamer.set_metrics(
            fps=round(fps, 1),
            avg_fps=round(avg_fps, 1),
            det_count=len(dets),
            frame_count=self._frame_count,
        )

        # 终端日志
        if self._frame_count % 30 == 0:
            sys_stats = self._monitor.get()
            cpu_t = sys_stats.get("cpu_temp", -1)
            mem_u = sys_stats.get("mem_used", -1)
            log.info(
                "#%5d | %.1f FPS (avg %.1f) | %d dets | CPU %.0f°C | Mem %dMB",
                self._frame_count, fps, avg_fps, len(dets), cpu_t, mem_u,
            )

        return dets, annotated, fps

    def run_standalone(self) -> None:
        """纯 Python 主循环（无 ROS2 时使用）。"""
        log.info("纯 Python 模式启动 (无 ROS2)")
        log.info("按 Ctrl+C 停止")
        try:
            while True:
                self._process_frame()
        except KeyboardInterrupt:
            log.info("停止")
        finally:
            self._cam.release()
            self._monitor.stop()
            self._streamer.stop()

    def destroy_node(self) -> None:
        """清理资源。"""
        self._cam.release()
        self._monitor.stop()
        self._streamer.stop()
        if _ROS2:
            super().destroy_node()


# ============================================================
#  入口
# ============================================================

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    if _ROS2 and "--model" not in sys.argv:
        # TROS 模式: ros2 run / python3 xxx.py --ros-args -p model:=xxx.bin
        rclpy.init()
        try:
            node = YoloDetectNode()
            rclpy.spin(node)
        except (KeyboardInterrupt, ValueError):
            pass
        finally:
            if "node" in locals():
                node.destroy_node()
            rclpy.shutdown()
    else:
        # 纯 Python 模式: python3 xxx.py --model xxx.bin
        parser = argparse.ArgumentParser(description="YOLO BPU 检测 (cambridge)")
        parser.add_argument("--model", required=True, help="BPU .bin 模型路径")
        parser.add_argument("--conf", type=float, default=0.5, help="置信度阈值")
        parser.add_argument("--nms", type=float, default=0.45, help="NMS 阈值")
        parser.add_argument("--cam-host", default=None, help="PC IP (空=自动发现)")
        parser.add_argument("--cam-port", type=int, default=9200, help="PC 端口")
        parser.add_argument("--stream-port", type=int, default=8080, help="HTTP 端口")
        args = parser.parse_args()

        node = YoloDetectNode(
            model=args.model, conf=args.conf, nms=args.nms,
            cam_host=args.cam_host, cam_port=args.cam_port,
            stream_port=args.stream_port,
        )
        node.run_standalone()


if __name__ == "__main__":
    main()
