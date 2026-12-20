---
name: vpn-manager
description: 本机 VPN 代理（sing-box 本地代理）的管理与排障。处理 VPN 启动、关闭、状态检查、节点池刷新、分流异常诊断、免费节点抓取与测速。当用户提到「VPN」「翻墙」「代理」「连不上」「节点」「视频播不了」「google 打不开」等时使用。
agent_created: true
---

# VPN Manager

基于 Hiddify 自带 sing-box 内核的本地代理管理工具。端口 `127.0.0.1:18096`，国内直连、国外走代理。

## 架构

- 配置目录：`%USERPROFILE%\.workbuddy\vpn\`
- 内核：`C:\Program Files\Hiddify\HiddifyCore.exe`
- 分流：国内域名白名单 + `geosite-cn` / `geoip-cn` 规则集 → 直连；其余 → `urltest` 自动优选（10s 探测，tolerance 50ms）
- 节点池：39 个（37 VMess 公开免费节点 + 2 FreeSocks VLESS）

## 日常操作

### 启动 / 关闭

用户双击桌面 `启动VPN.bat` / `关闭VPN.bat`（等价于 `~/.workbuddy/vpn/` 下的脚本）。

CLI 方式：
```bash
# 启动（必须带两个环境变量）
cd ~/.workbuddy/vpn && ENABLE_DEPRECATED_MISSING_DOMAIN_RESOLVER=true \
  ENABLE_DEPRECATED_LEGACY_DNS_ADDRESS_FILTER=true \
  "/c/Program Files/Hiddify/HiddifyCore.exe" srun -c config.json

# 停止
taskkill //PID <pid> //F
```

### 状态检查

```bash
netstat -ano | grep "18096" | grep LISTENING
curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" --proxy http://127.0.0.1:18096 https://www.bilibili.com
curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" --proxy http://127.0.0.1:18096 https://www.youtube.com/generate_204
```

### 刷新节点池

```bash
python scripts/refresh_nodes.py
```

抓取公开源 → TCP 探测 → sing-box 真实延迟测试 → 清洗假节点 → 更新 config.json → 重启代理。

## 症状 → 根因 → 处理

| 症状 | 根因 | 处理 |
|---|---|---|
| 所有网站打不开、浏览器报代理错误 | 代理挂了但系统代理还开着 | 双击 `启动VPN.bat` 重启；紧急时双击 `关闭VPN.bat` 恢复直连 |
| 国内正常、国外全超时 | 节点全挂或优选卡住 | `refresh_nodes.py` 刷新节点池 |
| B站/视频播不了 | 分流规则失效 | 检查 `geosite-cn.srs` / `geoip-cn.srs` 是否存在；检查 config.json 里 `rule_set` 路径 |
| 脚本报「不是内部或外部命令」 | bat 编码问题（UTF-8 中文被 GBK 误读） | 重写为纯 ASCII 无 BOM |
| 关掉 cmd 窗口后代理消失 | 用了 `start /b`（cmd 子进程） | 必须用 `run-hidden.vbs`（WScript.Shell.Run 独立进程） |
| 代理进程无故退出 | 免费节点波动或 core 异常 | 重启；长期方案是拉起 `watchdog.ps1` |

## 关键约束（踩过的坑）

1. **bat 必须纯 ASCII 无 BOM** —— cmd 按 GBK 解码，UTF-8 中文注释会变乱码，拆断 `srun` / `reg add`
2. **不能用 `start /b`** —— 代理是 cmd 子进程，关窗口即被杀；用 `run-hidden.vbs`
3. **规则集必须本地文件** —— `geosite-cn.srs` / `geoip-cn.srs` 从 raw.githubusercontent.com 下载会被墙
4. **sing-box 1.13 环境变量** —— 缺 `ENABLE_DEPRECATED_MISSING_DOMAIN_RESOLVER=true` 或 `ENABLE_DEPRECATED_LEGACY_DNS_ADDRESS_FILTER=true` 会 FATAL
5. **免费节点必须 TCP + 协议握手双测** —— 只看 TCP 会被假节点坑（如中国北京节点延迟最低但代理不通）
6. **WARP 红线** —— 永远不对本机 WARP 做连接操作，会导致整机断网（见 `MEMORY.md`）
7. **系统代理开启时代理挂掉 = 断网** —— 交付前必须告诉用户怎么一键恢复

## 文件清单

| 文件 | 作用 |
|---|---|
| `config.json` | sing-box 配置：39 节点 + urltest 优选 + 国内直连分流 + DNS |
| `geosite-cn.srs` | 国内域名规则集（本地，42KB） |
| `geoip-cn.srs` | 国内 IP 规则集（本地，73KB） |
| `start-vpn.bat` / `stop-vpn.bat` | 开关脚本（纯 ASCII） |
| `run-hidden.vbs` | 独立隐藏进程启动器 |
| `watchdog.ps1` | 守护：代理挂了自动重启，连续失败自动取消系统代理 |
| `README.md` | 完整使用说明 |

## 参考

详细排障手册见 `references/troubleshooting.md`。
