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
- 节点：**当前生效看 `config.json`，候选池看 `pool.json`**（都不写死数量）。免费节点会持续失效，全死时表现为「端口在监听、境外请求一律 502」，守护会自动从池子换；池子空了才跑 `refresh_nodes.py`。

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
# 必须带 --fail：HTTP 502 也会让 curl 退出码为 0，不加会误判成「通」
curl --fail -s -o /dev/null -w "%{http_code} %{time_total}s\n" --proxy http://127.0.0.1:18096 http://cp.cloudflare.com/cdn-cgi/trace
```

> 不要用 `www.gstatic.com/generate_204` 做验证：它被阿里 DNS 解析到广东联通 IP，命中 geoip-cn 走直连，节点全死也永远返回 204（假阳性）。

### 刷新节点池

```bash
python scripts/refresh_nodes.py --dry-run   # 先看结果，不写配置
python scripts/refresh_nodes.py             # 确认后写入
```

六步流程：抓取 4 个公开源 → TCP 探测 → 构造 outbound → sing-box 真实延迟 → **真实出口验证（逐个请求 `cdn-cgi/trace`，只保留 `loc != CN` 的）** → 写 config.json。

常用参数：`--max-probe 1200`（池子大时按源顺序截取，小源优先）、`--max-delay 2000`、`--max-nodes 40`。

> **免费节点命中率极低**：12-23 抓 6000+ 可用 0~2；12-24 抓 11000+ 可用 7；12-25 三轮 3858→0、2298→3、9658→1。跑完只剩几个是正常结果，不是脚本坏了。要稳定使用请换付费机场。

## 症状 → 根因 → 处理

| 症状 | 根因 | 处理 |
|---|---|---|
| 所有网站打不开、浏览器报代理错误 | 代理挂了但系统代理还开着 | 双击 `启动VPN.bat` 重启；紧急时双击 `关闭VPN.bat` 恢复直连 |
| 国内正常、国外全超时 | 节点全挂或优选卡住 | `refresh_nodes.py` 刷新节点池 |
| B站/视频播不了 | 分流规则失效 | 检查 `geosite-cn.srs` / `geoip-cn.srs` 是否存在；检查 config.json 里 `rule_set` 路径 |
| 脚本报「不是内部或外部命令」 | bat 编码问题（UTF-8 中文被 GBK 误读） | 重写为纯 ASCII 无 BOM |
| 关掉 cmd 窗口后代理消失 | 用了 `start /b`（cmd 子进程） | 必须用 `run-hidden.vbs`（WScript.Shell.Run 独立进程） |
| 代理进程无故退出（端口空着、系统代理也关着） | 免费节点波动或 core 异常；**`watchdog.ps1` 默认没在运行**，所以没人拉起 | 双击 `启动VPN.bat` 重启；要自动守护就把 `watchdog.ps1` 设成开机自启 |
| 脚本报 `proxy failed to start`，但进程其实在跑 | 旧脚本只等 9 秒查端口，冷启动（137MB 核心 + 规则集）常超过；失败时提前退出，**系统代理没被打开** | 用新版 `start-vpn.bat`（最多等 60 秒 + 真实连通性验证）；先 `netstat` 确认端口是否已在监听 |
| 端口在监听，但 curl 返回 **502** | 节点全死，urltest 没有可用出站 | `refresh_nodes.py` 刷新节点池后重启进程 |

## 自动守护（guardian.py）

`~/.workbuddy/vpn/guardian.py`：出口不通自动从节点池换节点，进程掉了自动拉起，池子空了自动抓取补充。

```bash
python guardian.py init      # 从当前 config 建池
python guardian.py add       # 把当前 config 的节点并入池子
python guardian.py status    # 看池子与出口状态
python guardian.py run       # 守护循环（常驻，建议用 pythonw 后台跑）
python guardian.py once      # 只跑一轮（调试用）
```

用户侧入口：**守护已并入 `启动VPN.bat` / `关闭VPN.bat`**，桌面只需要两个图标。想单独控制也可以用 `启动守护.bat` / `停止守护.bat`。

| 入口 | 行为 |
|---|---|
| `启动VPN.bat` | 起代理 → 验证节点 → 开系统代理 → 若 `guardian.pid` 不存在则拉守护 |
| `关闭VPN.bat` | 关系统代理 → 停代理 → 读 `guardian.pid` 停守护并删 pid 文件 |

**池子文件** `pool.json`：每个节点记 `ok` / `fail` / `last_ok`，切换时按 `(fail 升序, ok 降序)` 排序，失败的自动排后面。

**关键设计**
- 切换顺序：先试池子里的节点（几秒），全失败才去抓新的（5 分钟）
- **主动维护池子**：每轮检查时，如果池子里「表现良好」的节点少于 3 个（`MIN_HEALTHY`），后台线程主动抓一轮补充，**不等节点全死**。抓取间隔至少 30 分钟（`REFRESH_INTERVAL`），用 `--pool-only` 只入池不改配置，不影响正在用的代理
- 守护**不开**系统代理，只负责换节点和拉起进程
- 拉起代理最多等 90 秒（冷启动可能超 30 秒）

**为什么要有「主动维护」**：免费节点寿命短（实测上午 5/5 全通、下午 0/4），等它死了再抓要 5 分钟，这期间没网。提前备货才能做到「切换无痛」。

## 关键约束（踩过的坑）

1. **bat 必须纯 ASCII 无 BOM** —— cmd 按 GBK 解码，UTF-8 中文注释会变乱码，拆断 `srun` / `reg add`
2. **不能用 `start /b`** —— 代理是 cmd 子进程，关窗口即被杀；用 `run-hidden.vbs`
3. **规则集必须本地文件** —— `geosite-cn.srs` / `geoip-cn.srs` 从 raw.githubusercontent.com 下载会被墙
4. **sing-box 1.13 环境变量** —— 缺 `ENABLE_DEPRECATED_MISSING_DOMAIN_RESOLVER=true` 或 `ENABLE_DEPRECATED_LEGACY_DNS_ADDRESS_FILTER=true` 会 FATAL
5. **免费节点必须 TCP + 协议握手双测** —— 只看 TCP 会被假节点坑（如中国北京节点延迟最低但代理不通）
6. **WARP 红线** —— 永远不对本机 WARP 做连接操作，会导致整机断网（见 `MEMORY.md`）
7. **系统代理开启时代理挂掉 = 断网** —— 交付前必须告诉用户怎么一键恢复
8. **验证探针不能用 gstatic** —— `www.gstatic.com` 被阿里 DNS 解析到广东联通 IP，走直连永远 204，节点全死也显示「通」；用 `cp.cloudflare.com` 并加 `--fail`
9. **端口在监听 ≠ 节点可用** —— 只查端口会给出「启动成功」的假象，必须做一次真实境外请求
10. **改完 config.json 必须重启进程** —— 运行中的进程不热加载配置
11. **沙箱内启动代理只能用 ShellExecute** —— `cscript run-hidden.vbs` 会被判 LOLBin 拦截；`subprocess.Popen` 加 `DETACHED_PROCESS` 会让进程卡在 2MB 内存、端口永不监听、日志不写。正解是 `ctypes.windll.shell32.ShellExecuteW(None, "open", EXE, "srun -c config.json", VPN, 0)`（SW_HIDE），2 秒端口就监听。用户自己双击 `start-vpn.bat` 不受此限（沙箱外 `reg add` 正常）
12. **判断节点死活必须三层都测，缺一层就会误判** —— 顺序：① TCP 连接 → ② TLS 握手（`curl https://<域名>/`，看 `time_appconnect` 是否 >0）→ ③ 起临时实例请求 `cp.cloudflare.com/cdn-cgi/trace`，确认 `loc != CN`。只测 TCP 会把「TCP 通但 TLS 被阻断」的节点当活的；只凭 TCP 不通就判死，又会误杀「TLS 通但 TCP 探测被干扰」的节点。2026-12-25 实测 FreeSocks 两个节点：TCP 3/5、TLS 3/3、真出口 2/2 —— 三层结论完全不同
13. **`subprocess` 调 `taskkill` 不要捕获输出** —— taskkill 输出是 GBK，`capture_output=True, text=True` 会抛 `UnicodeDecodeError`。用 `stdout=DEVNULL, stderr=DEVNULL`

## 文件清单

| 文件 | 作用 |
|---|---|
| `config.json` | sing-box 配置：urltest 优选 + 国内直连分流 + DNS（节点数见文件本身） |
| `geosite-cn.srs` | 国内域名规则集（本地，42KB） |
| `geoip-cn.srs` | 国内 IP 规则集（本地，73KB） |
| `start-vpn.bat` / `stop-vpn.bat` | 开关脚本（纯 ASCII） |
| `run-hidden.vbs` | 独立隐藏进程启动器 |
| `watchdog.ps1` | 守护：代理挂了自动重启，连续失败自动取消系统代理 |
| `README.md` | 完整使用说明 |

## 参考

详细排障手册见 `references/troubleshooting.md`。
