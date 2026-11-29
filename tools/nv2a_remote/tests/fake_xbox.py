"""In-process fake of the Xbox remote control server, used to test the host side without hardware.

PGRAPH is modeled as a dict; pushing a method stores each param at fake_address(method) (an arbitrary, fake
mapping) and also updates one of the NOISE registers to mimic hardware behavior.
"""

from __future__ import annotations

import socket
import struct
import threading

from nv2a_remote import protocol
from nv2a_remote.protocol import Command, PayloadReader, Status

PGRAPH_BASE = 0xFD400000
PGRAPH_SIZE = 0x2000
FAKE_STATE_BASE = 0xFD401000
NOISE_REGISTER = 0xFD400708
HANG_METHOD = 0x17FC


def fake_address(method: int) -> int:
    """Returns the fake PGRAPH register that holds the state for `method`."""
    return FAKE_STATE_BASE + (method % 0x1000)


class FakeXbox:
    def __init__(self):
        self.pgraph = {PGRAPH_BASE + i * 4: 0 for i in range(PGRAPH_SIZE // 4)}
        self.rdi = {}
        self.pushed: list[tuple[int, list[int]]] = []
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(1)
        self.port = self._listener.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def close(self):
        self._listener.close()

    def _serve(self):
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            with conn:
                while self._handle(conn):
                    pass

    @staticmethod
    def _recv(conn, size):
        data = bytearray()
        while len(data) < size:
            chunk = conn.recv(size - len(data))
            if not chunk:
                return None
            data += chunk
        return bytes(data)

    def _handle(self, conn) -> bool:
        header = self._recv(conn, protocol.HEADER_SIZE)
        if header is None:
            return False
        magic, command, _reserved, length = protocol.unpack_header(header)
        assert magic == protocol.MAGIC
        payload = self._recv(conn, length) if length else b""
        status, body = self._dispatch(command, PayloadReader(payload))
        conn.sendall(protocol.HEADER.pack(protocol.MAGIC, command, status, len(body)) + body)
        return command != Command.REBOOT

    def _apply(self, entries) -> bool:
        for method, params in entries:
            if method == HANG_METHOD:
                return False
            self.pushed.append((method, params))
            for i, param in enumerate(params):
                self.pgraph[fake_address(method + i * 4)] = param
                self.pgraph[NOISE_REGISTER] = param
                self.rdi[(0x14 << 16) + method + i * 4] = param
        return True

    @staticmethod
    def _read_entries(reader):
        entries = []
        for _ in range(reader.u32()):
            method = reader.u32()
            count = reader.u32()
            entries.append((method, reader.u32s(count)))
        return entries

    def _read_rdi(self, index, count):
        return [self.rdi.get(index + i * 4, 0) for i in range(count)]

    def _timeout(self, step):
        return Status.GPU_TIMEOUT, protocol.pack_u32s(step, 0x1, 0x100000)

    def _dispatch(self, command, reader):
        if command == Command.PING:
            return Status.OK, protocol.pack_u32s(1, PGRAPH_BASE, PGRAPH_SIZE) + b"fake_xbox"
        if command == Command.PUSH:
            reader.u32()
            if not self._apply(self._read_entries(reader)):
                return self._timeout(0)
            return Status.OK, b""
        if command == Command.PUSH_AND_DIFF:
            reader.u32()
            steps = [self._read_entries(reader) for _ in range(reader.u32())]
            ranges = [(reader.u32(), reader.u32()) for _ in range(reader.u32())]
            out = bytearray(protocol.pack_u32s(len(steps)))
            for step_index, step in enumerate(steps):
                rdi_before = [self._read_rdi(i, c) for i, c in ranges]
                before = dict(self.pgraph)
                if not self._apply(step):
                    return self._timeout(step_index)
                diffs = [(a, before[a], v) for a, v in sorted(self.pgraph.items()) if before[a] != v]
                out += protocol.pack_u32s(len(diffs))
                for diff in diffs:
                    out += protocol.pack_u32s(*diff)
                out += protocol.pack_u32s(len(ranges))
                for (index, count), rb in zip(ranges, rdi_before):
                    out += protocol.pack_u32s(index, count, *rb, *self._read_rdi(index, count))
            return Status.OK, bytes(out)
        if command == Command.READ_PGRAPH:
            values = [self.pgraph[PGRAPH_BASE + i * 4] for i in range(PGRAPH_SIZE // 4)]
            return Status.OK, protocol.pack_u32s(PGRAPH_BASE, PGRAPH_SIZE) + struct.pack(f"<{len(values)}I", *values)
        if command == Command.READ_RDI:
            index, count = reader.u32(), reader.u32()
            return Status.OK, protocol.pack_u32s(*self._read_rdi(index, count))
        if command == Command.READ_NV2A:
            offset, count = reader.u32(), reader.u32()
            if 0x400200 <= offset < 0x400400:
                return Status.ADDRESS_REJECTED, b""
            return Status.OK, protocol.pack_u32s(*range(offset, offset + count * 4, 4))
        if command == Command.REBOOT:
            return Status.OK, b""
        return Status.UNKNOWN_COMMAND, b""
