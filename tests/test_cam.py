"""板端快速测试 PC 摄像头连通性"""
import cv2
import socket

def test_connect(ip, port=9200):
    try:
        s = socket.socket()
        s.settimeout(3)
        s.connect((ip, port))
        s.close()
        return True
    except Exception:
        return False

def test_camera(ip, port=9200):
    url = f"http://{ip}:{port}/video"
    cap = cv2.VideoCapture(url)
    if cap.isOpened():
        ret, frame = cap.read()
        cap.release()
        if ret:
            return True, frame.shape
    cap.release()
    return False, None

targets = [
    ("192.168.128.102", "USB"),
    ("192.168.1.11",    "WiFi"),
]

print("=== CamBridge 连通性测试 (port 9200) ===")
for ip, name in targets:
    tcp_ok = test_connect(ip)
    print(f"  {name:5s} {ip:18s} TCP={tcp_ok}", end="")
    if tcp_ok:
        cam_ok, shape = test_camera(ip)
        print(f"  CAM={cam_ok} {shape or ''}")
    else:
        print("  (不可达)")

print("测试完成")
