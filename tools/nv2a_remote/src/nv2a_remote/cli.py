"""Minimal command line front end for manual experiments.

Examples:
    nv2a-remote 192.168.1.50 ping
    nv2a-remote 192.168.1.50 diff NV097_SET_MATERIAL_ALPHA f:0.3
    nv2a-remote 192.168.1.50 push NV097_SET_LIGHT_TWO_SIDE_ENABLE 1
    nv2a-remote 192.168.1.50 read-rdi 0x170000 8
"""

from __future__ import annotations

import argparse
import json
import sys

from nv2a_remote import annotate, registers
from nv2a_remote.client import DEFAULT_PORT, MethodEntry, Nv2aRemoteClient


def _entry(args) -> MethodEntry:
    return MethodEntry(registers.resolve_method(args.method), [registers.parse_param(p) for p in args.params])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--timeout-ms", type=int, default=1000)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ping")
    for name in ("push", "diff"):
        cmd = sub.add_parser(name)
        cmd.add_argument("method")
        cmd.add_argument("params", nargs="+")
    sub.add_parser("read-pgraph")
    rdi = sub.add_parser("read-rdi")
    rdi.add_argument("index", type=lambda v: int(v, 0))
    rdi.add_argument("count", type=lambda v: int(v, 0))
    nv2a = sub.add_parser("read-nv2a")
    nv2a.add_argument("offset", type=lambda v: int(v, 0))
    nv2a.add_argument("count", type=lambda v: int(v, 0))
    sub.add_parser("reboot")

    args = parser.parse_args(argv)

    with Nv2aRemoteClient(args.host, args.port) as client:
        if args.command == "ping":
            print(json.dumps(client.ping().__dict__, indent=2))
        elif args.command == "push":
            client.push([_entry(args)], timeout_ms=args.timeout_ms)
        elif args.command == "diff":
            (result,) = client.push_and_diff([[_entry(args)]], timeout_ms=args.timeout_ms)
            diffs = [
                annotate.annotate_diff(d) for d in result.diffs if not annotate.is_noise(d.address, rdi_used=False)
            ]
            print(json.dumps(diffs, indent=2, allow_nan=False))
        elif args.command == "read-pgraph":
            for address, value in client.read_pgraph().items():
                print(f"0x{address:08X}: 0x{value:08X}")
        elif args.command == "read-rdi":
            for i, value in enumerate(client.read_rdi(args.index, args.count)):
                print(f"[{i}] 0x{value:08X}")
        elif args.command == "read-nv2a":
            for i, value in enumerate(client.read_nv2a(args.offset, args.count)):
                print(f"0x{0xFD000000 + args.offset + i * 4:08X}: 0x{value:08X}")
        elif args.command == "reboot":
            client.reboot()
    return 0


if __name__ == "__main__":
    sys.exit(main())
