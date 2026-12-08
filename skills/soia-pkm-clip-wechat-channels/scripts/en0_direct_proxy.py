#!/usr/bin/env python3
"""Minimal loopback-only HTTP/HTTPS CONNECT proxy bound to a physical NIC on macOS.

Prevents proxy loops when a local traffic router or virtual-NIC proxy routes selected
domestic video domains to a local capture proxy (default 127.0.0.1:2023), while
the capture proxy forwards upstream traffic through this relay (default 127.0.0.1:2024).
Listens strictly on 127.0.0.1.
"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import os
import socket
import struct
import sys
import time
from urllib.parse import urlsplit

IP_BOUND_IF = 25  # macOS <netinet/in.h>
DEFAULT_DNS = ("223.5.5.5", "119.29.29.29")


class DirectProxyConfig:
    def __init__(self, host: str, port: int, iface: str, dns_servers: tuple[str, ...]) -> None:
        self.host = host
        self.port = port
        self.iface = iface
        self.dns_servers = dns_servers
        self.if_index: int | None = None
        if sys.platform == "darwin" and iface:
            self.if_index = socket.if_nametoindex(iface)
        self.dns_cache: dict[str, tuple[float, list[str]]] = {}


def is_ipv4(host: str) -> bool:
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        return False


def resolve_a_via_iface(host: str, cfg: DirectProxyConfig) -> list[str]:
    if is_ipv4(host):
        return [host]
    now = time.monotonic()
    cached = cfg.dns_cache.get(host)
    if cached and cached[0] > now:
        return cached[1]

    if cfg.if_index is None:
        try:
            infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
            ips = list(dict.fromkeys(info[4][0] for info in infos if not info[4][0].startswith("198.18.")))
            if ips:
                cfg.dns_cache[host] = (now + 60.0, ips)
            return ips
        except OSError:
            return []

    tid = os.urandom(2)
    flags = b"\x01\x00"
    counts = b"\x00\x01\x00\x00\x00\x00\x00\x00"
    qname = b"".join(bytes([len(p)]) + p.encode("ascii") for p in host.strip(".").split(".")) + b"\x00"
    query = tid + flags + counts + qname + b"\x00\x01\x00\x01"

    for dns_ip in cfg.dns_servers:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, struct.pack("I", cfg.if_index))
            sock.settimeout(3.0)
            sock.sendto(query, (dns_ip, 53))
            resp, _ = sock.recvfrom(2048)
        except OSError:
            continue
        finally:
            sock.close()

        if len(resp) < len(query) or resp[:2] != tid:
            continue
        ancount = struct.unpack("!H", resp[6:8])[0]
        idx = len(query)
        ips: list[str] = []
        min_ttl = 60
        for _ in range(ancount):
            if idx >= len(resp):
                break
            if resp[idx] & 0xC0 == 0xC0:
                idx += 2
            else:
                while idx < len(resp) and resp[idx] != 0:
                    idx += resp[idx] + 1
                idx += 1
            if idx + 10 > len(resp):
                break
            rtype, _rclass, ttl, rdlen = struct.unpack("!HHIH", resp[idx : idx + 10])
            idx += 10
            if idx + rdlen > len(resp):
                break
            if rtype == 1 and rdlen == 4:
                ip = socket.inet_ntoa(resp[idx : idx + 4])
                if not ip.startswith("198.18."):
                    ips.append(ip)
                    min_ttl = min(min_ttl, max(30, min(ttl, 300)))
            idx += rdlen
        if ips:
            cfg.dns_cache[host] = (now + min_ttl, ips)
            return ips
    return []


async def connect_bound(
    host: str, port: int, cfg: DirectProxyConfig
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    loop = asyncio.get_running_loop()
    ips = await loop.run_in_executor(None, resolve_a_via_iface, host, cfg)
    if not ips:
        raise OSError(f"DNS resolve failed over {cfg.iface} for {host}")

    last_err: Exception | None = None
    for ip in ips[:3]:
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if cfg.if_index is not None:
                raw.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, struct.pack("I", cfg.if_index))
            raw.setblocking(False)
            await asyncio.wait_for(loop.sock_connect(raw, (ip, port)), timeout=8.0)
            return await asyncio.open_connection(sock=raw)
        except Exception as exc:
            last_err = exc
            try:
                raw.close()
            except OSError:
                pass
    raise last_err or OSError(f"Connect failed for {host}:{port}")


async def pipe_stream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle_client(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, cfg: DirectProxyConfig
) -> None:
    remote_writer: asyncio.StreamWriter | None = None
    try:
        header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15.0)
        lines = header_bytes.decode("latin1").split("\r\n")
        if not lines or not lines[0]:
            return
        parts = lines[0].split(" ")
        if len(parts) < 3:
            return
        method, target, version = parts[0], parts[1], parts[2]

        if method.upper() == "CONNECT":
            if ":" in target:
                host, port_s = target.rsplit(":", 1)
                port = int(port_s)
            else:
                host, port = target, 443
            remote_reader, remote_writer = await connect_bound(host, port, cfg)
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            await asyncio.gather(pipe_stream(reader, remote_writer), pipe_stream(remote_reader, writer))
        else:
            parsed = urlsplit(target)
            host = parsed.hostname
            port = parsed.port or 80
            if not host:
                for header in lines[1:]:
                    if header.lower().startswith("host:"):
                        hp = header.split(":", 1)[1].strip()
                        if ":" in hp:
                            host, port_s = hp.rsplit(":", 1)
                            port = int(port_s)
                        else:
                            host = hp
                        break
            if not host:
                writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                await writer.drain()
                return
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            new_req_line = f"{method} {path} {version}"
            fwd_headers = [new_req_line] + [
                h for h in lines[1:] if h and not h.lower().startswith("proxy-connection:")
            ]
            raw_head = ("\r\n".join(fwd_headers) + "\r\n\r\n").encode("latin1")
            remote_reader, remote_writer = await connect_bound(host, port, cfg)
            remote_writer.write(raw_head)
            await remote_writer.drain()
            await asyncio.gather(pipe_stream(reader, remote_writer), pipe_stream(remote_reader, writer))
    except Exception:
        try:
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            await writer.drain()
        except Exception:
            pass
    finally:
        for stream in (remote_writer, writer):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass


async def serve(cfg: DirectProxyConfig) -> None:
    server = await asyncio.start_server(
        lambda r, w: handle_client(r, w, cfg),
        cfg.host,
        cfg.port,
    )
    print(
        f"en0_direct_proxy listening on {cfg.host}:{cfg.port} "
        f"(iface={cfg.iface}, if_index={cfg.if_index})",
        flush=True,
    )
    async with server:
        await server.serve_forever()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("DIRECT_PROXY_PORT", "2024")))
    parser.add_argument("--iface", default=os.environ.get("DIRECT_IFACE", "en0"))
    parser.add_argument(
        "--dns",
        default=",".join(DEFAULT_DNS),
        help="Comma-separated IPv4 DNS servers queried directly over physical interface.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print("Refusing non-loopback bind host for safety.", file=sys.stderr)
        return 2
    dns_servers = tuple(item.strip() for item in args.dns.split(",") if item.strip()) or DEFAULT_DNS
    cfg = DirectProxyConfig(args.host, args.port, args.iface, dns_servers)
    try:
        asyncio.run(serve(cfg))
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
