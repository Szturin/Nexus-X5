#!/bin/bash
# RDK X5 SSH 封装脚本
# 用法: bash ssh_x5.sh "要在板子上执行的命令"
# 示例: bash ssh_x5.sh "uname -a && free -h"

if [ -z "$1" ]; then
    echo "用法: bash ssh_x5.sh \"远程命令\""
    exit 1
fi

echo "$1" | ssh -o BatchMode=yes -o ConnectTimeout=5 nexus bash
