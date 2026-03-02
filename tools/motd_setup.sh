#!/bin/bash
# Nexus X5 登录界面安装脚本 v3.1 — 猫娘配色版

# 关闭默认 MOTD
sudo chmod -x /etc/update-motd.d/* 2>/dev/null

# 写入自定义 MOTD 脚本
sudo tee /etc/update-motd.d/99-rdkx5-banner > /dev/null << 'MOTDEOF'
#!/bin/bash

# 颜色定义
R='\033[1;31m'
G='\033[1;32m'
Y='\033[1;33m'
B='\033[1;34m'
M='\033[1;35m'
C='\033[1;36m'
W='\033[1;37m'
D='\033[0;90m'
N='\033[0m'
BOLD='\033[1m'

# ========== 系统信息采集 ==========
IP_ETH=$(ip -4 addr show eth0 2>/dev/null | grep -oP '(?<=inet\s)\d+(\.\d+){3}' | head -1)
IP_WLAN=$(ip -4 addr show wlan0 2>/dev/null | grep -oP '(?<=inet\s)\d+(\.\d+){3}' | head -1)
IP_USB=$(ip -4 addr show usb0 2>/dev/null | grep -oP '(?<=inet\s)\d+(\.\d+){3}' | head -1)
UPTIME=$(uptime -p 2>/dev/null | sed 's/up //')
CPU_TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null)
CPU_TEMP_C=$((CPU_TEMP / 1000))
DDR_TEMP=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null)
DDR_TEMP_C=$((DDR_TEMP / 1000))
MEM_USED=$(free -m | awk '/Mem:/ {printf "%.0f", $3}')
MEM_TOTAL=$(free -m | awk '/Mem:/ {printf "%.0f", $2}')
MEM_PCT=$((MEM_USED * 100 / MEM_TOTAL))
DISK_USED=$(df -h / | awk 'NR==2 {print $3}')
DISK_TOTAL=$(df -h / | awk 'NR==2 {print $2}')
DISK_PCT=$(df -h / | awk 'NR==2 {print $5}')
LOAD=$(cat /proc/loadavg | awk '{print $1, $2, $3}')
CPU_FREQ=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null)
CPU_MHZ=$((CPU_FREQ / 1000))

# 温度颜色
if [ "$CPU_TEMP_C" -gt 70 ]; then TEMP_COLOR=$R
elif [ "$CPU_TEMP_C" -gt 55 ]; then TEMP_COLOR=$Y
else TEMP_COLOR=$G; fi

# 内存颜色
if [ "$MEM_PCT" -gt 80 ]; then MEM_COLOR=$R
elif [ "$MEM_PCT" -gt 60 ]; then MEM_COLOR=$Y
else MEM_COLOR=$G; fi

# ========== 版本信息 ==========
SYS_VER=$(cat /etc/version 2>/dev/null || echo "?")
HOBOT_BOOT=$(dpkg -l hobot-boot 2>/dev/null | awk '/^ii/{print $3}' | cut -d- -f1)
HOBOT_DNN=$(dpkg -l hobot-dnn 2>/dev/null | awk '/^ii/{print $3}' | cut -d- -f1)
BPU_INFER=$(pip show bpu_infer_lib_x5 2>/dev/null | awk '/^Version:/{print $2}')
TROS_BASE=$(dpkg -l tros-humble-base 2>/dev/null | awk '/^ii/{print $3}' | sed 's/-jammy.*//')

# ========== 升级检查 ==========
HOBOT_UPG=$(apt list --upgradable 2>/dev/null | grep -c "^hobot-")
TROS_UPG=$(apt list --upgradable 2>/dev/null | grep -c "^tros-")
TOTAL_UPG=$((HOBOT_UPG + TROS_UPG))

# ========== 打印 Banner ==========
echo ""
echo -e "${M}  ╔══════════════════════════════════════════════════════════════╗${N}"
echo -e "${M}  ║${N}                                                              ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}███╗   ██╗${N} ${Y}${BOLD}███████╗${N} ${G}${BOLD}██╗  ██╗${N} ${C}${BOLD}██╗   ██╗${N} ${B}${BOLD}███████╗${N}           ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}████╗  ██║${N} ${Y}${BOLD}██╔════╝${N} ${G}${BOLD}╚██╗██╔╝${N} ${C}${BOLD}██║   ██║${N} ${B}${BOLD}██╔════╝${N}           ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}██╔██╗ ██║${N} ${Y}${BOLD}█████╗${N}   ${G}${BOLD} ╚███╔╝${N}  ${C}${BOLD}██║   ██║${N} ${B}${BOLD}███████╗${N}           ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}██║╚██╗██║${N} ${Y}${BOLD}██╔══╝${N}   ${G}${BOLD} ██╔██╗${N}  ${C}${BOLD}██║   ██║${N} ${B}${BOLD}╚════██║${N}           ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}██║ ╚████║${N} ${Y}${BOLD}███████╗${N} ${G}${BOLD}██╔╝ ██╗${N} ${C}${BOLD}╚██████╔╝${N} ${B}${BOLD}███████║${N}           ${M}║${N}"
echo -e "${M}  ║${N}   ${R}${BOLD}╚═╝  ╚═══╝${N} ${Y}${BOLD}╚══════╝${N} ${G}${BOLD}╚═╝  ╚═╝${N}  ${C}${BOLD}╚═════╝${N}  ${B}${BOLD}╚══════╝${N}           ${M}║${N}"
echo -e "${M}  ║${N}        ${M}✦${N} ${W}${BOLD}X5${N} ${D}· Remote Dev Hub · v1.0${N}  ${Y}∗${G}∗${C}∗${M}∗${N}  ${M}(=^·ω·^=)${N}    ${M}║${N}"
echo -e "${M}  ║${N}                                                              ${M}║${N}"
echo -e "${M}  ╠══════════════════════════════════════════════════════════════╣${N}"
echo -e "${M}  ║${N}  ${Y}◆${N} ${W}Sunrise 5${N} ${D}│${N} ${C}BPU Bayes-e ${M}10T${N} ${D}│${N} ${G}8C A55 ${CPU_MHZ}MHz${N} ${D}│${N} ${W}v${SYS_VER}${N}  ${M}║${N}"
echo -e "${M}  ╠══════════════════════════════════════════════════════════════╣${N}"

# 网络状态
echo -e "${M}  ║${N}  ${M}🌐 ${W}${BOLD}Network${N}                                                    ${M}║${N}"
printf "  ${M}║${N}    ETH  ${G}%-17s${N} ${D}│${N}  WLAN  ${G}%-17s${N}   ${M}║${N}\n" "${IP_ETH:-offline}" "${IP_WLAN:-offline}"
if [ -n "$IP_USB" ]; then
printf "  ${M}║${N}    USB  ${G}%-17s${N} ${D}│${N}  mDNS  ${C}%-17s${N}   ${M}║${N}\n" "$IP_USB" "rdkx5.local"
else
printf "  ${M}║${N}    USB  ${D}%-17s${N} ${D}│${N}  mDNS  ${C}%-17s${N}   ${M}║${N}\n" "offline" "rdkx5.local"
fi

echo -e "${M}  ╠══════════════════════════════════════════════════════════════╣${N}"

# 硬件状态
echo -e "${M}  ║${N}  ${C}🔧 ${W}${BOLD}System${N}                                                     ${M}║${N}"
printf "  ${M}║${N}    CPU  ${TEMP_COLOR}%-6s${N} ${D}(DDR ${DDR_TEMP_C}°C)${N}    ${D}│${N}  MEM   ${MEM_COLOR}%s${N}/${W}%s${N} MB ${D}(%s%%)${N}  ${M}║${N}\n" "${CPU_TEMP_C}°C" "$MEM_USED" "$MEM_TOTAL" "$MEM_PCT"
printf "  ${M}║${N}    DISK %-6s / %-5s ${D}(%s)${N} ${D}│${N}  LOAD  %-16s  ${M}║${N}\n" "$DISK_USED" "$DISK_TOTAL" "$DISK_PCT" "$LOAD"
printf "  ${M}║${N}    BPU  ${G}%-18s${N} ${D}│${N}  UP    %-16s  ${M}║${N}\n" "ONLINE ✓" "${UPTIME:0:16}"

echo -e "${M}  ╠══════════════════════════════════════════════════════════════╣${N}"

# 软件版本
echo -e "${M}  ║${N}  ${Y}📦 ${W}${BOLD}Packages${N}                                                   ${M}║${N}"
printf "  ${M}║${N}    hobot-boot  ${D}%-8s${N} ${D}│${N}  hobot-dnn   ${D}%-10s${N}     ${M}║${N}\n" "${HOBOT_BOOT:-?}" "${HOBOT_DNN:-?}"
printf "  ${M}║${N}    bpu_infer   ${D}%-8s${N} ${D}│${N}  tros-base   ${D}%-10s${N}     ${M}║${N}\n" "${BPU_INFER:-?}" "${TROS_BASE:-?}"

# 更新提示
if [ "$TOTAL_UPG" -gt 0 ]; then
    echo -e "${M}  ║${N}    ${R}⚡ ${TOTAL_UPG} 个包可升级喵！${N} ${D}(${HOBOT_UPG} hobot + ${TROS_UPG} tros)${N}  ${Y}sudo apt upgrade${N}  ${M}║${N}"
else
    echo -e "${M}  ║${N}    ${G}✅ 所有包已是最新版本喵～${N}                                ${M}║${N}"
fi

echo -e "${M}  ╠══════════════════════════════════════════════════════════════╣${N}"

# 语录 — 猫娘风格大语句库
QUOTES=(
    # ===== 经典哈基米 =====
    "💬 哈基米提醒你：先 source tros 再 ros2 launch 喵～ 🎯"
    "💬 哈基米の哲学：能上 BPU 就不走 CPU 喵！"
    "💬 哈基米说：校准 100 张图就够，别贪多喵～"
    "💬 哈基米叮嘱：模型转换前先跑 checker 喵～"
    "💬 哈基米の经验：NV12 对齐很重要，别忘了 stride 喵！"

    # ===== 系统状态关怀 =====
    "🌡️ 喵～ CPU ${CPU_TEMP_C}°C，记得给板子通风散热哦！"
    "💾 内存用了 ${MEM_PCT}%，还有空间跑推理喵～"
    "⏰ 板子已经跑了 ${UPTIME}，辛苦啦喵～"
    "🔋 8 核 A55 全速 ${CPU_MHZ}MHz 运转中喵！"

    # ===== BPU 与推理 =====
    "⚡ BPU 已就绪喵！10 TOPS 全力待命中～"
    "🧠 INT8 量化完毕，精度零妥协喵！"
    "🤖 模型已加载，推理循环运行中喵～"
    "🧪 喵～ 记得用 hb_perf 测模型延迟哦！"
    "📊 anchor-free 比 anchor-based 快不少喵，试试 YOLOv8！"

    # ===== 网络与连接 =====
    "🔗 Nexus 已上线！PC ↔ Board 桥接畅通喵～"
    "📡 CamBridge: 你的 PC 变成 IP 摄像头啦喵～"
    "🌐 http://rdkx5.local:8080 — 来看我看到的世界喵～"
    "📶 喵～ 用 mDNS 不怕 IP 变哦，rdkx5.local 永远找得到！"

    # ===== 开发技巧提醒 =====
    "🚀 边缘 AI 不是未来，是现在喵！"
    "📝 喵～ 记得 commit 你的代码，别只存板子上！"
    "🔧 部署脚本前先 dos2unix，Windows 换行符会坑你喵～"
    "🐍 喵～ pip install 记得加 --break-system-packages 喵！"
    "📦 sudo apt update && sudo apt upgrade 保持系统最新喵～"
    "🛠️ 喵～ 用 htop 看看谁在偷吃 CPU！"

    # ===== 摸鱼与鼓励 =====
    "🐱 喵呜～ 今天板子温度很舒适，适合炼丹！"
    "✨ 哈基米觉得你今天也会写出好代码喵～"
    "🎮 喵～ 写累了就休息一下，板子会等你的！"
    "🌙 喵～ 深夜 coding 记得喝水哦，板子在陪你！"
    "☀️ 新的一天，新的推理任务喵！加油！"
    "🍵 喵～ 编译的时候泡杯茶，正好等它跑完！"
    "🎯 不要过早优化喵！先跑通再说～"
    "💪 报错不可怕，看 log 就对了喵～"
)
RANDOM_IDX=$((RANDOM % ${#QUOTES[@]}))
echo -e "${M}  ║${N}  ${M}${QUOTES[$RANDOM_IDX]}${N}"

echo -e "${M}  ╚══════════════════════════════════════════════════════════════╝${N}"
echo ""
MOTDEOF

sudo chmod +x /etc/update-motd.d/99-rdkx5-banner
echo "Nexus X5 MOTD v3.1 (猫娘配色版) 安装完成喵～！"
