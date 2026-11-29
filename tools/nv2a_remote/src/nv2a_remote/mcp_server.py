"""MCP server that exposes the nxdk_nv2a_register_finder remote control mode to agents.

Run with `uv run nv2a-remote-mcp`. The Xbox address may be set with the NV2A_REMOTE_HOST and NV2A_REMOTE_PORT
environment variables or at runtime with the `connect` tool.
"""

from __future__ import annotations

import os
import threading
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from nv2a_remote import annotate, registers
from nv2a_remote.client import DEFAULT_PORT, MethodEntry, Nv2aRemoteClient

mcp = MCPServer(
    "nv2a-remote",
    instructions=(
        "Drives an original Xbox running nxdk_nv2a_register_finder in remote control mode. Push NV2A Kelvin "
        "(class 0x97) methods and observe which PGRAPH MMIO registers change. Methods may be given by name "
        "(e.g. NV097_SET_MATERIAL_ALPHA) or address. Numeric params are raw dwords unless the method spec sets "
        "floats=true, in which case every numeric param is converted to IEEE-754 float bits. Individual params may "
        "also be given as 'f:<value>' or '<value>f' strings (floats) or '0x...' strings (raw). JSON does not keep "
        "1.0 distinct from 1, so integral float values MUST use floats=true or the string form. The diff only reports "
        "changes, so apply a value that differs from the current state. This is real hardware: pushing methods "
        "that draw with invalid state, or reading unknown RDI selects or MMIO ranges, can hang the console."
    ),
)

Param = int | float | str


class MethodSpec(BaseModel):
    method: Annotated[int | str, Field(description="Method name (NV097_*) or address, e.g. 0x3B4")]
    params: Annotated[list[Param], Field(description="Parameters written to incrementing method addresses")]
    floats: Annotated[
        bool,
        Field(
            description=(
                "Convert every numeric param to IEEE-754 float bits. Required for integral floats such as 1.0, "
                "which JSON delivers as the integer 1. Strings ('0x...', 'f:0.5') are parsed as usual."
            )
        ),
    ] = False


class RdiRange(BaseModel):
    rdi_index: Annotated[int, Field(description="Value written to NV_PGRAPH_RDI_INDEX: (select << 16) | address")]
    count: Annotated[int, Field(description="Number of dwords to read")]


class _State:
    def __init__(self):
        self.lock = threading.Lock()
        self.host = os.environ.get("NV2A_REMOTE_HOST")
        self.port = int(os.environ.get("NV2A_REMOTE_PORT", DEFAULT_PORT))
        self.client: Nv2aRemoteClient | None = None

    def get_client(self) -> Nv2aRemoteClient:
        if not self.host:
            msg = "No Xbox configured. Call `connect` or set NV2A_REMOTE_HOST."
            raise RuntimeError(msg)
        if self.client is None:
            self.client = Nv2aRemoteClient(self.host, self.port)
        return self.client


_state = _State()


def _to_entries(methods: list[MethodSpec]) -> list[MethodEntry]:
    return [
        MethodEntry(
            registers.resolve_method(spec.method),
            [registers.parse_param(p, numbers_are_floats=spec.floats) for p in spec.params],
        )
        for spec in methods
    ]


def _describe_entries(entries: list[MethodEntry]) -> list[dict]:
    return [
        {
            "method": f"0x{e.method:04X}",
            "name": registers.method_name(e.method),
            "params": [f"0x{p:08X}" for p in e.params],
        }
        for e in entries
    ]


@mcp.tool()
def connect(host: str, port: int = DEFAULT_PORT) -> dict:
    """Sets the Xbox address and verifies the connection with a ping."""
    with _state.lock:
        if _state.client:
            _state.client.close()
            _state.client = None
        _state.host = host
        _state.port = port
        info = _state.get_client().ping()
    return {"host": host, "port": port, **info.__dict__}


@mcp.tool()
def xbox_info() -> dict:
    """Pings the Xbox and returns the protocol version and PGRAPH snapshot layout."""
    with _state.lock:
        info = _state.get_client().ping()
    return info.__dict__


@mcp.tool()
def push_methods(methods: list[MethodSpec], timeout_ms: int = 1000) -> dict:
    """Pushes methods without capturing a diff (e.g. to set up state) and waits for the GPU to go idle."""
    entries = _to_entries(methods)
    with _state.lock:
        _state.get_client().push(entries, timeout_ms=timeout_ms)
    return {"pushed": _describe_entries(entries)}


@mcp.tool()
def diff_methods(
    steps: Annotated[
        list[list[MethodSpec]],
        Field(description="Each step is a list of methods; PGRAPH is diffed across each step separately"),
    ],
    filter_noise: Annotated[
        bool, Field(description="Drop registers that track every method parameter (scripts/process_log.py SKIPLIST)")
    ] = True,
    rdi_ranges: Annotated[
        list[RdiRange] | None,
        Field(description="EXPERIMENTAL: RDI ranges captured before and after each step"),
    ] = None,
    timeout_ms: int = 1000,
) -> list[dict]:
    """Pushes each step in turn and returns the PGRAPH registers that changed across it.

    Each step is applied once; repeat a step to spot registers that change on their own.

    Each diff entry includes the old/new value, the changed bits and float interpretations, which helps tell a
    raw float from a converted (fixed point/truncated) encoding.
    """
    step_entries = [_to_entries(step) for step in steps]
    ranges = [(r.rdi_index, r.count) for r in (rdi_ranges or [])]
    with _state.lock:
        results = _state.get_client().push_and_diff(step_entries, ranges, timeout_ms=timeout_ms)

    ret = []
    for entries, result in zip(step_entries, results):
        diffs = []
        filtered = []
        for diff in result.diffs:
            if filter_noise and annotate.is_noise(diff.address, rdi_used=bool(ranges)):
                filtered.append(f"0x{diff.address:08X}")
                continue
            diffs.append(annotate.annotate_diff(diff))
        step = {"pushed": _describe_entries(entries), "diffs": diffs}
        if filtered:
            step["filtered_noise_registers"] = filtered
        if result.rdi:
            step["rdi"] = [annotate.annotate_rdi(c) for c in result.rdi]
        ret.append(step)
    return ret


@mcp.tool()
def read_pgraph(start: int = 0xFD400000, end: int = 0xFD402000, nonzero_only: bool = True) -> dict[str, str]:
    """Reads the PGRAPH snapshot and returns registers in [start, end). Unreadable registers read 0xBAD0BAD0."""
    with _state.lock:
        values = _state.get_client().read_pgraph()
    return {
        f"0x{address:08X}": f"0x{value:08X}"
        for address, value in values.items()
        if start <= address < end and (value or not nonzero_only)
    }


@mcp.tool()
def read_rdi(rdi_index: int, count: int) -> list[str]:
    """EXPERIMENTAL: reads dwords via NV_PGRAPH_RDI_INDEX/NV_PGRAPH_RDI_DATA.

    rdi_index is (select << 16) | byte_address. Known selects: 0x10 (transform program), 0x17 and 0xCC (vertex
    constants, components returned in w, z, y, x order). Unknown selects may hang the GPU.
    """
    with _state.lock:
        values = _state.get_client().read_rdi(rdi_index, count)
    return [f"0x{v:08X}" for v in values]


@mcp.tool()
def read_nv2a(offset: int, count: int) -> list[str]:
    """EXPERIMENTAL: reads NV2A MMIO dwords at 0xFD000000 + offset (e.g. 0x700000 for PRAMIN/RAMIN).

    PGRAPH 0x400200-0x4003FF and NV_PGRAPH_RDI_DATA are rejected; other unmapped ranges may hang the console.
    """
    with _state.lock:
        values = _state.get_client().read_nv2a(offset, count)
    return [f"0x{v:08X}" for v in values]


@mcp.tool()
def lookup_method(query: str) -> dict:
    """Finds NV097 method defines (from nxdk nv_regs.h and pbkitplusplus nxdk_ext.h) by name substring or address."""
    try:
        address = int(query, 0)
    except ValueError:
        return {name: f"0x{value:X}" for name, value in registers.find_methods(query).items()}
    return {"address": f"0x{address:04X}", "name": registers.method_name(address)}


@mcp.tool()
def convert_value(value: Param, as_float: bool = False) -> dict:
    """Shows a value as raw dword bits and as a float.

    Numbers are treated as raw bits unless as_float is true (JSON does not keep 1.0 distinct from 1). Strings may be
    '0x...' (bits) or 'f:<value>' (float).
    """
    bits = registers.parse_param(value, numbers_are_floats=as_float)
    return {"bits": f"0x{bits:08X}", "as_float": registers.bits_to_json_float(bits), "as_int": bits}


@mcp.tool()
def reboot_xbox() -> str:
    """Asks the Xbox to reboot, ending the remote control session."""
    with _state.lock:
        _state.get_client().reboot()
        _state.client = None
    return "Reboot requested"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
