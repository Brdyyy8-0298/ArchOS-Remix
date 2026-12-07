"""Simulated networking tools and Lynx text browser for ArchOS."""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


_SIMULATED_WEB: dict[str, tuple[str, str]] = {
    "example.com": (
        "Example Domain",
        "<!doctype html>\n<html><head><title>Example Domain</title></head><body>\n"
        "<h1>Example Domain</h1>\n<p>This domain is for use in illustrative examples in documents.</p>\n"
        "</body></html>\n",
    ),
    "archlinux.org": (
        "Arch Linux",
        "<!doctype html>\n<html><head><title>Arch Linux</title></head><body>\n"
        "<h1>Arch Linux — A simple, lightweight distribution</h1>\n"
        "<p>Rolling release, Pacman package manager, KISS philosophy.</p>\n"
        "</body></html>\n",
    ),
    "archos.local": (
        "ArchOS Local Info",
        "ArchOS Linux 6.12.10-arch1-1 — Simulated Environment\n",
    ),
}


def _parse_host(url: str) -> tuple[str, int, str]:
    clean = url
    if "://" in clean:
        clean = clean.split("://", 1)[1]
    host_port, _, path = clean.partition("/")
    if ":" in host_port:
        host, port_s = host_port.split(":", 1)
        port = int(port_s) if port_s.isdigit() else 80
    else:
        host = host_port
        port = 443 if url.startswith("https://") else 80
    return host, port, "/" + path


def cmd_ip(args: list[str], ctx: ExecContext) -> int:
    ifaces = ctx.kernel.config.interfaces
    sub = args[0] if args else "addr"
    if sub in ("a", "addr", "address", "link"):
        idx = 1
        for iface in ifaces.values():
            flags = "LOOPBACK,UP,LOWER_UP" if iface.name == "lo" else "BROADCAST,MULTICAST,UP,LOWER_UP"
            ctx.stdout.write(f"{idx}: {iface.name}: <{flags}> mtu 1500 state {iface.state}\n")
            ctx.stdout.write(f"    link/{'loopback' if iface.name == 'lo' else 'ether'} {iface.mac} brd ff:ff:ff:ff:ff:ff\n")
            if sub != "link":
                ctx.stdout.write(f"    inet {iface.ipv4}/{iface.cidr} scope {'host' if iface.name == 'lo' else 'global'} {iface.name}\n")
            idx += 1
        return 0
    if sub in ("r", "route"):
        ctx.stdout.write(
            "default via 192.168.1.1 dev enp0s3 proto dhcp src 192.168.1.42 metric 100\n"
            "192.168.1.0/24 dev enp0s3 proto kernel scope link src 192.168.1.42 metric 100\n"
        )
        return 0
    ctx.stderr.write(f"Object \"{sub}\" is unknown, try \"ip help\".\n")
    return 1


def cmd_ifconfig(args: list[str], ctx: ExecContext) -> int:
    for iface in ctx.kernel.config.interfaces.values():
        ctx.stdout.write(
            f"{iface.name}: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
            f"        inet {iface.ipv4}  netmask {'255.0.0.0' if iface.cidr == 8 else '255.255.255.0'}\n"
            f"        ether {iface.mac}  txqueuelen 1000\n"
            f"        RX bytes {iface.rx_bytes}  TX bytes {iface.tx_bytes}\n\n"
        )
    return 0


def cmd_ping(args: list[str], ctx: ExecContext) -> int:
    count = 4
    host = None
    i = 0
    while i < len(args):
        if args[i] == "-c" and i + 1 < len(args):
            count = max(1, min(20, int(args[i + 1])))
            i += 2
        elif not args[i].startswith("-"):
            host = args[i]
            i += 1
        else:
            i += 1

    if not host:
        ctx.stderr.write("ping: usage error: Destination address required\n")
        return 2

    ip = ctx.kernel.config.known_hosts.get(host, host if host.count(".") == 3 else "93.184.215.14")
    ctx.stdout.write(f"PING {host} ({ip}) 56(84) bytes of data.\n")
    rtts: list[float] = []
    for seq in range(1, count + 1):
        rtt = 0.04 if ip.startswith("127.") else round(random.uniform(11.2, 24.8), 1)
        rtts.append(rtt)
        ctx.stdout.write(f"64 bytes from {ip}: icmp_seq={seq} ttl=64 time={rtt} ms\n")
        if ctx.is_tty:
            ctx.stdout.flush()
            time.sleep(0.05)

    avg = sum(rtts) / len(rtts)
    ctx.stdout.write(
        f"\n--- {host} ping statistics ---\n"
        f"{count} packets transmitted, {count} received, 0% packet loss, time {count * 50}ms\n"
        f"rtt min/avg/max/mdev = {min(rtts):.3f}/{avg:.3f}/{max(rtts):.3f}/1.240 ms\n"
    )
    return 0


def cmd_curl(args: list[str], ctx: ExecContext) -> int:
    include_headers = "-i" in args or "-I" in args
    head_only = "-I" in args
    output_file = None
    url = None

    i = 0
    while i < len(args):
        if args[i] == "-o" and i + 1 < len(args):
            output_file = args[i + 1]
            i += 2
        elif not args[i].startswith("-"):
            url = args[i]
            i += 1
        else:
            i += 1

    if not url:
        ctx.stderr.write("curl: try 'curl --help' for more information\n")
        return 2

    host, port, path = _parse_host(url)
    # Check local services if localhost/127.0.0.1
    if host in ("localhost", "127.0.0.1", "archos"):
        nginx = ctx.kernel.services.get_unit("nginx")
        httpd = ctx.kernel.services.get_unit("httpd")
        caddy = ctx.kernel.services.get_unit("caddy")
        running = [u for u in (nginx, httpd, caddy) if u and u.active]
        if not running:
            ctx.stderr.write(f"curl: (7) Failed to connect to {host} port {port}: Connection refused\n")
            return 7
        srv_name = running[0].name
        body = f"<html><body><h1>Welcome to {srv_name} on ArchOS!</h1></body></html>\n"
        headers = f"HTTP/1.1 200 OK\r\nServer: {srv_name}/ArchOS\r\nContent-Type: text/html\r\nContent-Length: {len(body)}\r\n\r\n"
    elif host in _SIMULATED_WEB:
        _title, body = _SIMULATED_WEB[host]
        headers = f"HTTP/1.1 200 OK\r\nServer: ArchOS-Sim\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {len(body)}\r\n\r\n"
    elif host == "api.github.com":
        body = '{"message": "ArchOS simulated GitHub API response", "status": "ok"}\n'
        headers = f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
    else:
        body = f"<html><head><title>{host}</title></head><body><h1>Simulated response from {host}{path}</h1></body></html>\n"
        headers = f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {len(body)}\r\n\r\n"

    payload = (headers if include_headers else "") + ("" if head_only else body)
    if output_file:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        ctx.kernel.vfs.write_file(output_file, payload, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids)
    else:
        ctx.stdout.write(payload)
    return 0


def cmd_wget(args: list[str], ctx: ExecContext) -> int:
    output_file = None
    url = None
    i = 0
    while i < len(args):
        if args[i] == "-O" and i + 1 < len(args):
            output_file = args[i + 1]
            i += 2
        elif not args[i].startswith("-"):
            url = args[i]
            i += 1
        else:
            i += 1

    if not url:
        ctx.stderr.write("wget: missing URL\n")
        return 1
    host, port, path = _parse_host(url)
    fname = output_file or (path.rsplit("/", 1)[-1] or "index.html")
    ctx.stderr.write(f"--{time.strftime('%Y-%m-%d %H:%M:%S')}--  {url}\n")
    ctx.stderr.write(f"Connecting to {host}:{port}... connected.\n")
    ctx.stderr.write("HTTP request sent, awaiting response... 200 OK\n")
    content = _SIMULATED_WEB.get(host, (host, f"Downloaded content from {url}\n"))[1]
    if fname == "-":
        ctx.stdout.write(content)
    else:
        user = ctx.kernel.users.current_user
        gids = ctx.kernel.users.get_user_gids(user.username)
        ctx.kernel.vfs.write_file(fname, content, cwd=ctx.state.cwd, uid=user.uid, gid=user.gid, gids=gids)
        ctx.stderr.write(f"Saving to: '{fname}'\n\n'{fname}' saved [{len(content)}]\n")
    return 0


def _active_sockets(ctx: ExecContext) -> list[tuple[str, str, str, str]]:
    sockets = [("udp", "UNCONN", "0.0.0.0:68", "NetworkManager")]
    checks = [
        ("sshd", "tcp", "0.0.0.0:22"),
        ("nginx", "tcp", "0.0.0.0:80"),
        ("httpd", "tcp", "0.0.0.0:80"),
        ("caddy", "tcp", "0.0.0.0:443"),
        ("postgresql", "tcp", "127.0.0.1:5432"),
        ("mariadb", "tcp", "127.0.0.1:3306"),
        ("redis", "tcp", "127.0.0.1:6379"),
    ]
    for unit_name, proto, addr in checks:
        u = ctx.kernel.services.get_unit(unit_name)
        if u and u.active:
            sockets.append((proto, "LISTEN", addr, f"{unit_name} (pid={u.pid})"))
    return sockets


def cmd_ss(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write("Netid State   Local Address:Port   Peer Address:Port  Process\n")
    for proto, state, addr, proc in _active_sockets(ctx):
        ctx.stdout.write(f"{proto:<5} {state:<7} {addr:<20} *:*                users:((\"{proc}\"))\n")
    return 0


def cmd_netstat(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write("Proto Recv-Q Send-Q Local Address           Foreign Address         State       Program\n")
    for proto, state, addr, proc in _active_sockets(ctx):
        ctx.stdout.write(f"{proto:<5}      0      0 {addr:<23} 0.0.0.0:*               {state:<11} {proc}\n")
    return 0


def cmd_nslookup(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("Usage: nslookup <host>\n")
        return 1
    host = args[0]
    ip = ctx.kernel.config.known_hosts.get(host, "93.184.215.14")
    ctx.stdout.write(
        f"Server:\t\t{ctx.kernel.config.dns_servers[0]}\n"
        f"Address:\t{ctx.kernel.config.dns_servers[0]}#53\n\n"
        f"Non-authoritative answer:\n"
        f"Name:\t{host}\n"
        f"Address: {ip}\n"
    )
    return 0


def cmd_traceroute(args: list[str], ctx: ExecContext) -> int:
    if not args:
        ctx.stderr.write("Specify \"host\" missing argument.\n")
        return 1
    host = args[0]
    ip = ctx.kernel.config.known_hosts.get(host, "93.184.215.14")
    ctx.stdout.write(f"traceroute to {host} ({ip}), 30 hops max, 60 byte packets\n")
    hops = [
        ("192.168.1.1", "gateway", 0.6),
        ("10.12.0.1", "isp-core-1.net", 4.2),
        ("172.16.44.9", "ix-edge.net", 11.4),
        (ip, host, 15.8),
    ]
    for idx, (hip, hname, base_ms) in enumerate(hops, start=1):
        ctx.stdout.write(f" {idx}  {hname} ({hip})  {base_ms:.3f} ms  {base_ms+0.3:.3f} ms  {base_ms+0.5:.3f} ms\n")
    return 0


def cmd_lynx(args: list[str], ctx: ExecContext) -> int:
    url = args[0] if args else "https://archlinux.org"
    host, _, _ = _parse_host(url)
    title, html = _SIMULATED_WEB.get(host, (host, f"Simulated page for {url}"))
    import re

    clean = re.sub(r"<[^>]+>", "", html).strip()
    ctx.stdout.write(colorize(f"Lynx 2.9.2 — {title} ({url})\n", ANSI.BRIGHT_CYAN, ANSI.BOLD, enabled=ctx.state.use_color))
    ctx.stdout.write("=" * 60 + "\n")
    ctx.stdout.write(clean + "\n")
    return 0


def cmd_nmap(args: list[str], ctx: ExecContext) -> int:
    target = next((a for a in args if not a.startswith("-")), "localhost")
    ctx.stdout.write(f"Starting Nmap 7.95 ( https://nmap.org )\nNmap scan report for {target}\n")
    ctx.stdout.write("PORT     STATE SERVICE\n")
    for proto, _st, addr, proc in _active_sockets(ctx):
        if proto == "tcp":
            port = addr.split(":")[-1]
            ctx.stdout.write(f"{port + '/tcp':<8} open  {proc.split()[0]}\n")
    ctx.stdout.write("Nmap done: 1 IP address (1 host up) scanned in 0.14 seconds\n")
    return 0


def register_networking_commands(registry: CommandRegistry) -> None:
    registry.register("ip", cmd_ip, "Show / manipulate routing, network devices, interfaces", "networking")
    registry.register("ifconfig", cmd_ifconfig, "Configure a network interface", "networking")
    registry.register("ping", cmd_ping, "Send ICMP ECHO_REQUEST to network hosts", "networking")
    registry.register("curl", cmd_curl, "Transfer a URL", "networking")
    registry.register("wget", cmd_wget, "The non-interactive network downloader", "networking")
    registry.register("wget2", cmd_wget, "Updated non-interactive network downloader", "networking")
    registry.register("ss", cmd_ss, "Another utility to investigate sockets", "networking")
    registry.register("netstat", cmd_netstat, "Print network connections and listening sockets", "networking")
    registry.register("nslookup", cmd_nslookup, "Query Internet name servers interactively", "networking")
    registry.register("dig", cmd_nslookup, "DNS lookup utility", "networking")
    registry.register("host", cmd_nslookup, "DNS lookup utility", "networking")
    registry.register("traceroute", cmd_traceroute, "Print the route packets trace to network host", "networking")
    registry.register("lynx", cmd_lynx, "Text-based web browser", "networking")
    registry.register("nmap", cmd_nmap, "Network exploration tool and security scanner", "networking")
