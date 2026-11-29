"""Blocking TCP client for the nxdk_nv2a_register_finder remote control server."""

from __future__ import annotations

import socket
from dataclasses import dataclass, field

from nv2a_remote import protocol
from nv2a_remote.protocol import Command, PayloadReader, Status

DEFAULT_PORT = 7357


@dataclass
class MethodEntry:
    """A method push. Params are written to consecutive (incrementing) method addresses."""

    method: int
    params: list[int]


@dataclass
class ServerInfo:
    protocol_version: int
    pgraph_base: int
    pgraph_size: int
    name: str


@dataclass
class RegisterDiff:
    address: int
    old: int
    new: int


@dataclass
class RdiCapture:
    index: int
    before: list[int]
    after: list[int]


@dataclass
class StepResult:
    diffs: list[RegisterDiff] = field(default_factory=list)
    rdi: list[RdiCapture] = field(default_factory=list)


class RemoteError(Exception):
    def __init__(self, command: int, status: int, payload: bytes):
        try:
            status_name = Status(status).name
        except ValueError:
            status_name = f"UNKNOWN_STATUS_{status}"
        try:
            command_name = Command(command).name
        except ValueError:
            command_name = f"COMMAND_{command}"
        super().__init__(f"{command_name} failed with {status_name}")
        self.command = command
        self.status = status
        self.payload = payload


class GpuTimeoutError(RemoteError):
    """The GPU did not become idle. Carries the failing step and PGRAPH status registers."""

    def __init__(self, command: int, status: int, payload: bytes):
        super().__init__(command, status, payload)
        self.step = None
        self.pgraph_status = None
        self.pgraph_intr = None
        if len(payload) >= 12:
            reader = PayloadReader(payload)
            self.step, self.pgraph_status, self.pgraph_intr = reader.u32s(3)

    def __str__(self) -> str:
        if self.step is None:
            return super().__str__()
        return (
            f"{super().__str__()}: step {self.step}, NV_PGRAPH_STATUS=0x{self.pgraph_status:08X}, "
            f"NV_PGRAPH_INTR=0x{self.pgraph_intr:08X}"
        )


def _coerce_entries(entries) -> list[tuple[int, list[int]]]:
    ret = []
    for entry in entries:
        if isinstance(entry, MethodEntry):
            ret.append((entry.method, list(entry.params)))
        else:
            method, params = entry
            ret.append((method, list(params)))
    return ret


class Nv2aRemoteClient:
    """Speaks the remote control protocol over a single persistent TCP connection."""

    def __init__(self, host: str, port: int = DEFAULT_PORT, timeout: float = 30.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: socket.socket | None = None

    def __enter__(self) -> Nv2aRemoteClient:
        self.connect()
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def connect(self) -> None:
        if self._sock:
            return
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def close(self) -> None:
        if self._sock:
            self._sock.close()
            self._sock = None

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def _recv_exact(self, size: int) -> bytes:
        assert self._sock
        chunks = bytearray()
        while len(chunks) < size:
            chunk = self._sock.recv(size - len(chunks))
            if not chunk:
                self.close()
                msg = "Connection closed by server"
                raise ConnectionError(msg)
            chunks += chunk
        return bytes(chunks)

    def request(self, command: Command, payload: bytes = b"", *, timeout: float | None = None) -> bytes:
        """Sends a request and returns the response payload, raising RemoteError on failure."""
        if len(payload) > protocol.MAX_PAYLOAD_SIZE:
            msg = f"Payload too large ({len(payload)} bytes)"
            raise ValueError(msg)
        self.connect()
        assert self._sock
        effective_timeout = max(self.timeout, timeout) if timeout is not None else self.timeout
        if effective_timeout != self.timeout:
            self._sock.settimeout(effective_timeout)
        try:
            self._sock.sendall(protocol.pack_header(command, len(payload)) + payload)
            magic, resp_command, status, length = protocol.unpack_header(self._recv_exact(protocol.HEADER_SIZE))
            if magic != protocol.MAGIC or resp_command != command:
                self.close()
                msg = f"Bad response header magic=0x{magic:08X} command={resp_command}"
                raise ConnectionError(msg)
            if length > protocol.MAX_PAYLOAD_SIZE:
                self.close()
                msg = f"Response payload too large ({length} bytes)"
                raise ConnectionError(msg)
            body = self._recv_exact(length) if length else b""
        except OSError:
            self.close()
            raise
        finally:
            if self._sock and effective_timeout != self.timeout:
                self._sock.settimeout(self.timeout)

        if status == Status.GPU_TIMEOUT:
            raise GpuTimeoutError(command, status, body)
        if status != Status.OK:
            raise RemoteError(command, status, body)
        return body

    def ping(self) -> ServerInfo:
        reader = PayloadReader(self.request(Command.PING))
        version, base, size = reader.u32s(3)
        return ServerInfo(version, base, size, reader.rest().decode("utf-8", errors="replace"))

    def push(self, entries, timeout_ms: int = 1000) -> None:
        """Pushes methods and waits for the GPU to go idle."""
        payload = protocol.pack_u32s(timeout_ms) + protocol.pack_method_entries(_coerce_entries(entries))
        self.request(Command.PUSH, payload, timeout=(timeout_ms / 1000.0) * 2 + 5.0)

    def push_and_diff(self, steps, rdi_ranges=(), timeout_ms: int = 1000) -> list[StepResult]:
        """Pushes each step in turn, returning the PGRAPH diff (and optional RDI captures) across each step.

        :param steps: list of steps, each a list of MethodEntry or (method, params) tuples.
        :param rdi_ranges: (rdi_index, dword_count) tuples captured before and after each step.
        """
        payload = bytearray(protocol.pack_u32s(timeout_ms, len(steps)))
        for step in steps:
            payload += protocol.pack_method_entries(_coerce_entries(step))
        payload += protocol.pack_u32s(len(rdi_ranges))
        for index, count in rdi_ranges:
            payload += protocol.pack_u32s(index, count)

        socket_timeout = max(1, len(steps)) * (timeout_ms / 1000.0) * 2 + 5.0
        reader = PayloadReader(self.request(Command.PUSH_AND_DIFF, bytes(payload), timeout=socket_timeout))
        results = []
        for _ in range(reader.u32()):
            result = StepResult()
            for _ in range(reader.u32()):
                address, old, new = reader.u32s(3)
                result.diffs.append(RegisterDiff(address, old, new))
            for _ in range(reader.u32()):
                index = reader.u32()
                count = reader.u32()
                before = reader.u32s(count)
                after = reader.u32s(count)
                result.rdi.append(RdiCapture(index, before, after))
            results.append(result)
        return results

    def read_pgraph(self) -> dict[int, int]:
        """Returns a map of PGRAPH register address to value.

        Registers that cannot be read safely are reported as 0xBAD0BAD0.
        """
        reader = PayloadReader(self.request(Command.READ_PGRAPH))
        base = reader.u32()
        size = reader.u32()
        values = reader.u32s(size // 4)
        return {base + i * 4: value for i, value in enumerate(values)}

    def read_rdi(self, rdi_index: int, count: int) -> list[int]:
        """EXPERIMENTAL: reads `count` dwords via NV_PGRAPH_RDI_INDEX/DATA. Unknown selects may hang the GPU."""
        reader = PayloadReader(self.request(Command.READ_RDI, protocol.pack_u32s(rdi_index, count)))
        return reader.u32s(reader.remaining // 4)

    def read_nv2a(self, offset: int, count: int) -> list[int]:
        """EXPERIMENTAL: reads `count` dwords of NV2A MMIO at `offset` from 0xFD000000."""
        reader = PayloadReader(self.request(Command.READ_NV2A, protocol.pack_u32s(offset, count)))
        return reader.u32s(reader.remaining // 4)

    def reboot(self) -> None:
        self.request(Command.REBOOT)
        self.close()
