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

## 关键文件位置

| 路径 | 说明 |
|---|---|
| `%USERPROFILE%\.workbuddy\vpn\` | VPN 配置目录 |
| `%USERPROFILE%\.workbuddy\vpn\config.json` | sing-box 配置（节点数见文件本身） |
| `%USERPROFILE%\.workbuddy\vpn\vpn.log` | 运行日志（看节点失败原因） |
| `%USERPROFILE%\Desktop\启动VPN.bat` | 桌面启动入口 |
| `%USERPROFILE%\Desktop\关闭VPN.bat` | 桌面关闭入口 |
| `C:\Program Files\Hiddify\HiddifyCore.exe` | sing-box 内核 |

## 红线

- **永远不碰 Cloudflare WARP 的连接操作**（`warp-cli connect`、GUI 点连接）——会导致整机断网
- 不要在代理运行时随手删 `config.json` 或规则集文件
