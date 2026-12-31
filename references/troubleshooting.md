# VPN Manager 排障手册

## 快速诊断（按顺序）

```bash
# 1. 代理端口是否监听
netstat -ano | grep "18096" | grep LISTENING

# 2. 通过代理访问国内（应该 <1s，直连）
curl -s -o /dev/null -w "baidu: %{http_code} %{time_total}s\n" --proxy http://127.0.0.1:18096 https://www.baidu.com

# 3. 通过代理访问国外（应该 <3s，走代理）
#    必须带 --fail：HTTP 502 也会让 curl 退出码为 0，不加会误判成「通」
curl --fail -s -o /dev/null -w "cloudflare: %{http_code} %{time_total}s\n" --proxy http://127.0.0.1:18096 http://cp.cloudflare.com/cdn-cgi/trace

# 4. 出口 IP（应该显示境外）
curl -s --proxy http://127.0.0.1:18096 https://myip.ipip.net
```

> **不要用 `www.gstatic.com/generate_204` 做验证**：它被阿里 DNS（223.5.5.5）解析到 58.254.137.226（广东联通），命中 `geoip-cn` 走直连，**节点全死也永远返回 204**，会给出「代理正常」的假结论。

## 症状对照表

### 1. 所有网站打不开（包括百度）

**根因**：代理进程挂了，但系统代理还开着（`ProxyEnable=1`），浏览器请求 127.0.0.1:18096 没人接。

**处理**：
- 紧急恢复：双击桌面 `关闭VPN.bat`（关系统代理，直连恢复）
- 修复：双击 `启动VPN.bat` 重启代理

**为什么代理会挂**：免费节点全部超时导致 core 异常退出，或 HiddifyCore 被误杀。

### 2. 国内正常、国外全超时

**根因**：节点池全部失效，或者 urltest 选到了坏节点。

**处理**：
```bash
python ~/.workbuddy/skills/vpn-manager/scripts/refresh_nodes.py
```
刷新完重启代理（停旧进程 + 双击 start-vpn.bat）。

### 3. B站/视频播不了

**根因**：分流规则失效——国内流量被塞进代理。

**处理**：
- 检查 `geosite-cn.srs`、`geoip-cn.srs` 是否存在（`~/.workbuddy/vpn/` 下）
- 检查 `config.json` 里 `route.rule_set` 的 `path` 是否正确（相对 config.json 所在目录）
- 检查 `route.rules` 里国内域名白名单是否在

### 4. 脚本报「不是内部或外部命令」+ 乱码

**根因**：bat 文件是 UTF-8 编码，cmd 按 GBK 解码，中文注释变乱码把命令拆断。

**处理**：重写为纯 ASCII（无 BOM），不写中文注释。

### 5. 双击脚本后显示启动成功，但关掉窗口代理就没了

**根因**：脚本用了 `start /b` —— 代理是 cmd 的子进程，cmd 窗口关闭时被一起终止。

**处理**：改用 `run-hidden.vbs`（`WScript.Shell.Run` 启动独立隐藏进程）。

### 6. 启动报 `missing route.default_domain_resolver` / `Legacy Address Filter Fields`

**根因**：sing-box 1.13+ 对旧 DNS 配置语法的兼容检查。

**处理**：启动时加环境变量：
```
ENABLE_DEPRECATED_MISSING_DOMAIN_RESOLVER=true
ENABLE_DEPRECATED_LEGACY_DNS_ADDRESS_FILTER=true
```
（`start-vpn.bat` 和 `run-hidden.vbs` 里已经设好）

### 7. 节点延迟最低但代理不通

**根因**：假节点 / 广告节点（如中国北京的节点），TCP 通但协议握手失败。

**处理**：`refresh_nodes.py` 已经做了名称过滤（排除 🇨🇳/香港/台湾/广告关键词）+ 真实延迟探测双保险。

### 8. 启动脚本报 `proxy failed to start`，但代理进程其实在跑

**根因**：旧版 `start-vpn.bat` 只等 9 秒（`ping -n 9`）就查端口。冷启动要加载 137MB 的 `hiddify-core.dll` 加两个 `.srs` 规则集，经常超过 9 秒 → 误报失败 → 提前 `exit /b 1` → **系统代理根本没被打开**。

**判据（两条同时成立）**：
- `netstat -ano | grep 18096` 能看到 `LISTENING`（进程活着）
- 系统代理 `ProxyEnable` 为 `0`（脚本走了 error 分支，没执行开代理那一步）

**处理**：用新版 `start-vpn.bat`（最多轮询 60 秒 + 真实连通性验证）。退出码 `0` 成功并已开系统代理、`1` 端口没起来、`2` 端口在听但节点全死（已自动关闭系统代理）。

### 9. 设好系统代理后又被关回 0（多客户端互踩）

**根因**：ikuuu 和 PopVPN 启动时都会执行一次 `SYS_PROXY stop`，把 `ProxyEnable` 改回 0。日志里能看到 `[SYS_PROXY] stop before ... write=operation=start` 这种自相矛盾的记录。

**判据**：`ProxyEnable` 反复在 1 和 0 之间跳；关掉某个客户端后就不跳了。

**处理**：**同时只留一个客户端**。关掉其余进程，或禁用其开机自启（`HKCU\...\Run` 和 `Get-Service` 的 `StartType`）。

### 10. 个别网站报 `ERR_CONNECTION_CLOSED`，Google 却正常

**根因**：该域名被国内 DNS 污染。实测 `66feng.com` 用 `223.5.5.5` 解析到 `168.143.171.189` + Facebook 的 IPv6 `2a03:2880:...face:b00c`，真实 IP 是 Cloudflare 的 `104.21.45.2` / `172.67.207.8`。

**判据**：经代理查 DoH 与本地 `nslookup` 结果不一致。

```bash
curl -s --proxy http://127.0.0.1:18096 "https://1.1.1.1/dns-query?name=66feng.com&type=A" -H "accept: application/dns-json"
```

**处理**：见 SKILL.md 关键约束 16 —— 节点池健康时才加 `https` DoH，且**不要**给 `udp` 国内 DNS 加 `detour: "direct"`。

### 11. 改 DNS 后全站崩（比改之前更惨）

**根因**：加了 `"type":"https","tag":"dns-remote","detour":"auto"` 后，DoH 自己也要走代理。节点全死 → DoH 失败 → 所有域名解析不了 → Google 从 204 变 000。

**另一坑**：`udp` 国内 DNS 加 `"detour": "direct"` 直接 FATAL：`detour to an empty direct outbound makes no sense`。

**处理**：节点不可用时保持 `dns-direct` 单服务器；节点健康后再上 remote DNS。

### 12. `refresh_nodes.py` 出口验证 0/N 全失败

**根因**：当天免费节点源整体失效。12-30 实测：322 个节点 → TCP 通 79 → 出口验证 **0/32**。

**处理**：不是脚本坏了。改用 ikuuu 付费源，或隔几小时重试。**不要**反复重跑（每次 5 分钟且大概率还是 0）。

### 13. 网站返回非标准状态码（如 Cloudflare `443`）

**根因**：边缘节点按 UA 拦截。curl 默认 UA 被拒，返回 `HTTP/1.1 443 <none>` + `Server: cloudflare`。

**处理**：带浏览器 UA 重测（实测即 200）。**判断网站死活必须带 UA**，否则会把「UA 被拦」误判成「节点挂了」。

### 14. 开机满屏黑窗口（标题是 HiddifyCore.exe / curl.exe）

**根因**：`guardian.py` 由 `pythonw` 开机自启（无控制台），它调用的 `taskkill`、`refresh_nodes.py`，以及 refresh_nodes 里的 `curl` / `HiddifyCore.exe` 都没加 `CREATE_NO_WINDOW` → 每个子进程各弹一个可见控制台窗口；开机池子不新鲜触发抓取时一轮几百个。顺带把整机拖慢，WorkBuddy 这类 Electron 应用会启动超时。

**处理**：相关 `subprocess.run/Popen` 全部带 `creationflags=NO_WINDOW`；且 `check_once()` 改为出口正常不抓节点，只有出口不通才补池（v1.1.11）。"开机弹出终端"先查 pythonw 自启脚本里有没有漏加 `CREATE_NO_WINDOW` 的控制台子进程。

## 关键文件位置

| 路径 | 说明 |
|---|---|
| `%USERPROFILE%\.workbuddy\vpn\` | VPN 配置目录 |
| `%USERPROFILE%\.workbuddy\vpn\config.json` | sing-box 配置（节点数见文件本身） |
| `%USERPROFILE%\.workbuddy\vpn\vpn.log` | 运行日志（看节点失败原因） |
| `%USERPROFILE%\Desktop\启动VPN.bat` | 桌面启动入口 |
| `%USERPROFILE%\Desktop\关闭VPN.bat` | 桌面关闭入口 |
| `C:\Program Files\Hiddify\HiddifyCore.exe` | sing-box 内核 |
| `C:\Program Files\ikuuu_vpn\iKuuuVPN.exe` | ikuuu 付费客户端（端口 7890） |
| `%APPDATA%\org.ikuuu\ikuuuvpn\logs\` | ikuuu 日志（按启动时间命名） |
| `%APPDATA%\Roaming\Hiddify\hiddify\app.log` | Hiddify 日志（免费节点，已长期全死） |

## 红线

- **永远不碰 Cloudflare WARP 的连接操作**（`warp-cli connect`、GUI 点连接）——会导致整机断网
- 不要在代理运行时随手删 `config.json` 或规则集文件
