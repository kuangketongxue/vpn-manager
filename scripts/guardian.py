#!/usr/bin/env python3
"""VPN 守护：出口不通时自动从节点池切换；池子空了自动抓取补充。

用法:
    python guardian.py init     从当前 config.json 初始化节点池
    python guardian.py status   查看池子与运行状态
    python guardian.py add      把当前 config.json 里的节点并入池子
    python guardian.py run      守护循环（常驻）
    python guardian.py once     只跑一轮检查（调试用）
"""
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import winreg
from datetime import datetime

# 本脚本由 pythonw.exe 开机自启（无控制台）。从这里再拉起任何控制台程序（taskkill、
# refresh_nodes 里的 curl / HiddifyCore.exe），不显式给 CREATE_NO_WINDOW 就会各自
# 新开一个可见黑窗口——开机时满屏终端就是这么来的（2026-12-31 实证）。
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VPN = r"C:\Users\kuang\.workbuddy\vpn"
CFG = os.path.join(VPN, "config.json")
POOL = os.path.join(VPN, "pool.json")
LOG = os.path.join(VPN, "guardian.log")
EXE = r"C:\Program Files\Hiddify\HiddifyCore.exe"
PORT = 18096
PROBE_URL = "http://cp.cloudflare.com/cdn-cgi/trace"
# 节点健康探测：必须用国内直连不通的域名，否则 Cloudflare 中转节点会假阳性
HEALTH_URL = "http://connectivitycheck.android.com/generate_204"
REFRESH = r"C:\Users\kuang\.workbuddy\skills\vpn-manager\scripts\refresh_nodes.py"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
CHECK_INTERVAL = 180          # 秒，检查间隔
MAX_CANDIDATES = 5            # 每次切换最多试几个
REFRESH_COOLDOWN = 900        # 秒，抓取冷却（避免频繁抓）
MIN_HEALTHY = 3               # 池子里至少保持几个「表现良好」的节点
HEALTHY_MAX_AGE = 6 * 3600    # 秒，last_ok 超过这个时间就不算「可用」
REFRESH_INTERVAL = 1800       # 秒，主动补充的最小间隔（30 分钟）
_LAST_REFRESH = 0.0
_refresh_busy = False


def log(msg):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def listening():
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", PORT)) == 0
    finally:
        s.close()


def probe(timeout=20):
    """返回 (ip, loc)；失败返回 ("", err)。"""
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler(
            {"http": f"http://127.0.0.1:{PORT}"}))
        with op.open(PROBE_URL, timeout=timeout) as r:
            body = r.read().decode("utf-8", "ignore")
        ip = loc = ""
        for line in body.splitlines():
            if line.startswith("ip="):
                ip = line[3:]
            elif line.startswith("loc="):
                loc = line[4:]
        if ip and loc and loc.upper() != "CN":
            return ip, loc
        return "", f"bad loc={loc}"
    except Exception as e:
        return "", type(e).__name__


def set_system_proxy(on):
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 1 if on else 0)
    if on:
        winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, f"http://127.0.0.1:{PORT}")
    winreg.CloseKey(k)


def load_pool():
    if not os.path.exists(POOL):
        return {"version": 1, "nodes": []}
    try:
        return json.load(open(POOL, encoding="utf-8"))
    except Exception:
        return {"version": 1, "nodes": []}


def save_pool(pool):
    pool["updated"] = datetime.now().isoformat(timespec="seconds")
    tmp = POOL + ".tmp"
    json.dump(pool, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, POOL)


def node_key(o):
    return f"{o.get('type')}:{o.get('server')}:{o.get('server_port')}"


def read_config_nodes():
    cfg = json.load(open(CFG, encoding="utf-8"))
    return [o for o in cfg["outbounds"] if o["tag"] not in ("auto", "direct")]


def apply_nodes(nodes):
    """把节点列表写进 config.json，保留 route/dns 等其余部分。"""
    cfg = json.load(open(CFG, encoding="utf-8"))
    out = []
    for i, o in enumerate(nodes):
        oo = dict(o)
        oo["tag"] = f"n{i}"
        out.append(oo)
    cfg["outbounds"] = [
        {
            "type": "urltest",
            "tag": "auto",
            "outbounds": [o["tag"] for o in out],
            "url": HEALTH_URL,
            "interval": "30s",
            "tolerance": 200,
        },
        *out,
        {"type": "direct", "tag": "direct"},
    ]
    tmp = CFG + ".tmp"
    json.dump(cfg, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, CFG)


def restart_proxy():
    subprocess.run(["taskkill", "/F", "/IM", "HiddifyCore.exe"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=NO_WINDOW)
    time.sleep(2)
    os.environ["ENABLE_DEPRECATED_MISSING_DOMAIN_RESOLVER"] = "true"
    os.environ["ENABLE_DEPRECATED_LEGACY_DNS_ADDRESS_FILTER"] = "true"
    ctypes.windll.shell32.ShellExecuteW(None, "open", EXE, "srun -c config.json", VPN, 0)
    for _ in range(90):          # 最多等 90 秒：冷启动有时要 30 秒以上
        time.sleep(1)
        if listening():
            time.sleep(3)
            return True
    return False


def switch_batch(batch):
    """把几个候选节点一起写进配置（urltest 自动选最快的），只重启一次。

    逐个节点试的代价太大：每换一个都要重启内核（最多等 90 秒），5 个试完用户已经断网好几分钟。
    """
    log(f"  试切 {len(batch)} 个节点: " + ", ".join(c["key"] for c in batch))
    apply_nodes([c["outbound"] for c in batch])
    if not restart_proxy():
        log("  重启后端口没起来")
        return False
    ip, loc = probe()
    if ip:
        log(f"  切换成功，出口 {ip} {loc}")
        return True
    log(f"  切换失败（{loc}）")
    return False


def mark_used(nodes, ok):
    """记一次结果：成功记 last_ok / ok，失败累加 fail。"""
    now = datetime.now().isoformat(timespec="seconds")
    for n in nodes:
        if ok:
            n["last_ok"] = now
            n["ok"] += 1
            n["fail"] = 0
        else:
            n["fail"] += 1


def add_to_pool(outbounds, source="manual"):
    pool = load_pool()
    existing = {n["key"] for n in pool["nodes"]}
    added = 0
    now = datetime.now().isoformat(timespec="seconds")
    for o in outbounds:
        k = node_key(o)
        if k in existing:
            continue
        pool["nodes"].append({
            "key": k,
            "outbound": o,
            "source": source,
            "added_at": now,
            "last_ok": "",
            "ok": 0,
            "fail": 0,
        })
        added += 1
    save_pool(pool)
    return added


def cmd_init():
    nodes = read_config_nodes()
    pool = {"version": 1, "nodes": []}
    now = datetime.now().isoformat(timespec="seconds")
    for o in nodes:
        pool["nodes"].append({
            "key": node_key(o), "outbound": o, "source": "init",
            "added_at": now, "last_ok": now, "ok": 1, "fail": 0,
        })
    save_pool(pool)
    log(f"节点池已初始化，{len(pool['nodes'])} 个节点")


def cmd_add():
    nodes = read_config_nodes()
    n = add_to_pool(nodes)
    log(f"并入 {n} 个新节点，池子现有 {len(load_pool()['nodes'])} 个")


def cmd_status():
    pool = load_pool()
    ip, loc = probe() if listening() else ("", "代理未运行")
    print(f"代理: {'运行中' if listening() else '未运行'}")
    print(f"出口: {ip or '-'} {loc or ''}")
    print(f"节点池: {len(pool['nodes'])} 个")
    for n in sorted(pool["nodes"], key=rank):
        print(f"  {n['key'][:52]:54s} ok={n['ok']:<3} fail={n['fail']:<3} last={n['last_ok'] or '-'}")


def do_refresh(pool_only=False):
    """跑抓取脚本补充节点池。pool_only=True 时不碰当前配置。"""
    args = [sys.executable, REFRESH, "--max-probe", "2500", "--max-delay", "3000"]
    if pool_only:
        args.append("--pool-only")
    else:
        args += ["--max-nodes", "30"]
    log("抓取节点中（约 5 分钟）...")
    try:
        r = subprocess.run(args, cwd=os.path.dirname(REFRESH),
                           capture_output=True, text=True, timeout=900,
                           encoding="utf-8", errors="ignore",
                           creationflags=NO_WINDOW)
        out = (r.stdout or "").strip()
        last = out.splitlines()[-1] if out else "no output"
        log(f"抓取结束: {last}")
    except Exception as e:
        log(f"抓取失败 {type(e).__name__}")
        return 0
    if pool_only:
        return len(load_pool()["nodes"])
    new = read_config_nodes()
    n = add_to_pool(new, source="refresh")
    log(f"抓取到 {len(new)} 个，入池 {n} 个")
    return n


def is_fresh(n):
    """last_ok 在 HEALTHY_MAX_AGE 之内。"""
    try:
        t = datetime.fromisoformat(n.get("last_ok") or "")
    except Exception:
        return False
    return (time.time() - t.timestamp()) <= HEALTHY_MAX_AGE


def rank(n):
    """切换优先级。

    分档：① 近期成功过 → ② 没试过的 → ③ 过期但曾经成功 → ④ 失败太多。
    只按 `(fail, -ok)` 排会把「前几天的成功」排在「刚抓到的活节点」前面，
    结果每次切换都先试死节点，白等一次次重启。
    """
    if is_fresh(n):
        tier = 0
    elif n["ok"] == 0 and n["fail"] == 0:
        tier = 1
    elif n["fail"] >= 3:
        tier = 3
    else:
        tier = 2
    return (tier, n["fail"], -n["ok"])


def healthy_count(pool):
    """池子里「表现良好」的节点数：成功过、失败不多、且最近真用过。

    只看历史成功次数会让死节点永远「健康」（实测 12-28 记的 6 个节点到 12-30 全死，
    计数仍是 6），守护因此永远不去补充，出口一断就再也恢复不了。
    """
    return sum(1 for n in pool["nodes"] if n["ok"] > 0 and n["fail"] < 3 and is_fresh(n))


def maintain_pool():
    """池子可用节点不足就主动补充（不等它全死）。后台线程跑，不阻塞检查。"""
    global _LAST_REFRESH
    if time.time() - _LAST_REFRESH < REFRESH_INTERVAL:
        return
    pool = load_pool()
    h = healthy_count(pool)
    if h >= MIN_HEALTHY:
        log(f"池子健康（{h} 个可用），跳过补充")
        return
    _LAST_REFRESH = time.time()
    log(f"池子可用节点只剩 {h} 个，主动补充（不等它死）")
    do_refresh(pool_only=True)


def check_once():
    """跑一轮检查，返回 True 表示出口正常。"""
    if not listening():
        log("代理进程不在，尝试拉起")
        if not restart_proxy():
            log("拉起失败")
            return False
    ip, loc = probe()
    if ip:
        # 出口正常时不主动抓节点：一次抓取要拉起几百个 curl / HiddifyCore.exe 探测进程，
        # 会把整机拖慢（2026-12-31 开机终端风暴 + WorkBuddy 启动超时的实证根因）。
        # 出口真不通时，下面的切换流程仍会在需要时调用 do_refresh() 补池子。
        return True

    log(f"出口不通（{loc}），开始从池子切换")
    pool = load_pool()
    if not pool["nodes"]:
        if do_refresh() == 0:
            set_system_proxy(False)
            log("池子空且抓取无果，关闭系统代理保护网络")
            return False

    # 按失败次数升序、成功次数降序排，一批最多 MAX_CANDIDATES 个（一起试，只重启一次）
    cands = sorted(pool["nodes"], key=rank)[:MAX_CANDIDATES]
    for i in range(0, len(cands), MAX_CANDIDATES):
        batch = cands[i:i + MAX_CANDIDATES]
        ok = switch_batch(batch)
        mark_used(batch, ok)
        save_pool(pool)
        if ok:
            set_system_proxy(True)
            return True

    log("池子里的节点全试过仍不通，去抓取补充")
    if do_refresh() > 0:
        pool = load_pool()
        cands = sorted(pool["nodes"], key=rank)[:MAX_CANDIDATES]
        for i in range(0, len(cands), MAX_CANDIDATES):
            batch = cands[i:i + MAX_CANDIDATES]
            ok = switch_batch(batch)
            mark_used(batch, ok)
            save_pool(pool)
            if ok:
                set_system_proxy(True)
                return True
    set_system_proxy(False)
    log("切换全部失败，已关闭系统代理")
    return False


def pid_alive(pid):
    """判断 PID 是否还活着。"""
    try:
        pid = int(pid)
    except Exception:
        return False
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == STILL_ACTIVE


def cmd_run():
    pidfile = os.path.join(VPN, "guardian.pid")
    # 单实例锁：已有守护在跑就直接退出，避免多个实例互相覆盖 PID 文件
    if os.path.exists(pidfile):
        try:
            old = open(pidfile, encoding="utf-8").read().strip()
        except Exception:
            old = ""
        if old and pid_alive(old) and old != str(os.getpid()):
            log(f"已有守护在跑（PID {old}），本次退出")
            return
    try:
        with open(pidfile, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    log(f"守护启动，PID {os.getpid()}，检查间隔 {CHECK_INTERVAL}s，池子 {len(load_pool()['nodes'])} 个节点")
    while True:
        try:
            ok = check_once()
            log("出口正常" if ok else "出口异常，已尝试恢复")
        except Exception as e:
            log(f"检查异常 {type(e).__name__}: {e}")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    {"init": cmd_init, "add": cmd_add, "status": cmd_status,
     "run": cmd_run, "once": lambda: print("结果:", check_once())}.get(cmd, cmd_run)()