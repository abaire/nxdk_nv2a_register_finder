"""Wire protocol shared with src/remote/remote_protocol.h.

All integers are little endian.

Request:  u32 magic, u16 command, u16 reserved (0), u32 payload_length, payload
Response: u32 magic, u16 command, u16 status,       u32 payload_length, payload
"""

from __future__ import annotations

import enum
import struct

MAGIC = 0x5232564E
PROTOCOL_VERSION = 1
HEADER = struct.Struct("<IHHI")
HEADER_SIZE = HEADER.size
MAX_PAYLOAD_SIZE = 1024 * 1024
MAX_METHOD_PARAMS = 2047
MAX_READ_DWORDS = 0x4000
MAX_METHOD = 0x1FFC


class Command(enum.IntEnum):
    PING = 1
    PUSH = 2
    PUSH_AND_DIFF = 3
    READ_PGRAPH = 4
    READ_RDI = 5
    READ_NV2A = 6
    REBOOT = 7


class Status(enum.IntEnum):
    OK = 0
    BAD_REQUEST = 1
    UNKNOWN_COMMAND = 2
    GPU_TIMEOUT = 3
    ADDRESS_REJECTED = 4
    TOO_LARGE = 5


def pack_header(command: int, payload_length: int, status_or_reserved: int = 0) -> bytes:
    return HEADER.pack(MAGIC, command, status_or_reserved, payload_length)


def unpack_header(data: bytes) -> tuple[int, int, int, int]:
    """Returns (magic, command, status, payload_length)."""
    return HEADER.unpack(data)


def pack_u32s(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}I", *values)


def pack_method_entries(entries: list[tuple[int, list[int]]]) -> bytes:
    """Encodes `u32 entry_count` followed by `{u32 method, u32 param_count, u32 params[]}` per entry."""
    out = bytearray(pack_u32s(len(entries)))
    for method, params in entries:
        if method & 0x3 or method < 0 or method > MAX_METHOD:
            msg = f"Invalid method address 0x{method:X}"
            raise ValueError(msg)
        if not params or len(params) > MAX_METHOD_PARAMS:
            msg = f"Method 0x{method:X} must have between 1 and {MAX_METHOD_PARAMS} params"
            raise ValueError(msg)
        if method + (len(params) - 1) * 4 > MAX_METHOD:
            msg = f"Method 0x{method:X} with {len(params)} params runs past the end of the method space"
            raise ValueError(msg)
        out += pack_u32s(method, len(params))
        out += pack_u32s(*(p & 0xFFFFFFFF for p in params))
    return bytes(out)


class PayloadReader:
    """Sequential little endian reader over a response payload."""

    def __init__(self, data: bytes):
        self._data = data
        self._offset = 0

    def u32(self) -> int:
        (value,) = struct.unpack_from("<I", self._data, self._offset)
        self._offset += 4
        return value

    def u32s(self, count: int) -> list[int]:
        values = list(struct.unpack_from(f"<{count}I", self._data, self._offset))
        self._offset += 4 * count
        return values

    def rest(self) -> bytes:
        ret = self._data[self._offset :]
        self._offset = len(self._data)
        return ret

    @property
    def remaining(self) -> int:
        return len(self._data) - self._offset
