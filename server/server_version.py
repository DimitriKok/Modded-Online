"""Ask a Modded Online server which build it is running.

The server is half of this mod and a SEPARATE process, so updating your pack does
not update a server running somewhere else. Every server-side fix is then simply
absent while the client looks fine — which is exactly the kind of thing that
wastes an evening. This answers the question directly.

It opens a throwaway room (the only reply that carries the server's version is
`joined`), reads the version, and leaves again immediately so nothing is left
behind. It goes there and back the way the game does, so it also says whether a
game on this PC can reach that server. HOSTING.md has what to do if it cannot.

Usage:
    py server_version.py                      # the official server
    py server_version.py 127.0.0.1            # your own local one
    py server_version.py <host>:26100         # any other host and port

Exit code 0 means the server is as new as this copy of the mod or newer, 1 means
that it is older (or did not answer) — so it can be used in a script.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import socket
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
try:
    from server import SERVER_VERSION as LOCAL_VERSION
except Exception:                                   # pragma: no cover
    LOCAL_VERSION = None

PUBLIC_HOST = "129.213.14.228"      # keep in sync with PUBLIC_HOST in netCore.lua
DEFAULT_PORT = 26000


def ask(host: str, port: int, timeout: float = 3.0):
    """Open a room, read the server's version out of `joined`, then leave. OSError or UnicodeError: there is no way there."""
    cid = f"vercheck-{random.getrandbits(32):08x}"
    # the IPv4 address where there are both, as the game does it
    family, _, _, _, there = min(socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM), key=lambda at: at[0] != socket.AF_INET)
    sock = socket.socket(family, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    # port 0 = relay mode: the server answers whatever source address it sees, so
    # this works from behind NAT exactly like the game's bridge does
    hello = {"t": "create", "cid": cid, "name": "version check", "port": 0,
             "mod": "Modded Online", "modv": "version-check", "pv": 1}
    room = None
    try:
        for attempt in range(1, 4):
            sock.sendto(json.dumps(hello).encode(), there)
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                print(f"  attempt {attempt}: no reply after {timeout:.0f}s")
                continue
            except ConnectionResetError:  # Windows hands us the other machine's word for it
                print(f"  attempt {attempt}: nothing listens there")
                continue
            try:
                reply = json.loads(data.decode())
            except ValueError:
                continue
            if reply.get("t") != "joined":
                print(f"  unexpected reply: {reply}")
                continue
            room = reply.get("room")
            return reply.get("srv"), reply.get("pv"), room
        return None, None, None
    finally:
        if room is not None:
            # tidy up: don't leave a stray room sitting on a public server
            for _ in range(3):
                sock.sendto(json.dumps({"t": "leave", "room": room,
                                        "cid": cid}).encode(), there)
        sock.close()


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def main() -> int:
    parser = argparse.ArgumentParser(description="Asks a Modded Online server which build it is running.")
    parser.add_argument("server", nargs="?", default=PUBLIC_HOST, help="its address, with its port or without: relay.example.org:26100")
    parser.add_argument("port", nargs="?", type=int, help=f"if it is not in the address ({DEFAULT_PORT})")
    args = parser.parse_args()
    host, port = args.server.strip(), DEFAULT_PORT
    together = re.fullmatch(r"([^:]+):(\d+)", host)  # (an IPv6 address has more than one colon)
    if together:
        host, port = together[1], int(together[2])
    if args.port is not None:
        port = args.port
    if not 0 < port < 65536:
        parser.error(f"there is no port {port}")
    print(f"asking {host}, port {port}, which build it is running ...")
    try:
        version, protocol, room = ask(host, port)
    except (socket.gaierror, UnicodeError):
        print(f"\n[FAIL] Found no server called {host}. Are you online?")
        return 1
    except OSError as exc:
        print(f"\n[FAIL] This PC has no way there: {exc}")
        return 1

    if version is None and room is None:
        print("\n[FAIL] no usable reply.")
        print("  - is the server running, and reachable on that UDP port?")
        print("  - HOSTING.md, \"Nobody can connect\", goes through it step by step")
        return 1

    print(f"\n  server build : {version or 'it does not say, so it is an old one'}")
    print(f"  protocol     : {protocol}")
    print(f"  this pack    : {LOCAL_VERSION or 'unknown'}")

    if version is None or LOCAL_VERSION is not None and numbers(version) < numbers(LOCAL_VERSION):
        print("\n[STALE] The server is older than this pack. What is new here does not work there yet.")
        print("        HOSTING.md, \"Update\": copy the whole server folder onto that machine, and there")
        print("            sudo bash server/install.sh")
        print("        A server that somebody starts by hand has to be stopped and started again instead.")
        return 1
    if LOCAL_VERSION is not None and version != LOCAL_VERSION:
        print("\n[OK] The server is newer than this pack. It plays with older ones too.")
        return 0
    print("\n[OK] The server is running the same build as this pack.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
