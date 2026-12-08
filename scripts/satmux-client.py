#!/usr/bin/env python3
"""Run the upstream satmux client with two optional additions. The upstream code does not change.

satmuxctl starts this file; you can also run it by hand:

    SATMUX_PSK="$(cat .state/psk)" python3 -I scripts/satmux-client.py \
        --satmux vendor/satmux/satmux.py --host RELAY_IP --port 8444 \
        [--bind-interface en0] [--rotate-mb 2 --rotate-min 2] -- --carriers 12

1. --bind-interface pins the carrier sockets to one interface. If a full-tunnel VPN owns the
   default route, the carriers would ride inside the VPN and add its round trips. On macOS,
   IP_BOUND_IF pins a socket to one interface (like `curl --interface en0`). Only connections
   to the relay (host, port) are pinned.
2. --rotate-mb / --rotate-min replace a carrier when it is idle (no open streams) and it has
   carried that many MB, or it is that many minutes old. On a flight on 2026-12-08, satmux
   downloads fell from about 13 to about 1 Mbit/s after some minutes of use, while new direct
   connections stayed fast. New carriers can avoid that. Upstream opens a new carrier about
   1 s after one closes, and the other carriers carry the traffic in the meantime.
"""
import argparse
import asyncio
import importlib.util
import os
import socket
import sys
import time
import weakref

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


def install_rotation(mod, max_mb: float, max_min: float) -> None:
    """Close idle carriers that carried max_mb MB or are max_min minutes old. Upstream reconnects them."""
    live = weakref.WeakSet()
    orig_init, orig_record = mod.CarrierConn.__init__, mod.CarrierConn.record_bytes

    def init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        self.rot_bytes, self.rot_born = 0, time.monotonic()
        live.add(self)

    def record_bytes(self, n):
        self.rot_bytes = getattr(self, "rot_bytes", 0) + n
        orig_record(self, n)

    mod.CarrierConn.__init__, mod.CarrierConn.record_bytes = init, record_bytes

    async def monitor():
        while True:
            await asyncio.sleep(5)
            for cc in list(live):
                # A carrier with open streams is never closed: a download on it continues.
                if cc.is_server or not cc.alive or cc.streams:
                    continue
                age_min = (time.monotonic() - cc.rot_born) / 60
                if (max_mb and cc.rot_bytes >= max_mb * 1e6) or (max_min and age_min >= max_min):
                    cc.alive = False  # upstream pick_carrier() skips it from now on
                    try:
                        cc.writer.close()  # upstream maintain_carrier() opens a new one in about 1 s
                    except Exception:
                        pass
                    print(f"[satmux-client] rotated carrier #{cc.cid}: {cc.rot_bytes / 1e6:.1f} MB, "
                          f"{age_min:.1f} min", flush=True)
                    await asyncio.sleep(2)  # one carrier at a time

    real_run = asyncio.run

    def run(coro, **kwargs):
        async def with_monitor():
            asyncio.get_running_loop().create_task(monitor())
            return await coro
        return real_run(with_monitor(), **kwargs)

    asyncio.run = run


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--satmux", required=True, help="path to the upstream satmux.py")
    ap.add_argument("--host", required=True, help="relay IP address")
    ap.add_argument("--port", type=int, required=True, help="relay satmux port")
    ap.add_argument("--bind-interface", default="", help="pin carriers to this interface (for example en0)")
    ap.add_argument("--rotate-mb", type=float, default=0.0, help="replace an idle carrier after this many MB (0 = never)")
    ap.add_argument("--rotate-min", type=float, default=0.0,
                    help="replace an idle carrier after this many minutes (0 = never)")
    args, rest = ap.parse_known_args()
    if rest and rest[0] == "--":
        rest = rest[1:]
    if not os.environ.get("SATMUX_PSK"):
        sys.exit("SATMUX_PSK is not set")

    # Upstream creates the gh Unix socket, then chmods it to 0600. A 077 umask makes it
    # private from the start.
    os.umask(0o077)
    # Load upstream as a module (its main() runs only as __main__), so the patches can reach it.
    spec = importlib.util.spec_from_file_location("satmux_upstream", args.satmux)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if args.bind_interface:
        socket.if_nametoindex(args.bind_interface)  # fail early on a bad name
        install_pinning(args.host, args.port, args.bind_interface)
        print(f"[satmux-client] carriers pinned to interface {args.bind_interface}", flush=True)
    if args.rotate_mb or args.rotate_min:
        install_rotation(mod, args.rotate_mb, args.rotate_min)
        print(f"[satmux-client] idle carriers rotate after {args.rotate_mb:g} MB or {args.rotate_min:g} min", flush=True)

    sys.argv = [args.satmux, "client", "--host", args.host, "--port", str(args.port), *rest]
    mod.main()


if __name__ == "__main__":
    main()
