# 更新日志

本项目采用 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.1.0] - 2026-12-23

### 修复

- **启动脚本误报 `proxy failed to start`**：旧脚本只等 9 秒查端口，冷启动（137MB 核心 + 两个规则集）常超时，且失败时提前退出导致**系统代理没被打开**。改为最多轮询 60 秒，新增真实连通性验证；验证失败自动回滚 `ProxyEnable=0`。退出码 `0` 成功 / `1` 端口没起 / `2` 节点全死。
- **验证命令假阳性**：`www.gstatic.com/generate_204` 被阿里 DNS 解析到广东联通 IP（58.254.137.226），命中 `geoip-cn` 走直连，**节点全死也永远返回 204**。改用 `cp.cloudflare.com/cdn-cgi/trace` 并加 `--fail`（HTTP 502 也会让 curl 退出码为 0）。
- **文档过期**：节点池说明从「39 个」更正为实际 3 个（1 VMess + 2 VLESS）。
- **`config.json` 去重**：`route.rules` 里 `rule_set: [geosite-cn, geoip-cn] → direct` 重复两段，删掉一段。

### 新增

- `SKILL.md` 症状表新增 2 条：脚本报 `failed to start` 但进程在跑、端口在监听但 curl 返回 502
- 关键约束新增 3 条：gstatic 不能做验证探针、端口在监听 ≠ 节点可用、改完 `config.json` 必须重启进程

## [1.0.0] - 2026-12-20

### 新增

- **VPN Manager skill 首发**：基于 sing-box 内核的本地代理管理与排障
- `scripts/refresh_nodes.py`：节点池刷新脚本
  - 抓取公开免费节点源（passionsu/free-nodes、clashfree.cc 等）
  - TCP 并发探测（3 秒超时）
  - sing-box 真实延迟测试（分批 30 个，Clash API 读取延迟）
  - 过滤假节点 / 广告节点（名称含国家关键词、广告词）
  - 保留现有 FreeSocks VLESS 节点
  - 自动更新 `config.json` 的 outbounds 并保留分流规则
- `references/troubleshooting.md`：排障手册，覆盖 7 类典型症状
  - 所有网站打不开（代理挂了但系统代理还开着）
  - 国内正常、国外超时（节点全失效）
  - B站 / 视频播不了（分流失效）
  - 脚本报「不是内部或外部命令」（bat 编码乱码）
  - 关窗口代理消失（`start /b` 子进程被杀）
  - sing-box 语法 FATAL（缺环境变量）
  - 假节点（延迟最低但握手失败）
- `SKILL.md`：Skill 主体说明，含架构、日常操作、症状对照表、6 条关键约束

### 背景

解决 Windows + 国内网络环境下 Hiddify 原生方案不可用的问题：

1. **分流规则集下载被墙**：`geosite-cn` / `geoip-cn` 从 `raw.githubusercontent.com` 下载失败，分流失效 → B站流量被塞进连不上的代理节点 → 视频播不了
2. **免费节点不稳定**：iKuuu 日本免费节点 TCP 通但 VMess 握手失败；FreeSocks CDN 节点时通时断

### 设计决策

- **`urltest` 自动优选**：10 秒探测间隔、50ms 切换灵敏度（比默认 30 秒快 3 倍）
- **节点池分层**：37 个 VMess（公开源）+ 2 个 FreeSocks（高质量、低稳定），自动优选会优先选可用的 FreeSocks
- **国内域名白名单 + DNS 分流**：修复 B站/QQ 域名被远程 DNS 解析成国外 IP 导致误走代理的问题
- **独立进程启动**：用 `run-hidden.vbs`（`WScript.Shell.Run`）替代 `start /b`，避免关窗口杀代理

### 已知限制

- **免费节点客观不稳定**：节点池全部失效时无法自动恢复，需手动 `refresh_nodes.py`
- **`refresh_nodes.py` 依赖 `HiddifyCore.exe` 路径**：硬编码 `C:\Program Files\Hiddify\HiddifyCore.exe`，其他安装位置需改脚本头部 `EXE` 变量
- **Windows only**：脚本为 Windows 设计（bat / vbs / 注册表系统代理）

[1.1.0]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.0
[1.0.0]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.0.0
