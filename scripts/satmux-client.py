#!/usr/bin/env python3
"""Run the upstream satmux client. Optionally pin its carrier sockets to one interface.

satmuxctl starts this file; you can also run it by hand:

    SATMUX_PSK="$(cat .state/psk)" python3 -I scripts/satmux-client.py \
        --satmux vendor/satmux/satmux.py --host RELAY_IP --port 8444 \
        [--bind-interface en0] -- --carriers 12

Why the pinning: if a full-tunnel VPN owns the default route, the carriers would ride
inside the VPN and add its round trips. On macOS, IP_BOUND_IF pins a socket to one
interface (like `curl --interface en0`). This wrapper replaces asyncio.open_connection so
that only connections to the relay (host, port) are pinned. The upstream code, the local
listeners and all other traffic do not change.
"""
import argparse
import asyncio
import os
import runpy
import socket
import sys

IP_BOUND_IF = 25  # <netinet/in.h> on Darwin
IPV6_BOUND_IF = 125  # <netinet6/in6.h> on Darwin


def pin_socket(sock: socket.socket, family: int, iface: str) -> None:
    if sys.platform == "darwin":
        index = socket.if_nametoindex(iface)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, IPV6_BOUND_IF, index)
        else:
            sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, index)
    elif hasattr(socket, "SO_BINDTODEVICE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode())
    else:
        raise OSError(f"interface pinning is not supported on {sys.platform}")


def install_pinning(server_host: str, server_port: int, iface: str) -> None:
    original = asyncio.open_connection

    async def open_connection(host=None, port=None, **kwargs):
        if host != server_host or port != server_port or kwargs.get("sock") is not None:
            return await original(host, port, **kwargs)
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        last_error: OSError = OSError(f"no address for {host}")
        for family, type_, proto, _, addr in infos:
            sock = socket.socket(family, type_, proto)
            try:
                pin_socket(sock, family, iface)
                sock.setblocking(False)
                await loop.sock_connect(sock, addr)
            except OSError as exc:
                sock.close()
                last_error = exc
                continue
            return await original(sock=sock, **kwargs)
        raise last_error

    asyncio.open_connection = open_connection


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--satmux", required=True, help="path to the upstream satmux.py")
    ap.add_argument("--host", required=True, help="relay IP address")
    ap.add_argument("--port", type=int, required=True, help="relay satmux port")
    ap.add_argument("--bind-interface", default="", help="pin carriers to this interface (for example en0)")
    args, rest = ap.parse_known_args()
    if rest and rest[0] == "--":
        rest = rest[1:]
    if not os.environ.get("SATMUX_PSK"):
        sys.exit("SATMUX_PSK is not set")

    # Upstream creates the gh Unix socket, then chmods it to 0600. A 077 umask makes it
    # private from the start.
    os.umask(0o077)
    if args.bind_interface:
        socket.if_nametoindex(args.bind_interface)  # fail early on a bad name
        install_pinning(args.host, args.port, args.bind_interface)
        print(f"[satmux-client] carriers pinned to interface {args.bind_interface}", flush=True)

    sys.argv = [args.satmux, "client", "--host", args.host, "--port", str(args.port), *rest]
    runpy.run_path(args.satmux, run_name="__main__")


if __name__ == "__main__":
    main()
