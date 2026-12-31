# 更新日志

本项目采用 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.1.11] - 2026-12-31

### 修复

- **开机满屏黑窗口（终端风暴）**：守护由 `pythonw` 无控制台自启，但 guardian 里的 `taskkill` / `refresh_nodes.py` 子进程、以及 refresh_nodes 里的 `curl` / `HiddifyCore.exe` 都没加 `CREATE_NO_WINDOW` → 开机池子不新鲜触发抓取时，每个子进程各弹一个可见控制台窗口，一轮几百个，标题显示 `HiddifyCore.exe` / `curl.exe`。全部调用已加 `creationflags=NO_WINDOW`
- **开机不再主动抓节点**：`check_once()` 改为出口正常直接返回，只有出口真不通才在切换失败后抓新节点。开机跑一轮抓取会把整机拖慢（连带 WorkBuddy 等应用启动超时）

### 背景

2026-12-31 13:24 开机 → 13:28 守护发现池子无「6 小时内健康」节点 → 触发 `refresh_nodes.py` → 满屏终端；同时 WorkBuddy 连续 8 次启动卡在 daemon spawn-to-ready 60s 超时。

## [1.1.10] - 2026-12-25

### 新增

- **主动维护节点池**：守护每轮检查时，若池子里「表现良好」（`ok>0 且 fail<3`）的节点少于 3 个，后台线程主动抓一轮补充，**不等节点全死**。抓取间隔至少 30 分钟，避免频繁抓被限流。
- **`refresh_nodes.py --pool-only`**：抓到的节点只写入 `pool.json`，不碰 `config.json`。守护模式下用，避免中断正在用的代理。

### 背景

免费节点寿命短是客观事实（实测上午 5/5 全通、下午 0/4）。等它死了再抓要 5 分钟，这期间没网。主动备货才能做到切换无痛。

## [1.1.9] - 2026-12-25

### 修复

- **守护多实例互相覆盖 PID 文件**：之前每次测试/恢复都会新起一个守护，没有单实例保护。多个实例同时跑，后启动的覆盖 `guardian.pid`，先启动的变成「无主进程」——`停止守护.bat` 读到的 PID 指向已死进程，停不掉。加单实例锁：启动时读 `guardian.pid`，用 `OpenProcess` + `GetExitCodeProcess` 判断旧 PID 是否还活着，活着就退出。

## [1.1.8] - 2026-12-25

### 修复

- **「节点池」一词歧义**：`README.md` / `SKILL.md` 原写「节点池数量以 config.json 为准」，但引入 `pool.json` 后这个词有两个含义。改为「当前生效看 `config.json`，候选池看 `pool.json`」，与 v1.1.2/v1.1.4 同一类「同一事实多处说法要一致」的问题。

## [1.1.7] - 2026-12-25

### 改动

- **守护并入两个入口**：`启动VPN.bat` 开代理后自动拉起守护，`关闭VPN.bat` 关代理后自动停守护。桌面只需两个图标（用户明确要求）。
- `start-vpn.bat` 加守护检查：`guardian.pid` 存在则跳过，避免重复启动；等待 5 秒再确认 PID 文件。
- `stop-vpn.bat` 加第 4 步：读 `guardian.pid` 停守护并删 pid 文件。

## [1.1.6] - 2026-12-25

### 新增

- **`guardian.py` 自动守护**：出口不通自动从节点池换节点（实测 20 秒）、进程掉了自动拉起（最多等 90 秒）、池子空了自动抓取补充。
- **节点池 `pool.json`**：记录每个节点的 `ok` / `fail` / `last_ok`，切换时失败多的自动排后面，池子越用越厚。
- **用户侧入口**：`启动守护.bat` / `停止守护.bat`（GBK 编码，中文提示），`guardian-run.vbs` 用 `WScript.Shell.Run` 隐藏启动 `pythonw`。
- `SKILL.md` 新增「自动守护」一节，说明用法、池子机制与设计取舍。

## [1.1.5] - 2026-12-25

### 新增

- 关键约束第 12 条：**判断节点死活必须 TCP + TLS + 真出口三层都测**。2026-12-25 实测 FreeSocks 两个节点：TCP 3/5、TLS 3/3、真出口 2/2 —— 三层结论完全不同。只测 TCP 会误判（本轮连判错两次）。
- 关键约束第 13 条：`subprocess` 调 `taskkill` 不要捕获输出（GBK 编码会抛 `UnicodeDecodeError`）。

## [1.1.4] - 2026-12-25

### 修复

- **文件清单又写死节点数**：`SKILL.md` 里写「当前 3 节点」，实际当天已变成 1 个。改为「节点数见文件本身」，与 v1.1.2 同一类问题，这次一并堵住。
- **补 12-25 第三轮命中率**：9658 抓 / 1 可用。当天三轮合计 3858→0、2298→3、9658→1。

### 新增

- 关键约束第 11 条：**沙箱内启动代理只能用 `ShellExecuteW`**。`cscript run-hidden.vbs` 被沙箱判 LOLBin 拦截；`subprocess.Popen` 加 `DETACHED_PROCESS` 会让进程卡在 2MB 内存、端口永不监听、日志不写。正解是 `ctypes.windll.shell32.ShellExecuteW(...)`，2 秒端口即监听。

## [1.1.3] - 2026-12-25

### 修复

- **补 12-25 命中率实测**：抓 3858 可用 0、抓 2298 可用 3（命中率 0.13%）。免费节点池连续三天处于「抓一堆、可用个位数」状态，进一步印证需转付费机场。

## [1.1.2] - 2026-12-24

### 修复

- **文档写死节点数导致天天过期**：`SKILL.md` / `README.md` 原写「当前 2 个」，节点每天变，改一次过期一次。改为「数量以 `config.json` 为准」，不再写死。
- **补充真实命中率数据**：12-23 抓 6000+ 出口可用 0~2；12-24 抓 11000+ 出口可用 7。
- **症状表补全**：「代理进程无故退出」明确 `watchdog.ps1` **默认没在运行**，需要时设开机自启——这是「又连不上」反复出现的结构性原因。

## [1.1.1] - 2026-12-23

### 修复

- **`refresh_nodes.py` 抓不到节点**：`urllib` 在 Windows 上抓 gh-proxy 频繁超时，改用 `curl` 子进程 + 失败重试一次。
- **节点名 URL 编码未解码**：`vless://` 链接的 `#fragment` 是百分号编码，导致中文名/国旗 emoji 无法被过滤规则命中。加 `unquote`。
- **假节点漏过**：只看延迟会被「返回 204 但不真代理」的节点骗过。新增第 5 步**真实出口验证** —— 每个节点单独一个入站，请求 `cdn-cgi/trace`，只保留 `loc != CN` 的。
- **健康检查探针**：`www.gstatic.com` 被阿里 DNS 解析到广东联通 IP，走直连永远 204。改用 `cp.cloudflare.com/generate_204`。
- **`dokng.com` 节点被误杀**：实测该源有真能出口美国的节点，从 `BAD_NAME_RE` 移除。
- **池子过大时内存/时间爆掉**：新增 `--max-probe`，按源顺序截取（小源优先，保证覆盖）。
- **延迟阈值过严**：默认 `max-delay` 500ms → 1500ms，`max-nodes` 60 → 40。

### 新增

- `verify_exit()`：批量出口验证（每批 10 个节点、各自独立入站、并发 curl）。

### 已知限制（实测）

- **免费节点命中率极低**：2026-12-23 抓 6000+ 节点、TCP 通 500~900、真实出口在海外的只有 0~2 个。跑完只有 1~2 个节点属正常。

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

[1.1.10]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.10
[1.1.9]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.9
[1.1.8]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.8
[1.1.7]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.7
[1.1.6]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.6
[1.1.5]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.5
[1.1.4]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.4
[1.1.3]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.3
[1.1.2]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.2
[1.1.1]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.1
[1.1.0]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.1.0
[1.0.0]: https://github.com/kuangketongxue/vpn-manager/releases/tag/v1.0.0
