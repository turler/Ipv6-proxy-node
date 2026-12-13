#!/usr/bin/env python3
"""ipv6-proxy-node entrypoint.

Runs inside a host-network container with NET_ADMIN on bamboo.
- Detects the LAN interface's current global IPv6 /64 prefix.
- Assigns 14 managed addresses (::b001-::b014) to that interface.
- Generates a 3proxy config: per exit, SOCKS5 port 3000i and HTTP port
  3100i (forced IPv6 egress via that exit's address), bound to the LAN
  IPv4 and the Tailscale IPv4. No authentication (owner decision
  2026-11-23): the binds are LAN/Tailscale only.
- Plus phone ports 32001 (HTTP) / 32002 (SOCKS5): no -6 flag, because a
  3proxy service is single-family - with -6 it cannot reach IPv4 targets
  (e.g. ProxyLink's 1.1.1.1 probe), without it it cannot reach IPv6-only
  targets. Phone ports therefore egress via the host's natural IPv4.
- Runs 3proxy in the foreground; cleans up addresses on shutdown.
State (managed addresses) is kept in /data/addresses.txt so a restart
with a rotated prefix removes the stale addresses first.
"""
import ipaddress
import json
import os
import signal
import subprocess
import sys
import time

DATA = "/data"
SUFFIXES = [0xB001, 0xB002, 0xB003, 0xB004, 0xB005, 0xB006, 0xB007, 0xB008, 0xB009, 0xB010, 0xB011, 0xB012, 0xB013, 0xB014]
SOCKS_BASE = 30000
HTTP_BASE = 31000


def run(cmd, check=False):
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def iface_and_prefix():
    r = run(["ip", "-6", "route", "show", "default"])
    iface = None
    for line in r.stdout.splitlines():
        parts = line.split()
        if "dev" in parts:
            iface = parts[parts.index("dev") + 1]
            break
    if not iface:
        raise SystemExit("no IPv6 default route found")
    r = run(["ip", "-6", "-json", "addr", "show", "dev", iface, "scope", "global"])
    addrs = json.loads(r.stdout)
    for entry in addrs:
        for info in entry.get("addr_info", []):
            ip = ipaddress.IPv6Address(info["local"])
            if not ip.is_link_local and not ip.is_private:
                net = ipaddress.IPv6Network(f"{info['local']}/64", strict=False)
                return iface, net
    raise SystemExit(f"no global IPv6 address on {iface}")


def ipv4_of(iface):
    r = run(["ip", "-4", "-json", "addr", "show", "dev", iface, "scope", "global"])
    try:
        data = json.loads(r.stdout)
        return data[0]["addr_info"][0]["local"]
    except Exception:
        return None


def cleanup_old(iface):
    path = os.path.join(DATA, "addresses.txt")
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            a = line.strip()
            if a:
                run(["ip", "-6", "addr", "del", f"{a}/64", "dev", iface])


def main():
    iface, net = iface_and_prefix()
    print(f"[node] iface={iface} prefix={net}", flush=True)
    cleanup_old(iface)

    exits = [net.network_address + s for s in SUFFIXES]
    for a in exits:
        run(["ip", "-6", "addr", "add", f"{a}/64", "dev", iface])
    time.sleep(3)  # let DAD settle
    r = run(["ip", "-6", "addr", "show", "dev", iface])
    failed = [str(a) for a in exits
              if any(str(a) in ln and "dadfailed" in ln for ln in r.stdout.splitlines())]
    if failed:
        raise SystemExit(f"DAD conflict on: {failed}")
    with open(os.path.join(DATA, "addresses.txt"), "w") as f:
        f.write("\n".join(str(a) for a in exits) + "\n")
    print(f"[node] addresses assigned: {[str(a) for a in exits]}", flush=True)

    binds = [b for b in {ipv4_of(iface), ipv4_of("tailscale0")} if b]
    print(f"[node] bind IPs: {binds}", flush=True)

    lines = [
        "nserver 1.1.1.1",
        "nserver 8.8.8.8",
        "nscache 65536",
        "timeouts 1 5 30 60 180 1800 15 60",
        "maxconn 200",
        "log /dev/stdout",
        "auth none",
        "allow *",
    ]
    # Exit 4 retired 2026-11-23 together with agy2api acc8 (owner's order);
    # exit 3 removed 2026-11-24 on the owner's order (it was login-flagged
    # after a Google malware-request block). Their ports are not served.
    skip_exits = {3, 4}
    for i, addr in enumerate(exits, start=1):
        if i in skip_exits:
            continue
        for b in binds:
            lines.append(f"proxy -6 -n -a -p{HTTP_BASE + i} -i{b} -e{addr}")
            lines.append(f"socks -6 -n -a -p{SOCKS_BASE + i} -i{b} -e{addr}")
    # Phone ports: dual-purpose apps (e.g. ProxyLink) probe an IPv4 target
    # and send no auth in the probe; these ports are IPv4-egress, no -6/-e.
    for b in binds:
        lines.append(f"proxy -n -a -p32001 -i{b}")
        lines.append(f"socks -n -a -p32002 -i{b}")
    cfg = "/tmp/3proxy.cfg"
    with open(cfg, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("[node] 3proxy starting", flush=True)

    child = subprocess.Popen(["/usr/local/bin/3proxy", cfg])

    def shutdown(signum, frame):
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
        for a in exits:
            run(["ip", "-6", "addr", "del", f"{a}/64", "dev", iface])
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    rc = child.wait()
    print(f"[node] 3proxy exited rc={rc}", flush=True)
    sys.exit(rc if rc else 0)


if __name__ == "__main__":
    main()
