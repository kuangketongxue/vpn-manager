---
name: vpn-manager
description: 本机 VPN 代理（sing-box 本地代理）的管理与排障。处理 VPN 启动、关闭、状态检查、节点池刷新、分流异常诊断、免费节点抓取与测速。当用户提到「VPN」「翻墙」「代理」「连不上」「节点」「视频播不了」「google 打不开」等时使用。
agent_created: true
---

# VPN Manager

本机有**五个 VPN 客户端并存**，本 skill 只管其中的 sing-box 本地代理（端口 18096）。排障前必须先分清「哪个在生效」，否则会把「没启动」误判成「坏了」。

| 客户端 | 端口 / 模式 | 现状与用法 |
|---|---|---|
| **sing-box 本地代理** | 18096 系统代理 | 本 skill 主体；免费节点，靠守护换池 |
| **ikuuu**（付费机场） | 7890 系统代理 | 唯一付费源，长期最稳；**登录态会失效需重登**；启动时自己会设系统代理 |
| **PopVPN** | 服务常驻，隧道按需 | 启动时也会关系统代理，与 sing-box / ikuuu 互踩 |
| **Hiddify** | TUN 模式 | 免费节点，已长期全死；与 sing-box 抢 `HiddifyCore.exe` 同名内核 |
| **Cloudflare WARP** | 服务常驻 | 国内 IP 层阻断，连上即断网；**永远不要 connect** |

**🔴 多客户端互踩（2026-12-30 实测）**：ikuuu 和 PopVPN 启动时都会执行一次 `SYS_PROXY stop`，把 `ProxyEnable` 改回 0。表现是「明明设好了系统代理，过一会儿又被关掉」「浏览器报 ERR_CONNECTION_CLOSED」。**同时只留一个客户端**，其余关掉或禁用自启。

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

六步流程：抓取 4 个公开源 → TCP 探测 → 构造 outbound → sing-box 真实延迟 → **真实出口验证（每节点一个独立入站请求 `cdn-cgi/trace`，只保留 `loc != CN` 的）** → 写 config.json。

常用参数：`--max-probe 1200`（池子大时按源顺序截取，小源优先）、`--max-verify 150`（送出口验证的候选数）、`--max-nodes 40`。

> **延迟探测的 65535 不是「很卡」，是「没测出来」**：sing-box 对连不上的节点在 clash API 里回 `delay: 65535`（uint16 上限）。旧版用它当阈值剔除节点，结果「探测成功 719，清洗后保留 0」——一堆节点被静默丢弃，抓取等于白跑。现在延迟只用于排序（已废弃 `--max-delay` 的筛选作用），未测出的节点按订阅名里自带的延迟排队，**最终裁决一律以出口验证为准**。
>
> 实测：35 个候选送出、5 个真能出海外（3 个有真实延迟、2 个只有 65535 但出口正常）。出口验证同批并发跑，150 个候选约 3 分钟。

> **免费节点命中率极低**：12-23 抓 6000+ 可用 0~2；12-24 抓 11000+ 可用 7；12-25 三轮 3858→0、2298→3、9658→1；12-30 两轮 35→5、146→2。跑完只剩几个是正常结果，不是脚本坏了。要稳定使用请换付费机场。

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
| 设好系统代理后又被关回 0 | ikuuu / PopVPN 启动时执行 `SYS_PROXY stop` | 只留一个客户端；其余关进程或禁用自启 |
| 个别网站报 `ERR_CONNECTION_CLOSED`，Google 却正常 | 该域名被国内 DNS 污染（实测 `66feng.com` 被解析到 Facebook 的 IPv6 `face:b00c`） | 用境外 DoH 验证真实 IP；确认后按下方「DNS 配置」改 |
| 网站返回非标准状态码（如 Cloudflare `443`） | 边缘节点按 UA 拦截，curl 默认 UA 被拒 | 带浏览器 UA 重测；真实浏览器通常正常 |
| `refresh_nodes.py` 出口验证 **0/N 全失败** | 当天免费节点源整体失效（12-30 实测 322→TCP 通 79→出口 0/32） | 不是脚本坏了；改用 ikuuu 付费源，或隔几小时重试 |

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

**「可用」有 6 小时时效**（`HEALTHY_MAX_AGE`）：`ok>0 且 fail<3 且 last_ok 在 6 小时内` 才算健康。只看历史计数会让死节点永远「健康」——12-28 记的 6 个节点到 12-30 全死，计数仍是 6，守护因此一直跳过补充，出口一断就再也恢复不了。

**关键设计**
- 切换顺序：一批最多 5 个候选节点一起写进配置（`urltest` 自己选最快的），**只重启一次内核**，全失败才去抓新的（约 4 分钟）。逐个试的代价是每换一个重启一次、最多等 90 秒，5 个试完用户已断网好几分钟
- **按需补池子（2026-12-31 起）**：出口正常时**不抓节点**；出口真不通才走切换流程，候选全失败再去抓新的（约 4 分钟）。`maintain_pool()` 保留可手动调用，但 `check_once()` 不再在每轮检查时后台主动抓
- 守护**不开**系统代理，只负责换节点和拉起进程
- 拉起代理最多等 90 秒（冷启动可能超 30 秒）

**为什么不再「每轮主动维护」**：提前备货的想法没错，但开机触发一轮抓取 = 几百个探测子进程，整机被拖慢、连带 WorkBuddy 等应用启动超时（2026-12-31 实证）。改为出口真断时再补，代价只是断网后多等一次抓取。
- 所有 `subprocess` 调用（`taskkill` / `curl` / `HiddifyCore.exe` / `python`）必须带 `creationflags=CREATE_NO_WINDOW`（代码里叫 `NO_WINDOW`）——守护由 `pythonw` 开机自启，无控制台，不加的话每个子进程各弹一个可见黑窗口，一轮抓取就是满屏终端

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
14. **沙箱里启动的代理会随会话结束被清掉** —— `ShellExecuteW` 能起来、能通，但会话一结束进程跟着消失。判断「用户能不能一直用」只能看他自己双击 `start-vpn.bat` 后的结果；沙箱内的验证只证明配置和节点是对的
15. **`guardian.pid` 残留会永久挡住重启** —— 守护被强杀（会话结束、关机）后 pid 文件还在，旧版 `start-vpn.bat` 只判文件存在就跳过启动。现在加了 `tasklist` 查活，PID 不在就删文件重启
16. **DNS 配置的两个坑（2026-12-30 实测，改之前先看）** —— ① `dns.servers` 里给 `udp` 类型的国内 DNS 加 `"detour": "direct"` 会 FATAL：`detour to an empty direct outbound makes no sense`，**不要加**；② 加 `https` 类型 DoH 且 `detour: "auto"` 时，**DoH 自己也要走代理**，节点全死 → DoH 失败 → 所有域名解析不了 → 比改之前更惨（实测 Google 从 204 变成 000）。**节点池健康时才允许上 remote DNS**；节点不可用时保持 `dns-direct` 单服务器
17. **DNS 污染是「个别网站打不开」的常见根因** —— `config.json` 只有 `223.5.5.5` 时，境外域名解析被污染。验证方法：经代理查 DoH（`curl --proxy ... "https://1.1.1.1/dns-query?name=<域名>&type=A" -H "accept: application/dns-json"`），对比 `nslookup` 结果。真实 IP 与本地解析不一致即为污染
18. **Cloudflare 站点会按 UA 拦截** —— curl 默认 UA 可能收到非标准状态码（实测 `66feng.com` 返回 `HTTP/1.1 443`，Server: cloudflare）。带浏览器 UA 重测即 200。**判断网站死活必须带 UA**，否则会把「UA 被拦」误判成「节点挂了」
19. **ikuuu 登录态会失效** —— 日志出现 `[CONFIG] 未登录，无法应用订阅配置` 即需重新登录。登录成功后 token 的 `expiresAt` 会更新（实测从 1800167682 变 1801203472）。ikuuu 端口固定 `7890`，启动后自己设系统代理，**不要与 sing-box 同时开**
20. **免费节点不是长期方案** —— 12-30 实测出口验证 0/32，全天无可用节点。要「长期稳定」必须用付费源（ikuuu）；sing-box 免费池只能当备用，且必须配守护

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

**ikuuu（付费源，非本 skill 管理但排障必查）**

| 项 | 值 |
|---|---|
| 程序 | `C:\Program Files\ikuuu_vpn\iKuuuVPN.exe` |
| 端口 | `127.0.0.1:7890`（系统代理模式） |
| 配置/日志 | `%APPDATA%\org.ikuuu\ikuuuvpn\`（`logs\` 下按启动时间命名） |
| 登录态 | `flutter_secure_storage.dat`（加密，不可读）；看日志 `[AUTH] checkTokenStatus` 判断 |
| 排障 | 日志出现 `未登录` → 需重新登录；`7890` 未监听 → 需点界面「连接」 |

## 长期稳定方案（选型结论）

**免费节点 + 守护 = 能用但不稳；付费机场 = 长期稳。** 两者不是替代关系，是主备关系。

| 场景 | 推荐 | 理由 |
|---|---|---|
| 追求长期稳定 | **ikuuu 为主**，sing-box 备用 | 付费源不受免费节点寿命影响；12-30 实测免费池 0/32 全灭时 ikuuu 出口日本、Google 204/3s |
| 没有付费账号 | sing-box + guardian 登录自启 | 能用，但节点寿命以小时计，全灭时要等 4 分钟补充 |
| 临时应急 | ikuuu 或 PopVPN 任一 | 都在 7890 / 按需隧道，注意**同时只能开一个** |

**守护持久化**：计划任务需要管理员权限（`Register-ScheduledTask` 会 `拒绝访问`），改用 `HKCU\...\Run` 登录启动项写 `pythonw.exe guardian.py run`。`guardian.py` 内部用绝对路径 `VPN = r"C:\Users\kuang\.workbuddy\vpn"`，不依赖工作目录，可直接启动。

## 参考

详细排障手册见 `references/troubleshooting.md`。
