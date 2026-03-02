#!/bin/bash
# RDK X5 镜像源优化脚本
# 优化 APT / pip / Docker 国内镜像，提升下载速度
# 用法: sudo bash mirror_optimize.sh

set -e

# ===== 颜色 =====
G='\033[1;32m'
Y='\033[1;33m'
C='\033[1;36m'
R='\033[1;31m'
N='\033[0m'

echo -e "${C}╔════════════════════════════════════════╗${N}"
echo -e "${C}║  RDK X5 镜像源优化工具 v1.0           ║${N}"
echo -e "${C}╚════════════════════════════════════════╝${N}"
echo ""

# ===== 权限检查 =====
if [ "$(id -u)" -ne 0 ]; then
    echo -e "${R}请使用 sudo 运行此脚本${N}"
    exit 1
fi

REAL_USER="${SUDO_USER:-$(whoami)}"
REAL_HOME=$(eval echo "~$REAL_USER")

# ===== 1. APT 源优化 =====
echo -e "${Y}[1/4] 优化 APT 源...${N}"

# 备份原配置
cp /etc/apt/sources.list /etc/apt/sources.list.bak.$(date +%Y%m%d)
echo -e "  ${G}✓${N} 已备份原 sources.list"

# 写入优化后的 sources.list
# 策略：使用清华 CDN（最稳定）+ HTTPS
cat > /etc/apt/sources.list << 'EOF'
# RDK X5 优化镜像源 - 清华大学 TUNA
# 备份: sources.list.bak.*
# 备选: 将 mirrors.tuna.tsinghua.edu.cn 替换为:
#   mirrors.aliyun.com        (阿里云)
#   mirrors.ustc.edu.cn       (中科大)
#   mirrors.huaweicloud.com   (华为云)

deb http://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports/ jammy main restricted universe multiverse
deb http://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports/ jammy-updates main restricted universe multiverse
deb http://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports/ jammy-security main restricted universe multiverse
deb http://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports/ jammy-backports main restricted universe multiverse
EOF
echo -e "  ${G}✓${N} APT 主源 → 清华 CDN"

# ROS2 源优化
if [ -f /etc/apt/sources.list.d/ros2.list ]; then
    cp /etc/apt/sources.list.d/ros2.list /etc/apt/sources.list.d/ros2.list.bak
    cat > /etc/apt/sources.list.d/ros2.list << 'EOF'
deb [arch=arm64 signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://mirrors.tuna.tsinghua.edu.cn/ros2/ubuntu jammy main
EOF
    echo -e "  ${G}✓${N} ROS2 源 → 清华 CDN"
fi

# D-Robotics 源保持官方（无国内镜像）
echo -e "  ${G}✓${N} D-Robotics 源保持官方 (archive.d-robotics.cc)"

# ===== 2. pip 源优化 =====
echo -e "${Y}[2/4] 优化 pip 源...${N}"

# 为实际用户配置（非 root）
PIP_DIR="${REAL_HOME}/.config/pip"
mkdir -p "$PIP_DIR"
cat > "${PIP_DIR}/pip.conf" << 'EOF'
[global]
index-url = https://pypi.tuna.tsinghua.edu.cn/simple/
trusted-host = pypi.tuna.tsinghua.edu.cn
timeout = 30

[install]
trusted-host = pypi.tuna.tsinghua.edu.cn
EOF
chown -R "$REAL_USER:$REAL_USER" "$PIP_DIR"

# root 用户也配置一份
mkdir -p /root/.config/pip
cp "${PIP_DIR}/pip.conf" /root/.config/pip/pip.conf

echo -e "  ${G}✓${N} pip 源 → 清华 PyPI"

# ===== 3. Docker 镜像加速（如果已安装） =====
echo -e "${Y}[3/4] 检查 Docker 配置...${N}"

if command -v docker &>/dev/null; then
    mkdir -p /etc/docker
    if [ ! -f /etc/docker/daemon.json ] || [ "$(cat /etc/docker/daemon.json 2>/dev/null)" = "{}" ] || [ ! -s /etc/docker/daemon.json ]; then
        cat > /etc/docker/daemon.json << 'EOF'
{
    "registry-mirrors": [
        "https://docker.1ms.run",
        "https://docker.xuanyuan.me"
    ]
}
EOF
        echo -e "  ${G}✓${N} Docker 镜像加速已配置"
        # 重启 Docker（如果正在运行）
        if systemctl is-active docker &>/dev/null; then
            systemctl restart docker
            echo -e "  ${G}✓${N} Docker 服务已重启"
        fi
    else
        echo -e "  ${Y}⚠${N} Docker 已有自定义配置，跳过"
    fi
else
    echo -e "  ${G}-${N} Docker 未安装，跳过"
fi

# ===== 4. 刷新 APT 缓存 =====
echo -e "${Y}[4/4] 刷新 APT 缓存...${N}"
apt update -qq 2>&1 | tail -3
echo -e "  ${G}✓${N} APT 缓存已刷新"

# ===== 汇总 =====
echo ""
echo -e "${C}╔════════════════════════════════════════╗${N}"
echo -e "${C}║  优化完成！当前镜像配置:               ║${N}"
echo -e "${C}╠════════════════════════════════════════╣${N}"
echo -e "${C}║${N}  APT      → 清华 TUNA CDN            ${C}║${N}"
echo -e "${C}║${N}  ROS2     → 清华 TUNA CDN            ${C}║${N}"
echo -e "${C}║${N}  pip      → 清华 PyPI                ${C}║${N}"
echo -e "${C}║${N}  D-Robot  → 官方源 (无镜像)          ${C}║${N}"
if command -v docker &>/dev/null; then
echo -e "${C}║${N}  Docker   → 国内加速镜像             ${C}║${N}"
fi
echo -e "${C}╠════════════════════════════════════════╣${N}"
echo -e "${C}║${N}  ${Y}如需切换镜像，编辑:${N}                ${C}║${N}"
echo -e "${C}║${N}  /etc/apt/sources.list               ${C}║${N}"
echo -e "${C}║${N}  ~/.config/pip/pip.conf               ${C}║${N}"
echo -e "${C}╚════════════════════════════════════════╝${N}"
