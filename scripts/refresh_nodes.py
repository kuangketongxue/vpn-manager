#!/usr/bin/env python3
"""刷新 VPN 节点池：抓取公开免费节点 → TCP 探测 → sing-box 真实延迟测试 → 清洗 → 更新配置。

用法:
    python refresh_nodes.py                 # 完整流程
    python refresh_nodes.py --dry-run       # 只抓取和探测，不写配置
    python refresh_nodes.py --keep-freesocks  # 保留现有 FreeSocks 节点（默认保留）

依赖: Python 3.8+，Hiddify 自带的 HiddifyCore.exe（路径见 EXE 变量）
"""
import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import parse_qs, unquote, urlparse

VPN_DIR = os.path.join(os.environ["USERPROFILE"], ".workbuddy", "vpn")

# 本脚本由 guardian.py（pythonw，无控制台）拉起。所有控制台子进程（curl / HiddifyCore.exe）
# 必须声明 CREATE_NO_WINDOW，否则每个都会被分配一个可见黑窗口（开机满屏终端，2026-12-31 实证）。
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CONFIG = os.path.join(VPN_DIR, "config.json")
EXE = r"C:\Program Files\Hiddify\HiddifyCore.exe"

# 公开免费节点源（fallback 顺序）
SOURCES = [
    ("passionsu", "https://gh-proxy.com/https://raw.githubusercontent.com/passionsu-su/free-nodes/main/shadowrocket/sub.txt"),
    ("clashfree", "https://clashfree.cc/sub/v2ray.txt"),
    ("mahdibland", "https://gh-proxy.com/https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt"),
    ("ALIILAPRO", "https://gh-proxy.com/https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/server.txt"),
]


def fetch(url, timeout=60):
    """下载订阅内容，返回解码后的文本。用 curl 而不是 urllib（Windows 上更稳）。"""
    raw = b""
    for attempt in range(2):
        try:
            r = subprocess.run(
                ["curl", "-sL", "--max-time", str(timeout), "-A", "Mozilla/5.0", url],
                capture_output=True, timeout=timeout + 15, creationflags=NO_WINDOW)
            raw = r.stdout or b""
            if raw:
                break
        except Exception:
            raw = b""
        time.sleep(2)
    if not raw:
        raise RuntimeError("empty response")
    try:
        return base64.b64decode(raw).decode("utf-8", errors="ignore")
    except Exception:
        return raw.decode("utf-8", errors="ignore")


def parse_links(text):
    """解析 vmess:// / vless:// / trojan:// 链接。"""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("vmess://"):
            try:
                b = line[8:]
                b += "=" * (-len(b) % 4)
                d = json.loads(base64.b64decode(b).decode("utf-8", errors="ignore"))
                if d.get("add") and d.get("port"):
                    out.append({"type": "vmess", "server": d["add"], "port": int(d["port"]),
                                "name": d.get("ps", ""), "extra": d})
            except Exception:
                pass
        elif re.match(r"^(vless|trojan)://", line):
            try:
                u = urlparse(line)
                if u.hostname and u.port:
                    out.append({"type": u.scheme, "server": u.hostname, "port": u.port,
                                "name": unquote(u.fragment or ""), "raw": line})
            except Exception:
                pass
    return out


def dedup(nodes):
    seen, out = set(), []
    for n in nodes:
        k = (n["type"], n["server"], n["port"])
        if k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def tcp_alive(nodes, workers=120, timeout=3):
    def check(n):
        try:
            s = socket.create_connection((n["server"], n["port"]), timeout=timeout)
            s.close()
            return n, True
        except Exception:
            return n, False

    alive = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for f in as_completed([ex.submit(check, n) for n in nodes]):
            n, ok = f.result()
            if ok:
                alive.append(n)
    return alive


def build_outbound(n, tag):
    """把节点转成 sing-box outbound。"""
    if n["type"] == "vmess":
        d = n["extra"]
        o = {"type": "vmess", "tag": tag, "server": n["server"], "server_port": n["port"],
             "uuid": d.get("id", ""), "security": d.get("scy", "auto") or "auto",
             "alter_id": int(d.get("aid", 0) or 0)}
        net = (d.get("net") or "").lower()
        tls = (d.get("tls") or "").lower()
        if tls in ("tls", "reality"):
            o["tls"] = {"enabled": True, "server_name": d.get("sni") or n["server"]}
            if tls == "reality" and d.get("pbk"):
                o["tls"]["reality"] = {"enabled": True, "public_key": d["pbk"], "short_id": d.get("sid", "")}
        if net == "ws":
            o["transport"] = {"type": "ws", "path": d.get("path", "/"),
                              "headers": {"Host": d.get("host", "") or n["server"]}}
        elif net == "grpc":
            o["transport"] = {"type": "grpc", "service_name": d.get("path", "")}
        return o

    if n["type"] == "vless":
        u = urlparse(n["raw"])
        q = parse_qs(u.query)
        o = {"type": "vless", "tag": tag, "server": n["server"], "server_port": n["port"],
             "uuid": u.username}
        sec = q.get("security", [""])[0]
        if sec in ("tls", "reality"):
            o["tls"] = {"enabled": True, "server_name": q.get("sni", [""])[0] or n["server"]}
            if sec == "reality":
                o["tls"]["reality"] = {"enabled": True, "public_key": q.get("pbk", [""])[0],
                                       "short_id": q.get("sid", [""])[0]}
        t = q.get("type", [""])[0]
        if t == "ws":
            o["transport"] = {"type": "ws", "path": q.get("path", ["/"])[0],
                              "headers": {"Host": q.get("host", [""])[0] or n["server"]}}
        elif t == "grpc":
            o["transport"] = {"type": "grpc", "service_name": q.get("serviceName", [""])[0]}
        return o

    return None


def probe_delays(outbounds, chunk=30, wait=70):
    """分批启动 sing-box 实例做真实延迟探测，返回 [(delay_ms, outbound, name)]。"""
    results = []
    procs = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        for bi in range(0, len(outbounds), chunk):
            batch = outbounds[bi:bi + chunk]
            outs = []
            for j, (o, nm) in enumerate(batch):
                oo = dict(o)
                oo["tag"] = f"b{bi}n{j}"
                outs.append(oo)
            cfg = {
                "log": {"level": "warn", "output": f"p-{bi}.log"},
                "inbounds": [{"type": "mixed", "tag": "in", "listen": "127.0.0.1", "listen_port": 18400 + bi}],
                "outbounds": [
                    {"type": "urltest", "tag": "auto", "outbounds": [x["tag"] for x in outs],
                     "url": "http://connectivitycheck.android.com/generate_204", "interval": "10s", "tolerance": 50},
                    *outs, {"type": "direct", "tag": "direct"},
                ],
                "experimental": {"clash_api": {"external_controller": f"127.0.0.1:{19400 + bi}", "secret": ""}},
            }
            cfg_path = os.path.join(td, f"p-{bi}.json")
            json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), ensure_ascii=False)
            p = subprocess.Popen([EXE, "srun", "-c", os.path.basename(cfg_path)], cwd=td,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=NO_WINDOW)
            procs.append((bi, p, batch))
        print(f"  启动 {len(procs)} 批探测，等待 {wait}s ...")
        time.sleep(wait)
        for bi, p, batch in procs:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{19400 + bi}/proxies", timeout=8) as r:
                    d = json.load(r)
                for name, info in d.get("proxies", {}).items():
                    if not name.startswith(f"b{bi}n"):
                        continue
                    hist = info.get("history") or []
                    delay = hist[-1].get("delay", 0) if hist else 0
                    if delay:
                        idx = int(name.split("n")[1])
                        results.append({"delay": delay, "out": batch[idx][0], "name": batch[idx][1]})
            except Exception:
                pass
        for _, p, _ in procs:
            p.terminate()
        time.sleep(2)
        for _, p, _ in procs:
            if p.poll() is None:
                p.kill()
    results.sort(key=lambda x: x["delay"])
    return results


BAD_NAME_RE = re.compile(
    r"🇨🇳|中国|China|CN_|🇭🇰|香港|🇹🇼|台湾|免费|剩余|到期|机场|加群|订阅|Website|Telegram|@|ProxyPool"
)

# sing-box 的延迟探测对连不上的节点返回 65535（uint16 上限），不是「很卡的可用节点」
UNMEASURED_MS = 60000


def name_ms(name):
    """订阅节点名里自带的延迟（如 `518ms`），没写就返回 9999 排在后面。"""
    m = re.findall(r"(\d{2,5})\s*ms", name)
    return min(int(x) for x in m) if m else 9999


def _one_exit(port, timeout):
    """通过指定入站请求 cdn-cgi/trace，返回 (出口 IP, 国家码)。"""
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", str(timeout), "--proxy",
             f"http://127.0.0.1:{port}", "http://cp.cloudflare.com/cdn-cgi/trace"],
            capture_output=True, text=True, timeout=timeout + 8, creationflags=NO_WINDOW)
        ip = loc = ""
        for line in (r.stdout or "").splitlines():
            if line.startswith("ip="):
                ip = line[3:]
            elif line.startswith("loc="):
                loc = line[4:]
        return ip, loc
    except Exception:
        return "", ""


def verify_exit(nodes, batch=10, base_port=18700, timeout=12, stop_after=None):
    """真实验证：每个节点一个独立入站，请求 cdn-cgi/trace，只保留出口在海外的节点。

    同一批内的请求并发跑（免费节点响应慢，串行会慢一个数量级）。
    返回 [(delay, outbound, name, exit_ip, loc)]。
    """
    verified = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        for bi in range(0, len(nodes), batch):
            chunk = nodes[bi:bi + batch]
            inbounds, outbounds, rules = [], [], []
            for j, (o, nm, delay) in enumerate(chunk):
                tag = f"v{bi}_{j}"
                oo = dict(o)
                oo["tag"] = tag
                outbounds.append(oo)
                inbounds.append({"type": "mixed", "tag": f"in{j}",
                                 "listen": "127.0.0.1", "listen_port": base_port + j})
                rules.append({"inbound": [f"in{j}"], "outbound": tag})
            cfg = {
                "log": {"level": "warn", "output": f"v-{bi}.log"},
                "inbounds": inbounds,
                "outbounds": [*outbounds, {"type": "direct", "tag": "direct"}],
                "route": {"rules": rules, "final": "direct"},
            }
            cfg_path = os.path.join(td, f"v-{bi}.json")
            json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), ensure_ascii=False)
            p = subprocess.Popen([EXE, "srun", "-c", os.path.basename(cfg_path)], cwd=td,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=NO_WINDOW)
            time.sleep(6)
            with ThreadPoolExecutor(max_workers=len(chunk)) as ex:
                outs = list(ex.map(lambda j: (chunk[j], _one_exit(base_port + j, timeout)),
                                   range(len(chunk))))
            for (o, nm, delay), (ip, loc) in outs:
                if ip and loc and loc.upper() != "CN":
                    verified.append((delay, o, nm, ip, loc))
            p.terminate()
            time.sleep(1)
            if p.poll() is None:
                p.kill()
            if stop_after and len(verified) >= stop_after:
                break
    return verified


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-nodes", type=int, default=40)
    ap.add_argument("--max-delay", type=int, default=1500,
                    help="已废弃：仅用于排序参考，不再据它剔除节点（延迟探测大量返回 65535）")
    ap.add_argument("--max-verify", type=int, default=150,
                    help="送去出口验证的候选数上限（免费节点命中率低，太少会一个都验不到）")
    ap.add_argument("--max-probe", type=int, default=1200,
                    help="最多探测多少个节点（池子太大时随机抽样，避免内存/时间爆掉）")
    ap.add_argument("--pool-only", action="store_true",
                    help="只把验证过的节点写入 pool.json（候选池），不改 config.json")
    args = ap.parse_args()

    print("1/6 抓取订阅...")
    all_nodes = []
    for name, url in SOURCES:
        try:
            text = fetch(url)
            ns = parse_links(text)
            print(f"  {name}: {len(ns)} 节点")
            all_nodes.extend(ns)
        except Exception as e:
            print(f"  {name}: 失败 {type(e).__name__}")
    nodes = dedup(all_nodes)
    if not nodes:
        print("没有抓到任何节点，退出。")
        sys.exit(1)

    if len(nodes) > args.max_probe:
        nodes = nodes[: args.max_probe]
        print(f"  池子过大，按源顺序截取前 {len(nodes)} 个（小源优先，保证覆盖）")

    print(f"2/6 TCP 探测 {len(nodes)} 个节点...")
    alive = tcp_alive(nodes)
    print(f"  TCP 通: {len(alive)}")

    print("3/6 构造配置...")
    cands = []
    for i, n in enumerate(alive):
        o = build_outbound(n, f"x{i}")
        if o:
            cands.append((o, n["name"][:50]))
    print(f"  可构造: {len(cands)}")

    print("4/6 真实延迟探测...")
    results = probe_delays(cands)
    named = [r for r in results if not BAD_NAME_RE.search(r["name"])]
    measured = sorted([r for r in named if r["delay"] < UNMEASURED_MS], key=lambda r: r["delay"])
    unmeasured = sorted([r for r in named if r["delay"] >= UNMEASURED_MS],
                        key=lambda r: name_ms(r["name"]))
    # 延迟探测里相当比例返回 65535（= 没测出来），不能据此判死：
    # 先按真实延迟排队，再用订阅自带的延迟补齐，最终裁决交给出口验证。
    ordered = measured + unmeasured
    limit = min(len(ordered), max(args.max_verify, args.max_nodes * 2))
    pick = ordered[:limit]
    print(f"  有真实延迟 {len(measured)}，未测出 {len(unmeasured)}，送出口验证 {len(pick)}")

    if not pick:
        print("没有可验证的节点，保持原配置不变。")
        sys.exit(1)

    print("5/6 真实出口验证（只保留出口在海外的节点）...")
    verified = verify_exit([(r["out"], r["name"], r["delay"]) for r in pick],
                           stop_after=max(args.max_nodes * 2, 6))
    print(f"  出口在海外: {len(verified)} / {len(pick)}")
    if not verified:
        print("出口验证全部失败，保持原配置不变。")
        sys.exit(2)
    verified.sort(key=lambda x: x[0])
    verified = verified[: args.max_nodes]

    print("6/6 更新配置...")
    if args.pool_only:
        # 只入候选池，不碰当前配置（守护模式下用，避免中断正在用的代理）
        pool_path = os.path.join(VPN_DIR, "pool.json")
        try:
            pool = json.load(open(pool_path, encoding="utf-8"))
        except Exception:
            pool = {"version": 1, "nodes": []}
        existing = {n["key"] for n in pool.get("nodes", [])}
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        added = 0
        for delay, o, nm, ip, loc in verified:
            key = f"{o.get('type')}:{o.get('server')}:{o.get('server_port')}"
            if key in existing:
                continue
            pool.setdefault("nodes", []).append({
                "key": key, "outbound": o, "source": "refresh",
                "added_at": now, "last_ok": now, "ok": 1, "fail": 0,
                "name": nm[:40], "exit_ip": ip, "exit_loc": loc,
            })
            existing.add(key)
            added += 1
        pool["updated"] = now
        json.dump(pool, open(pool_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"  入池 {added} 个（池子共 {len(pool['nodes'])} 个），config.json 未改动")
        return

    if args.dry_run:
        for delay, o, nm, ip, loc in verified[:15]:
            print(f"  [dry-run] {delay:5d}ms  {loc:3s} {ip:16s} {nm[:40]}")
        return

    old = json.load(open(CONFIG, encoding="utf-8"))
    outs = []
    for i, (delay, o, nm, ip, loc) in enumerate(verified):
        oo = dict(o)
        oo["tag"] = f"n{i}"
        outs.append(oo)
    old["outbounds"] = [
        {"type": "urltest", "tag": "auto", "outbounds": [o["tag"] for o in outs],
         "url": "http://connectivitycheck.android.com/generate_204", "interval": "10s", "tolerance": 50},
        *outs,
        {"type": "direct", "tag": "direct"},
    ]
    json.dump(old, open(CONFIG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"  已写入 {CONFIG}（{len(outs)} 节点）")
    print("  重启代理生效：先停掉旧进程，再双击 start-vpn.bat")


if __name__ == "__main__":
    main()
