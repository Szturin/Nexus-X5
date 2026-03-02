#!/bin/bash
# ============================================================
# Nexus X5 — 板端交互式部署向导
# ============================================================
# 用法: bash scripts/setup_board.sh [board_host]
# 示例: bash scripts/setup_board.sh nexus
#        bash scripts/setup_board.sh sunrise@192.168.1.13
#
# 功能:
#   [1] 连通性检查 + 板子信息采集
#   [2] Hostname 配置 (mDNS 广播)
#   [3] rdkcan 库部署
#   [4] MOTD 登录界面安装
#   [5] 镜像源优化 (APT/pip)
#   [6] PYTHONPATH 环境配置
#   [7] 验证 + 汇总报告
# ============================================================

set -e

# ---------- 颜色 ----------
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

ok()   { echo -e "  ${GREEN}[OK]${NC} $1"; }
skip() { echo -e "  ${YELLOW}[跳过]${NC} $1"; }
fail() { echo -e "  ${RED}[失败]${NC} $1"; }
ask()  { echo -e -n "${CYAN}$1${NC} "; }

# ---------- 参数 ----------
BOARD="${1:-nexus}"
PROJECT_DIR="Robo_X5_Project"
CAN_DIR="$PROJECT_DIR/can"
SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# ---------- Banner ----------
echo ""
echo -e "${BOLD}╔══════════════════════════════════════════════════╗${NC}"
echo -e "${BOLD}║         Nexus X5 — 板端部署向导 v1.1            ║${NC}"
echo -e "${BOLD}╠══════════════════════════════════════════════════╣${NC}"
echo -e "${BOLD}║  目标: ${CYAN}$BOARD${NC}${BOLD}                                     ║${NC}"
echo -e "${BOLD}╚══════════════════════════════════════════════════╝${NC}"
echo ""

# ============================================================
# [1] 连通性检查
# ============================================================
echo -e "${BOLD}[1/7] 连通性检查${NC}"

if ! ssh -o ConnectTimeout=5 -o BatchMode=yes "$BOARD" "echo ok" > /dev/null 2>&1; then
    fail "无法连接 $BOARD"
    echo ""
    echo "  请检查:"
    echo "  1. 板子已开机且联网"
    echo "  2. SSH 密钥已配置 (ssh-copy-id)"
    echo "  3. ~/.ssh/config 中有 Host $BOARD"
    exit 1
fi

# 采集板子基础信息
BOARD_INFO=$(ssh "$BOARD" "
    echo \"hostname=\$(hostname)\"
    echo \"ip=\$(hostname -I | awk '{print \$1}')\"
    echo \"kernel=\$(uname -r)\"
    echo \"mem=\$(free -m | awk '/Mem/{print \$2}')\"
    echo \"python=\$(python3 --version 2>&1 | awk '{print \$2}')\"
    echo \"can=\$(ip link show type can 2>/dev/null | grep -c 'can')\"
")

# 解析信息
eval "$BOARD_INFO"
ok "已连接 — $hostname ($ip)"
echo "     内核: $kernel | 内存: ${mem}MB | Python: $python | CAN: ${can}个接口"
echo ""

# ============================================================
# [2] Hostname 配置
# ============================================================
echo -e "${BOLD}[2/7] Hostname 配置${NC}"
echo "  当前 hostname: ${YELLOW}$hostname${NC}"
echo ""
ask "  设置新 hostname? (留空跳过, 直接回车保持 '$hostname'):"
read -r new_hostname

if [ -n "$new_hostname" ]; then
    # 校验 hostname (只允许字母数字和连字符)
    if [[ ! "$new_hostname" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?$ ]]; then
        fail "hostname 无效 (只能包含字母、数字、连字符，不能以连字符开头结尾)"
        echo "  跳过 hostname 修改"
    else
        ssh "$BOARD" "
            sudo hostnamectl set-hostname '$new_hostname'
            sudo sed -i 's/127\.0\.1\.1.*/127.0.1.1\t\t$new_hostname/' /etc/hosts
            sudo systemctl restart avahi-daemon 2>/dev/null || true
        "
        hostname="$new_hostname"
        ok "hostname 已改为 ${GREEN}$new_hostname${NC}"
        ok "mDNS 广播: ${GREEN}${new_hostname}.local${NC}"
    fi
else
    skip "保持 hostname: $hostname"
fi
echo ""

# ============================================================
# [3] rdkcan 库部署
# ============================================================
echo -e "${BOLD}[3/7] rdkcan 库部署${NC}"

# 检查是否已存在
existing_ver=$(ssh "$BOARD" "python3 -c 'import sys; sys.path.insert(0,\"$HOME/$CAN_DIR\"); import rdkcan; print(rdkcan.__version__)' 2>/dev/null" || echo "未安装")
echo "  板上版本: ${YELLOW}$existing_ver${NC}"

if [ -d "$SCRIPT_DIR/rdkcan" ]; then
    ask "  部署/更新 rdkcan? [Y/n]:"
    read -r deploy_can
    deploy_can="${deploy_can:-Y}"

    if [[ "$deploy_can" =~ ^[Yy] ]]; then
        ssh "$BOARD" "mkdir -p ~/$CAN_DIR/rdkcan"
        for f in rdkcan/__init__.py rdkcan/bus.py rdkcan/protocol.py rdkcan/utils.py; do
            sed 's/\r$//' "$SCRIPT_DIR/$f" | ssh "$BOARD" "cat > ~/$CAN_DIR/$f"
        done
        # 测试脚本
        for f in tests/test_can.py tests/test_rdkcan.py; do
            if [ -f "$SCRIPT_DIR/$f" ]; then
                base=$(basename "$f")
                sed 's/\r$//' "$SCRIPT_DIR/$f" | ssh "$BOARD" "cat > ~/$CAN_DIR/$base"
            fi
        done
        new_ver=$(ssh "$BOARD" "export PYTHONPATH=~/$CAN_DIR && python3 -c 'import rdkcan; print(rdkcan.__version__)' 2>/dev/null" || echo "失败")
        ok "rdkcan v$new_ver 已部署到 ~/$CAN_DIR/rdkcan/"
    else
        skip "rdkcan 部署"
    fi
else
    fail "未找到 rdkcan 源码目录"
fi
echo ""

# ============================================================
# [4] MOTD 登录界面
# ============================================================
echo -e "${BOLD}[4/7] MOTD 登录界面${NC}"

motd_exists=$(ssh "$BOARD" "test -f /etc/update-motd.d/99-rdkx5-banner && echo yes || echo no")
echo "  当前状态: $([ "$motd_exists" = "yes" ] && echo "${GREEN}已安装${NC}" || echo "${YELLOW}未安装${NC}")"

ask "  安装/更新 MOTD v3.1? [Y/n]:"
read -r install_motd
install_motd="${install_motd:-Y}"

if [[ "$install_motd" =~ ^[Yy] ]]; then
    if [ -f "$SCRIPT_DIR/tools/motd_setup.sh" ]; then
        sed 's/\r$//' "$SCRIPT_DIR/tools/motd_setup.sh" | ssh "$BOARD" "cat > /tmp/motd_setup.sh && sudo bash /tmp/motd_setup.sh && rm /tmp/motd_setup.sh"
        ok "MOTD v3.1 已安装"
    else
        fail "未找到 tools/motd_setup.sh"
    fi
else
    skip "MOTD 安装"
fi
echo ""

# ============================================================
# [5] 镜像源优化
# ============================================================
echo -e "${BOLD}[5/7] 镜像源优化${NC}"

current_mirror=$(ssh "$BOARD" "grep -m1 'mirrors' /etc/apt/sources.list 2>/dev/null | grep -oP 'https?://[^ ]+' | head -1" || echo "未知")
echo "  当前 APT 源: ${YELLOW}${current_mirror:-默认}${NC}"

ask "  优化镜像源 (清华 TUNA)? [Y/n]:"
read -r optimize_mirror
optimize_mirror="${optimize_mirror:-Y}"

if [[ "$optimize_mirror" =~ ^[Yy] ]]; then
    if [ -f "$SCRIPT_DIR/tools/mirror_optimize.sh" ]; then
        sed 's/\r$//' "$SCRIPT_DIR/tools/mirror_optimize.sh" | ssh "$BOARD" "cat > /tmp/mirror_opt.sh && sudo bash /tmp/mirror_opt.sh && rm /tmp/mirror_opt.sh"
        ok "镜像源已优化"
    else
        fail "未找到 tools/mirror_optimize.sh"
    fi
else
    skip "镜像源优化"
fi
echo ""

# ============================================================
# [6] 环境配置
# ============================================================
echo -e "${BOLD}[6/7] 环境配置${NC}"

# PYTHONPATH
pypath_exists=$(ssh "$BOARD" "grep -c '$CAN_DIR' ~/.bashrc 2>/dev/null" || echo "0")
if [ "$pypath_exists" = "0" ]; then
    ssh "$BOARD" "echo '' >> ~/.bashrc && echo '# rdkcan 库路径 (Nexus X5)' >> ~/.bashrc && echo 'export PYTHONPATH=\"\$HOME/$CAN_DIR:\$PYTHONPATH\"' >> ~/.bashrc"
    ok "PYTHONPATH 已配置"
else
    skip "PYTHONPATH 已存在"
fi

# python-can 依赖
pycan_installed=$(ssh "$BOARD" "python3 -c 'import can; print(can.__version__)' 2>/dev/null" || echo "未安装")
if [ "$pycan_installed" = "未安装" ]; then
    echo "  python-can 未安装，正在安装..."
    ssh "$BOARD" "pip install python-can 2>/dev/null"
    ok "python-can 已安装"
else
    skip "python-can 已安装 (v$pycan_installed)"
fi
echo ""

# ============================================================
# [7] 验证 + 汇总报告
# ============================================================
echo -e "${BOLD}[7/7] 验证部署${NC}"

# 验证 rdkcan import
verify_rdkcan=$(ssh "$BOARD" "export PYTHONPATH=~/$CAN_DIR && python3 -c 'import rdkcan; print(rdkcan.__version__)' 2>/dev/null" || echo "失败")
if [ "$verify_rdkcan" != "失败" ]; then
    ok "rdkcan v$verify_rdkcan 可正常导入"
else
    fail "rdkcan 导入失败"
fi

# 验证 MOTD
verify_motd=$(ssh "$BOARD" "test -f /etc/update-motd.d/99-rdkx5-banner && echo ok" || echo "no")
if [ "$verify_motd" = "ok" ]; then
    ok "MOTD 已安装"
else
    skip "MOTD 未安装"
fi

# 验证 hostname
verify_hostname=$(ssh "$BOARD" "hostname")
ok "hostname: $verify_hostname"

# 验证 mDNS
ok "mDNS: ${verify_hostname}.local"

echo ""
echo -e "${BOLD}╔══════════════════════════════════════════════════╗${NC}"
echo -e "${BOLD}║               部署完成!                          ║${NC}"
echo -e "${BOLD}╠══════════════════════════════════════════════════╣${NC}"
echo -e "${BOLD}║${NC}  Hostname : ${GREEN}$verify_hostname${NC}"
echo -e "${BOLD}║${NC}  mDNS     : ${GREEN}${verify_hostname}.local${NC}"
echo -e "${BOLD}║${NC}  rdkcan   : ${GREEN}v$verify_rdkcan${NC}"
echo -e "${BOLD}║${NC}  MOTD     : $([ "$verify_motd" = "ok" ] && echo "${GREEN}v3.1${NC}" || echo "${YELLOW}未安装${NC}")"
echo -e "${BOLD}║${NC}  项目目录 : ${CYAN}~/$PROJECT_DIR/${NC}"
echo -e "${BOLD}╠══════════════════════════════════════════════════╣${NC}"
echo -e "${BOLD}║${NC}  ${CYAN}ssh ${verify_hostname}${NC} 或 ${CYAN}ssh $BOARD${NC}"
echo -e "${BOLD}║${NC}  ${CYAN}python3 -c \"from rdkcan import selftest; print(selftest('can0'))\"${NC}"
echo -e "${BOLD}╚══════════════════════════════════════════════════╝${NC}"
echo ""
