"""
PC 客户端 - 采集本地摄像头画面，发送到 RDK X5 推理，接收并显示结果
用法: python pc_client.py [板子IP]
"""
import cv2
import socket
import struct
import numpy as np
import sys

# ===== 配置 =====
RDK_HOST = sys.argv[1] if len(sys.argv) > 1 else "192.168.128.10"
RDK_PORT = 8888
JPEG_QUALITY = 80  # 压缩质量 (越高越清晰，带宽越大)


def recv_exact(sock, size):
    """确保接收指定字节数的数据"""
    buf = b""
    while len(buf) < size:
        chunk = sock.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("连接断开")
        buf += chunk
    return buf


def main():
    # 打开摄像头
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("错误: 无法打开摄像头")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    print(f"正在连接 RDK X5 ({RDK_HOST}:{RDK_PORT}) ...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((RDK_HOST, RDK_PORT))
    except ConnectionRefusedError:
        print(f"连接失败！请确认板端 inference_server.py 已启动")
        return
    print("连接成功！按 'q' 退出")

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # 编码并发送帧
            _, jpg_data = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
            payload = jpg_data.tobytes()
            sock.sendall(struct.pack('<I', len(payload)) + payload)

            # 接收推理结果帧
            header = recv_exact(sock, 4)
            result_size = struct.unpack('<I', header)[0]
            result_data = recv_exact(sock, result_size)

            # 解码并显示
            result_img = cv2.imdecode(np.frombuffer(result_data, dtype=np.uint8), cv2.IMREAD_COLOR)
            if result_img is not None:
                cv2.imshow("RDK X5 Detection", result_img)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

    except (ConnectionError, BrokenPipeError) as e:
        print(f"连接中断: {e}")
    finally:
        sock.close()
        cap.release()
        cv2.destroyAllWindows()
        print("已断开连接")


if __name__ == "__main__":
    main()
