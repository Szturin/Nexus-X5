---
tags:
  - rdk-x5
  - nexus
  - sysforge
date: 2026-03-02
---

# SysForge — 系统配置与运维

> 板子的"装修队"——MOTD 登录界面、镜像源优化、hostname 管理、环境变量配置。

---

## 模块清单

| 模块 | 文件 | 职责 |
|------|------|------|
| **MOTD v3.1** | [[Linux开发/RDK_X5_Doc/motd_setup.sh]] | 猫娘风格登录界面，系统状态 + 版本 + 升级提示 + 33 条语录 |
| **镜像源优化** | [[Linux开发/RDK_X5_Doc/mirror_optimize.sh]] | APT/pip/Docker 一键切换清华源 |
| **hostname** | 板端 `/etc/hostname` | `rdkx5-nexus`，avahi 自动广播 |
| **PYTHONPATH** | [[Linux开发/RDK_X5_Doc/pythonpath_setup.sh]] | `.bashrc` 配置 rdkcan 库路径 |

## MOTD 展示内容

```
╔══════════════════════════════════════════════╗
║   NEXUS (彩虹渐变 ASCII Art)  (=^·ω·^=)     ║
╠══════════════════════════════════════════════╣
║  🌐 Network: ETH/WLAN/USB/mDNS              ║
║  🔧 System:  CPU温度/内存/磁盘/负载/BPU      ║
║  📦 Packages: hobot/dnn/bpu/tros + 升级提示  ║
║  ✨ 随机猫娘语录 (33条, 6分类)               ║
╚══════════════════════════════════════════════╝
```

## 镜像源配置

| 工具 | 镜像 | 提速效果 |
|------|------|---------|
| APT (Ubuntu) | 清华 TUNA CDN | 10x+ |
| APT (ROS2) | 清华 TUNA CDN | 10x+ |
| APT (D-Robotics) | 官方源 (无国内镜像) | 不变 |
| pip | 清华 PyPI | 10x+ |
