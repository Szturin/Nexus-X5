---
tags:
  - rdk-x5
  - nexus
  - devlink
date: 2026-03-02
---

# DevLink — 远程连接基础设施

> PC ↔ RDK X5 的连接通道。解决 Claude 沙盒限制、动态 IP、免密认证三大问题。

---

## 架构

```mermaid
sequenceDiagram
    participant C as Claude Agent
    participant W as WSL2
    participant M as mDNS (avahi)
    participant B as RDK X5

    C->>W: wsl -e bash ssh_x5.sh "cmd"
    W->>M: 解析 rdkx5-nexus.local
    M-->>W: 192.168.1.x
    W->>B: SSH (ED25519 密钥)
    B-->>W: 命令输出
    W-->>C: stdout
```

## 模块清单

| 模块 | 位置 | 职责 |
|------|------|------|
| [[Linux开发/RDK_X5_Doc/ssh_x5.sh]] | Vault | SSH 命令封装，绕过 Claude 沙盒 |
| [[Linux开发/RDK_X5_Doc/update_ssh_config.sh]] | Vault | WSL SSH config 更新脚本 |
| [[Linux开发/RDK_X5_Doc/fix_ssh_config.ps1]] | Vault | Windows SSH config 修复脚本 |
| WSL `~/.ssh/config` | WSL | SSH 别名 `nexus` / `rdkx5` → `rdkx5-nexus.local` |
| WSL `~/.ssh/id_rdk_x5` | WSL | ED25519 密钥对 |
| 板子 `/etc/hostname` | 板端 | `rdkx5-nexus` |
| 板子 `avahi-daemon` | 板端 | mDNS 广播服务 |

## 连接方式

**日常使用** (进 WSL 后):
```bash
ssh nexus              # 交互式登录
ssh nexus "uname -a"   # 单条命令
```

**Claude Agent 调用**:
```bash
wsl -e bash "Linux开发/RDK_X5_Doc/ssh_x5.sh" "命令"
```

**含绝对路径的命令** (绕沙盒):
```bash
echo '命令含 /etc/xxx' | wsl -e ssh nexus bash
```

## 安全模型

- **身份认证**: ED25519 非对称密钥，板子只认 `turin@LAPTOP` 的公钥
- **主机验证**: 板子指纹 `SHA256:FZosL+VH...`，防中间人
- **网络发现**: mDNS 仅限局域网广播，外网不可见
