#!/usr/bin/env python3
"""
UDP Traffic Generator - Dual-Stack (IPv4 + IPv6)
One-way UDP traffic generator for lab / local network testing.
Auto-detects IPv4 / IPv6 from target, or force with --family.

Usage examples:
  # Auto-detect - IPv4
  python3 udp-traffic-generator-dualstack.py -t 192.168.1.10 -p 5001 -r 100 -d 10
  # Auto-detect - IPv6
  python3 udp-traffic-generator-dualstack.py -t 2001:db8::10 -p 5001 -r 100 -d 10
  python3 udp-traffic-generator-dualstack.py -t "[2001:db8::10]" -p 5001 --flood -d 30 --csv-file traffic.csv
  # Link-local IPv6
  python3 udp-traffic-generator-dualstack.py -t fe80::1%eth0 -p 5001 -r 50 -d 10 --tclass 184
  # Force family
  python3 udp-traffic-generator-dualstack.py -t example.local -p 5001 -r 50 -d 10 --family ipv6
  python3 udp-traffic-generator-dualstack.py -t example.local -p 5001 -r 50 -d 10 --family ipv4
"""

import argparse
import csv
import socket
import struct
import sys
import time

# ANSI colors
GREEN = '\033[0;32m'
RED = '\033[0;31m'
YELLOW = '\033[1;33m'
BLUE = '\033[0;34m'
CYAN = '\033[0;36m'
BOLD = '\033[1m'
NC = '\033[0m'

BANNER = f"""

██╗   ██╗██████╗ ██████╗     ████████╗██████╗  █████╗ ███████╗███████╗██╗ ██████╗
██║   ██║██╔══██╗██╔══██╗    ╚══██╔══╝██╔══██╗██╔══██╗██╔════╝██╔════╝██║██╔════╝
██║   ██║██║  ██║██████╔╝       ██║   ██████╔╝███████║█████╗  █████╗  ██║██║     
██║   ██║██║  ██║██╔═══╝        ██║   ██╔══██╗██╔══██║██╔══╝  ██╔══╝  ██║██║     
╚██████╔╝██████╔╝██║            ██║   ██║  ██║██║  ██║██║     ██║     ██║╚██████╗
 ╚═════╝ ╚═════╝ ╚═╝            ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝     ╚═╝ ╚═════╝
                                                                                 
 ██████╗ ███████╗███╗   ██║███████╗██████╗  █████╗ ████████╗ ██████╗ ██████╗     
██╔════╝ ██╔════╝████╗  ██║██╔════╝██╔══██╗██╔══██╗╚══██╔══╝██╔═══██╗██╔══██╗    
██║  ███╗█████╗  ██╔██╗ ██║█████╗  ██████╔╝███████║   ██║   ██║   ██║██████╔╝    
██║   ██║██╔══╝  ██║╚██╗██║██╔══╝  ██╔══██╗██╔══██║   ██║   ██║   ██║██╔══██╗    
╚██████╔╝███████╗██║ ╚████║███████╗██║  ██║██║  ██║   ██║   ╚██████╔╝██║  ██║    
 ╚═════╝ ╚══════╝╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝    

              *** DUAL-STACK IPv4 + IPv6 - AUTO DETECT ***
** The author is not responsible for any consequences resulting from this script, 
as it was created solely for testing purposes in a lab or on a local network.
beyond the scope of applicable international law. **

author by anggrdwjy
source : https://github.com/anggrdwjy/udp-traffic-generator

"""


def print_banner():
    """Print startup banner. Colors only when output is a terminal."""
    if sys.stdout.isatty():
        print("\033[96m" + BANNER + "\033[0m")
    else:
        print(BANNER)


def parse_args():
    ap = argparse.ArgumentParser(description="UDP dual-stack one-way traffic generator with per-second graph (auto-detect IPv4/IPv6)")
    ap.add_argument("-t", "--target", required=True, help="Target IP/hostname: 192.168.1.10, 2001:db8::10, [2001:db8::10], fe80::1%eth0, or hostname")
    ap.add_argument("-p", "--port", type=int, default=5001, help="Target UDP port (default 5001)")
    ap.add_argument("-s", "--size", type=int, default=1400, help="Payload size in bytes (default 1400, max 65507)")
    ap.add_argument("-d", "--duration", type=float, default=10.0, help="Duration in seconds (default 10)")
    ap.add_argument("-r", "--rate", type=float, default=0.0, help="Target rate in Mbps (default 0 = flood)")
    ap.add_argument("--pps", type=float, default=0.0, help="Target packets per second (alternative to rate)")
    ap.add_argument("--flood", action="store_true", help="Send as fast as possible without pacing")
    ap.add_argument("--family", default="auto", choices=["auto", "ipv4", "ipv6", "4", "6"], help="Force address family: auto (default, detect from target), ipv4, ipv6")
    ap.add_argument("--ttl", type=int, default=64, help="TTL / Hop Limit (default 64)")
    ap.add_argument("--hop-limit", type=int, default=None, help="Alias for --ttl / Hop Limit (IPv6 name)")
    ap.add_argument("--tos", type=int, default=0, help="TOS/DSCP, e.g. 184 = EF (default 0)")
    ap.add_argument("--tclass", type=int, default=None, help="Alias for --tos / Traffic Class (IPv6 name)")
    ap.add_argument("--flow-label", type=int, default=0, help="IPv6 Flow Label 0-1048575, ignored for IPv4 (default 0)")
    ap.add_argument("--source", default="", help="Source IP to bind, e.g. 192.168.1.20 or 2001:db8::20 or fe80::2%eth0")
    ap.add_argument("--interface", default="", help="Outgoing interface for IPv6 link-local, e.g. eth0 (alternative to fe80::1%eth0)")
    ap.add_argument("--stat-interval", type=float, default=1.0, help="Stats interval in seconds (default 1.0)")
    ap.add_argument("--bar-width", type=int, default=40, help="Width of the ASCII bar chart (default 40)")
    ap.add_argument("--csv-file", default="", help="Optional CSV file for per-second stats (e.g. traffic.csv)")
    ap.add_argument("--no-banner", action="store_true", help="Hide the startup banner")
    return ap.parse_args()


def make_payload(size, seq):
    # 8-byte header: magic(4) + sequence number(4), rest is padding.
    pkt = struct.pack("!II", 0x55445047, seq)  # "UDPG"
    if size > len(pkt):
        pkt += b"\x00" * (size - len(pkt))
    return pkt[:size]


def draw_bar(mbps, max_mbps, width=40):
    """Return an ASCII bar scaled to max_mbps."""
    if max_mbps <= 0:
        return ""
    ratio = min(mbps / max_mbps, 1.0)
    filled = int(ratio * width)
    return "█" * filled + "░" * (width - filled)


def save_csv(history, csv_file):
    with open(csv_file, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["second", "mbps", "pps", "bytes", "packets"])
        writer.writeheader()
        for h in history:
            writer.writerow(h)
    print(f"[*] CSV saved to: {csv_file}")


def clean_brackets(addr: str) -> str:
    """Strip [ ] if present, e.g. [2001:db8::1] -> 2001:db8::1. Keep %zone."""
    addr = addr.strip()
    if addr.startswith("["):
        end = addr.find("]")
        if end != -1:
            return addr[1:end]
    return addr


def zone_to_scope(zone: str) -> int:
    """Convert interface name or numeric zone to scope_id."""
    if not zone:
        return 0
    try:
        return socket.if_nametoindex(zone)
    except OSError:
        try:
            return int(zone)
        except ValueError:
            raise ValueError(f"Interface/zone '{zone}' not found")


def is_ipv6_literal(s: str) -> bool:
    return ":" in s


def resolve_target(target_str: str, port: int, flow_label: int, interface: str, family: str):
    """
    Returns (sockaddr, family_int, display_addr, scope_id, is_ipv6)
    sockaddr is (addr, port) for IPv4 or (addr, port, flowinfo, scope_id) for IPv6.
    """
    raw = clean_brackets(target_str)
    fam_norm = family.lower()

    # --- Decide family ---
    # Explicit force
    if fam_norm in ("ipv6", "6"):
        want_v6 = True
    elif fam_norm in ("ipv4", "4"):
        want_v6 = False
    else:  # auto
        if raw.startswith("[") or ":" in raw:
            want_v6 = True
        elif "." in raw and not any(c.isalpha() for c in raw.replace(".", "")):
            # Looks like IPv4 literal 192.168.1.10
            want_v6 = False
        else:
            # Hostname - resolve with getaddrinfo AF_UNSPEC, prefer IPv6 if available
            try:
                infos = socket.getaddrinfo(raw, port, socket.AF_UNSPEC, socket.SOCK_DGRAM)
            except socket.gaierror as e:
                raise ValueError(f"Cannot resolve host '{raw}': {e}")
            # Prefer IPv6
            v6 = [i for i in infos if i[0] == socket.AF_INET6]
            v4 = [i for i in infos if i[0] == socket.AF_INET]
            if v6:
                sockaddr = v6[0][4]
                return sockaddr, socket.AF_INET6, sockaddr[0], sockaddr[3], True
            elif v4:
                sockaddr = v4[0][4]
                return sockaddr, socket.AF_INET, sockaddr[0], 0, False
            else:
                raise ValueError(f"No IPv4/IPv6 address for '{raw}'")

    if want_v6:
        # --- IPv6 path ---
        if "%" in raw:
            addr_part, zone = raw.split("%", 1)
        else:
            addr_part, zone = raw, interface
        scope_id = zone_to_scope(zone) if zone else 0
        try:
            socket.inet_pton(socket.AF_INET6, addr_part)
            addr = addr_part
        except OSError:
            # Hostname forced to IPv6
            infos = socket.getaddrinfo(addr_part, port, socket.AF_INET6, socket.SOCK_DGRAM)
            if not infos:
                raise ValueError(f"Cannot resolve IPv6 host '{addr_part}'")
            sockaddr = infos[0][4]
            addr = sockaddr[0]
            if scope_id == 0:
                scope_id = sockaddr[3]
        flowinfo = flow_label & 0xFFFFF
        sockaddr = (addr, port, flowinfo, scope_id)
        return sockaddr, socket.AF_INET6, addr, scope_id, True
    else:
        # --- IPv4 path ---
        addr_part = raw
        # Strip %zone if someone accidentally passes it for IPv4 - ignore
        if "%" in addr_part:
            addr_part = addr_part.split("%", 1)[0]
        try:
            socket.inet_pton(socket.AF_INET, addr_part)
            addr = addr_part
        except OSError:
            infos = socket.getaddrinfo(addr_part, port, socket.AF_INET, socket.SOCK_DGRAM)
            if not infos:
                raise ValueError(f"Cannot resolve IPv4 host '{addr_part}'")
            sockaddr = infos[0][4]
            addr = sockaddr[0]
        sockaddr = (addr, port)
        return sockaddr, socket.AF_INET, addr, 0, False


def resolve_source(source_str: str, interface: str, target_is_v6: bool):
    """Return bind sockaddr or None. Auto-detect family from source string."""
    if not source_str:
        return None, None
    raw = clean_brackets(source_str)
    if ":" in raw:
        # IPv6 source
        if "%" in raw:
            addr_part, zone = raw.split("%", 1)
        else:
            addr_part, zone = raw, interface
        scope_id = zone_to_scope(zone) if zone else 0
        socket.inet_pton(socket.AF_INET6, addr_part)
        return (addr_part, 0, 0, scope_id), socket.AF_INET6
    else:
        addr_part = raw.split("%", 1)[0]
        socket.inet_pton(socket.AF_INET, addr_part)
        return (addr_part, 0), socket.AF_INET


def main():
    args = parse_args()
    if not args.no_banner:
        print_banner()

    # Aliases: --hop-limit overrides --ttl, --tclass overrides --tos
    ttl = args.hop_limit if args.hop_limit is not None else args.ttl
    tos = args.tclass if args.tclass is not None else args.tos

    if not (0 <= ttl <= 255):
        print(f"[!] TTL / Hop Limit must be 0-255, got {ttl}")
        sys.exit(1)
    if not (0 <= tos <= 255):
        print(f"[!] TOS / Traffic Class must be 0-255, got {tos}")
        sys.exit(1)
    if not (0 <= args.flow_label <= 1048575):
        print(f"[!] Flow Label must be 0-1048575, got {args.flow_label}")
        sys.exit(1)

    size = min(max(args.size, 8), 65507)
    stat_interval = max(args.stat_interval, 0.1)

    # Resolve target (auto-detect IPv4/IPv6)
    try:
        target_sockaddr, fam, target_addr, target_scope, is_v6 = resolve_target(args.target, args.port, args.flow_label, args.interface, args.family)
    except Exception as e:
        print(f"[!] Invalid target '{args.target}': {e}")
        sys.exit(1)

    # Socket creation per family
    try:
        sock = socket.socket(fam, socket.SOCK_DGRAM)
    except OSError as e:
        fam_name = "IPv6" if is_v6 else "IPv4"
        print(f"[!] Cannot create {fam_name} socket (is {fam_name} enabled?): {e}")
        sys.exit(1)

    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if is_v6:
        # IPv6: Hop Limit + Traffic Class
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_UNICAST_HOPS, ttl)
        if tos:
            try:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_TCLASS, tos)
            except OSError as e:
                print(f"[!] Warning: cannot set TCLASS: {e}")
    else:
        # IPv4: TTL + TOS
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
        if tos:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, tos)

    # Optional source bind
    if args.source:
        try:
            src_sockaddr, src_fam = resolve_source(args.source, args.interface, is_v6)
            if src_fam != fam:
                print(f"[!] Warning: source family ({'IPv6' if src_fam == socket.AF_INET6 else 'IPv4'}) differs from target family ({'IPv6' if is_v6 else 'IPv4'})")
            sock.bind(src_sockaddr)
        except Exception as e:
            print(f"[!] Invalid source '{args.source}': {e}")
            sock.close()
            sys.exit(1)

    target = target_sockaddr
    fam_label = "IPv6" if is_v6 else "IPv4"

    # Determine inter-packet interval
    if args.flood or (args.rate == 0 and args.pps == 0):
        interval = 0.0
    elif args.pps > 0:
        interval = 1.0 / args.pps
    else:
        # Mbps -> interval per packet
        interval = (size * 8) / (args.rate * 1_000_000)

    seq = 0
    sent_bytes = 0
    sent_pkts = 0
    t0 = time.perf_counter()
    next_send = t0

    # Per-second tracking
    history = []
    sec_bytes = 0
    sec_pkts = 0
    sec_start = t0
    sec_num = 1
    next_stat = t0 + stat_interval
    peak_mbps = args.rate if args.rate > 0 else 0.0  # for bar scaling

    if is_v6:
        display_target = f"[{target_addr}]"
        if target_scope:
            try:
                ifname = socket.if_indextoname(target_scope)
                display_target += f"%{ifname}"
            except OSError:
                display_target += f"%{target_scope}"
    else:
        display_target = target_addr

    print(f"[+] Target {display_target}:{args.port} [{fam_label}] | size={size}B | "
          f"mode={'flood' if interval == 0 else f'interval={interval*1e6:.1f}us'} | duration={args.duration}s")
    if is_v6:
        print(f"[+] HopLimit={ttl} | TCLASS={tos} | FlowLabel={args.flow_label} | Source={args.source or 'auto'}")
    else:
        print(f"[+] TTL={ttl} | TOS={tos} | Source={args.source or 'auto'}")
    print(f"[+] Live per-second graph (interval={stat_interval}s, bar scaled to peak/target)")
    print(f"{'Time':>6} | {'Mbps':>8} | {'pps':>8} | Graph")
    print("-" * (28 + args.bar_width))

    try:
        while True:
            elapsed = time.perf_counter() - t0
            if elapsed >= args.duration:
                break

            sock.sendto(make_payload(size, seq), target)
            sent_pkts += 1
            sent_bytes += size
            sec_pkts += 1
            sec_bytes += size
            seq = (seq + 1) & 0xFFFFFFFF

            # --- Per-second report ---
            now = time.perf_counter()
            if now >= next_stat:
                window = now - sec_start
                if window > 0 and sec_pkts > 0:
                    mbps_sec = (sec_bytes * 8) / window / 1e6
                    pps_sec = sec_pkts / window
                    peak_mbps = max(peak_mbps, mbps_sec)
                    bar = draw_bar(mbps_sec, peak_mbps, args.bar_width)
                    print(f"{sec_num*stat_interval:5.1f}s | {mbps_sec:8.2f} | {pps_sec:8.0f} | {bar} {mbps_sec:.1f} Mbps")
                    history.append({
                        "second": round(sec_num * stat_interval, 2),
                        "mbps": round(mbps_sec, 2),
                        "pps": round(pps_sec, 2),
                        "bytes": sec_bytes,
                        "packets": sec_pkts,
                    })
                # Reset for next interval
                sec_bytes = 0
                sec_pkts = 0
                sec_start = now
                sec_num += 1
                next_stat += stat_interval
                if next_stat < now:  # fell behind, resync
                    next_stat = now + stat_interval

            if interval > 0:
                next_send += interval
                delay = next_send - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                else:
                    # Falling behind: reschedule to avoid backlog buildup
                    next_send = time.perf_counter()
    except KeyboardInterrupt:
        print("\n[!] Interrupted by user (Ctrl+C)")
    finally:
        total = time.perf_counter() - t0
        sock.close()

        # Flush remaining partial interval (if test duration is not a multiple of stat_interval)
        if sec_pkts > 0:
            window = time.perf_counter() - sec_start
            if window > 0.05:
                mbps_sec = (sec_bytes * 8) / window / 1e6
                pps_sec = sec_pkts / window
                peak_mbps = max(peak_mbps, mbps_sec)
                bar = draw_bar(mbps_sec, peak_mbps, args.bar_width)
                print(f"{total:5.1f}s | {mbps_sec:8.2f} | {pps_sec:8.0f} | {bar} {mbps_sec:.1f} Mbps (partial)")
                history.append({
                    "second": round(total, 2),
                    "mbps": round(mbps_sec, 2),
                    "pps": round(pps_sec, 2),
                    "bytes": sec_bytes,
                    "packets": sec_pkts,
                })

        mbps_avg = (sent_bytes * 8) / total / 1e6 if total > 0 else 0
        pps_avg = sent_pkts / total if total > 0 else 0
        max_mbps = max([h["mbps"] for h in history], default=0)
        min_mbps = min([h["mbps"] for h in history], default=0)

        print("-" * (28 + args.bar_width))
        print(f"[*] Done: {sent_pkts} packets, {sent_bytes/1e6:.2f} MB in {total:.2f}s")
        print(f"[*] Avg: {mbps_avg:.2f} Mbps, {pps_avg:.0f} pps | "
              f"Per-second Min: {min_mbps:.2f} Mbps | Max: {max_mbps:.2f} Mbps")

        # Save CSV if requested
        if args.csv_file:
            try:
                save_csv(history, args.csv_file)
            except Exception as e:
                print(f"[!] Failed to save CSV: {e}")


if __name__ == "__main__":
    main()
