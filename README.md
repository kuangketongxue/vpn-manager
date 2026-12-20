# VPN Manager Skill

WorkBuddy / Claude Code 的 VPN 管理 skill——基于 [sing-box](https://sing-box.sagernet.org/) 内核的本地代理管理工具，处理启动、关闭、状态检查、节点池刷新、分流异常诊断。

> 为 Windows 打造，解决国内网络环境下「免费节点不稳定 + 分流规则被墙」的痛点。

## 它解决什么

- **节点自动优选**：`urltest` 每 10 秒探测全部节点，自动切到延迟最低的；节点挂了自动跳过
- **国内直连分流**：国内域名白名单 + 本地规则集（`geosite-cn` / `geoip-cn`）→ 直连；国外走代理
- **不依赖 GitHub 下载规则集**：规则集预先下载到本地，彻底绕开 `raw.githubusercontent.com` 被墙
- **一键开关**：桌面双击 `启动VPN.bat` / `关闭VPN.bat`
- **节点池刷新**：一条命令重新抓取公开免费节点并筛选测速

## 快速开始

```bash
# 克隆到 WorkBuddy skills 目录
git clone https://github.com/kuangketongxue/vpn-manager ~/.workbuddy/skills/vpn-manager

# 刷新节点池（自动抓取 / 探测 / 测速 / 筛选）
python ~/.workbuddy/skills/vpn-manager/scripts/refresh_nodes.py
```

首次使用前需要准备好 `~/.workbuddy/vpn/` 目录下的配置与脚本（见下方「依赖」）。

## 目录结构

```
vpn-manager/
├── SKILL.md                      # Skill 主体说明（会被 WorkBuddy 自动加载）
├── references/
│   └── troubleshooting.md        # 排障手册（症状 → 根因 → 处理）
└── scripts/
    └── refresh_nodes.py          # 节点池刷新脚本
```

## 依赖

- **Windows 10/11**
- **Python 3.8+**
- **sing-box 内核**：来自 [Hiddify](https://github.com/hiddify/hiddify-app) 安装目录的 `HiddifyCore.exe`（路径 `C:\Program Files\Hiddify\HiddifyCore.exe`）
- **VPN 配置目录** `%USERPROFILE%\.workbuddy\vpn\`，需包含：
  - `config.json` — sing-box 配置（`refresh_nodes.py` 会自动更新节点部分）
  - `geosite-cn.srs` / `geoip-cn.srs` — 国内域名 / IP 规则集（本地文件）
  - `start-vpn.bat` / `stop-vpn.bat` — 开关脚本（纯 ASCII）
  - `run-hidden.vbs` — 独立进程启动器

## 原理

```
浏览器 / 应用
   │  系统代理 http://127.0.0.1:18096
   ▼
sing-box (HiddifyCore.exe srun)
   ├─ 国内域名 / IP ──→ direct（直连）
   └─ 其余 ──→ urltest（10s 探测，随机选延迟最低节点）
                 ├─ 37 个 VMess 公开免费节点
                 └─ 2 个 FreeSocks VLESS 节点
```

## 踩过的坑（都在 SKILL.md 里写了）

| 坑 | 现象 | 解法 |
|---|---|---|
| bat 文件 UTF-8 编码 | cmd 按 GBK 读成乱码，命令被拆断 | 纯 ASCII 无 BOM，不写中文注释 |
| `start /b` 启动代理 | 代理是 cmd 子进程，关窗口即被杀 | 用 `run-hidden.vbs` 独立进程 |
| 规则集远程下载 | 被墙导致分流失效、视频播不了 | 规则集必须本地 `.srs` 文件 |
| sing-box 1.13 语法 | 启动报 FATAL | 加两个 `ENABLE_DEPRECATED_*` 环境变量 |
| 假节点 | 延迟最低但代理不通 | TCP + 协议握手双测 + 名称过滤 |
| 系统代理开时代理挂 | 所有网站打不开 | 提供 `stop-vpn.bat` 一键恢复直连 |

## 更新日志

见 [CHANGELOG.md](CHANGELOG.md)

## License

MIT
