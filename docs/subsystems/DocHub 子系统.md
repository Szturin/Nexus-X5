---
tags:
  - rdk-x5
  - nexus
  - dochub
date: 2026-03-02
---

# DocHub — 文档与知识体系

> 离线文档库 + AI 上下文 + Claude Skill，让每次开发会话都有完整的知识背景。

---

## 模块清单

| 模块 | 位置 | 职责 |
|------|------|------|
| **CLAUDE.md** | [[Linux开发/RDK_X5_Doc/CLAUDE.md]] | AI 上下文文件，板子状态/SSH 方法/项目信息 |
| **文档导航** | [[Linux开发/RDK_X5_Doc/RDK X5 文档导航.md]] | 276 篇官方文档 wikilink 索引 |
| **官方文档仓库** | `rdk_doc_repo/` | D-Robotics/rdk_doc 完整离线副本 |
| **版本记录** | [[Linux开发/RDK_X5_Doc/release_notes/v1.0]] | 版本发布说明 |
| **nexus 架构文档** | 本目录 | 子系统设计文档 |
| **rdkx5 Skill** | `C:\Users\123\.claude\skills\rdkx5\` | Claude Code 自动加载上下文 |

## 官方文档结构

```
rdk_doc_repo/docs/
├── 01_Quick_start/           # 硬件介绍、系统烧录
├── 02_System_configuration/  # 网络、频率管理
├── 03_Basic_Application/     # 40PIN / C / Python 示例
├── 04_Algorithm_Application/ # ⭐ Model Zoo、bpu_infer_lib
├── 05_Robot_development/     # ⭐ TROS、YOLO 部署、LLM
├── 06_Application_case/      # AMR、巡线案例
├── 07_Advanced_development/  # ⭐⭐ 算法工具链 (PTQ/算子)
├── 08_FAQ/                   # 常见问题
├── 09_Appendix/              # 命令手册
└── 10_Release_Note/          # 官方版本记录
```

## AI 知识链路

```mermaid
flowchart TD
    SKILL["rdkx5 Skill\n触发词: 板子/RDK/X5"] -->|"加载"| CLAUDE["CLAUDE.md\n硬件+SSH+项目"]
    CLAUDE -->|"引用"| NAV["文档导航.md\n276篇索引"]
    NAV -->|"wikilink"| DOCS["rdk_doc_repo\n官方文档"]
    SKILL -->|"引用"| ARCH["nexus/\n架构文档"]

    style SKILL fill:#0f3460,stroke:#e94560,color:#eee
```
