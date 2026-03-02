"""
RDK X5 板端推理服务 - 接收 PC 摄像头帧，BPU 推理，回传标注结果
用法: python3 inference_server.py
"""
import cv2
import socket
import struct
import numpy as np
from time import time
import sys
import os

# 添加项目路径，复用已有的 BPU_Detect
sys.path.insert(0, os.path.expanduser("~/Robo_X5_Project/face_detect_project"))
from main import BPU_Detect

# ===== 配置 =====
LISTEN_PORT = 8888
MODEL_PATH = os.path.expanduser("~/Robo_X5_Project/face_detect_project/face_detect_demo_640.bin")
LABEL_NAMES = ["Anger", "Contempt", "Disgust", "Fear", "Happy", "Neutral", "Sad", "Surprise"]
JPEG_QUALITY = 70


def recv_exact(conn, size):
    """确保接收指定字节数"""
    buf = b""
    while len(buf) < size:
        chunk = conn.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("客户端断开")
        buf += chunk
    return buf


def main():
    # 初始化 BPU 模型
    print("正在加载模型...")
    infer = BPU_Detect(
        model_path=MODEL_PATH,
        labelnames=LABEL_NAMES,
        conf=0.4,
        iou=0.4,
        mode=True,
        is_save=False,
        verbose=False,
        enable_perf=True  # 开启性能模式
    )
    print("模型加载完成!")

    # 启动 TCP 服务
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", LISTEN_PORT))
    server.listen(1)
    print(f"推理服务已启动，监听端口 {LISTEN_PORT}，等待 PC 连接...")

    while True:
        conn, addr = server.accept()
        print(f"PC 客户端已连接: {addr}")

        frame_count = 0
        fps_stats = []

        try:
            while True:
                # 接收帧数据
                header = recv_exact(conn, 4)
                frame_size = struct.unpack('<I', header)[0]
                frame_data = recv_exact(conn, frame_size)

                # 解码
                frame = cv2.imdecode(np.frombuffer(frame_data, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue

                # BPU 推理
                t0 = time()
                infer.detect(frame)
                result_img = infer.detect_result(frame)
                t1 = time()

                fps = 1.0 / (t1 - t0) if (t1 - t0) > 0 else 0
                fps_stats.append(fps)
                frame_count += 1

                # 在画面上叠加 FPS
                cv2.putText(result_img, f"BPU FPS: {fps:.1f}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)

                # 编码并回传
                _, jpg_result = cv2.imencode('.jpg', result_img, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
                payload = jpg_result.tobytes()
                conn.sendall(struct.pack('<I', len(payload)) + payload)

                # 每 30 帧打印一次统计
                if frame_count % 30 == 0:
                    avg_fps = sum(fps_stats[-30:]) / min(len(fps_stats), 30)
                    print(f"已处理 {frame_count} 帧 | 当前 FPS: {fps:.1f} | 平均 FPS: {avg_fps:.1f}")

        except (ConnectionError, BrokenPipeError):
            print(f"客户端断开连接，共处理 {frame_count} 帧")
            if fps_stats:
                print(f"平均 FPS: {sum(fps_stats)/len(fps_stats):.1f}")
        finally:
            conn.close()
            print("等待下一个连接...")


if __name__ == "__main__":
    main()
