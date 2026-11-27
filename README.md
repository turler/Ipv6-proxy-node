# ipv6-proxy-node

Residential IPv6 proxy node running on **bamboo** (home LAN, FPT /64 prefix).
A Docker container builds the official **3proxy 0.9.4** from source; a Python
entrypoint generates the 3proxy config at start.

## How it works

- The entrypoint detects the LAN interface's current global IPv6 /64 (via the
  IPv6 default route), assigns 11 managed addresses `::b001`–`::b011` to it,
  and DAD-checks them. Managed addresses are recorded in `/data/addresses.txt`
  so a restart after a prefix rotation removes the stale ones first.
- Per exit `i`: SOCKS5 on port `3000i` and HTTP on port `3100i`, forced IPv6
  egress through that exit's address (`-6 -e<addr>`), bound **only** to the
  LAN IPv4 and the Tailscale IPv4. **No authentication** (owner decision
  2026-11-23) — the binds are private-only, never expose them publicly.
- `skip_exits = {3, 4}` in `entrypoint.py`: exit 3 was removed 2026-11-24
  (login-flagged after a Google malware-request block), exit 4 was retired
  2026-11-23 together with agy2api account acc8. Their ports are not served.
- Phone ports: HTTP `32001` + SOCKS5 `32002`, **without** `-6`, so they egress
  via the host's public IPv4. A 3proxy service is single-family: with `-6` it
  cannot reach IPv4 targets (e.g. ProxyLink's `1.1.1.1` probe), without it it
  cannot reach IPv6-only targets. There is no dual-stack service.

## Build & run

```bash
cd ~/ipv6-proxy-node
docker build -t ipv6-proxy-node:latest .
docker run -d --name ipv6-proxy-node \
  --network host --cap-add NET_ADMIN --restart unless-stopped \
  -v ~/ipv6-proxy-node/data:/data \
  ipv6-proxy-node:latest
```

## Operations

- **Prefix rotation** (PPPoE reconnect changes the /64):
  `docker restart ipv6-proxy-node` — the entrypoint re-detects the prefix.
  Afterwards, agy2api accounts pinned to this node need
  `agy2api accounts proxy-accept <name>` (their pinned exit IPs change).
- **Verify an exit**:
  `curl --proxy socks5h://192.168.1.12:30007 'https://api64.ipify.org?format=json'`
  must return `<prefix>::b007`. Use the dual-stack `api64` echo — the IPv4-only
  `api.ipify.org` cannot be reached through an IPv6-only egress.
- **Add/remove an exit**: edit `SUFFIXES` / `skip_exits` in `entrypoint.py`,
  rebuild the image, recreate the container, verify each changed exit.
- **Logs**: `docker logs ipv6-proxy-node`.

## Standing rules

- An exit that a logged-in account used is **retired with the account** when
  the account is removed — never reuse a burned exit for a new login
  (burned: 1, 3, 4). The exit↔account map lives outside this repo.
- IPv6 exits cannot reach IPv4-only destinations; that is by design, not a
  bug. Debug the destination's address family before debugging the client.

## Not in git

`data/` (runtime state: `addresses.txt`, legacy `users.txt`) and
`proxies.txt` (hand-kept URL list) are runtime artifacts and are gitignored.
