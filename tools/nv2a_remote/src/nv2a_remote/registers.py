"""Register and method name helpers."""

from __future__ import annotations

import math
import os
import re
import struct
from functools import lru_cache
from pathlib import Path

# Mirrors SKIPLIST in scripts/process_log.py: these addresses appear to track the
# most recent method parameter regardless of the method.
NOISE_REGISTERS = {
    0xFD400708,
    0xFD40070C,
    0xFD400748,
    0xFD400768,
    0xFD40076C,
    0xFD401708,
    0xFD40170C,
    0xFD401748,
    0xFD401768,
    0xFD40176C,
}

# From kDiffBlacklist in src/pgraph_diff_token.cpp: "Value changes even when no pgraph commands are set".
NOISE_REGISTERS |= {0xFD400750, 0xFD401750}

# NV_PGRAPH_RDI_INDEX moves whenever RDI is read.
RDI_INDEX_REGISTER = 0xFD400750

# Mirrors KNOWN_REGISTERS in scripts/process_log.py.
KNOWN_REGISTERS = {
    0xFD400FC0: "NV_PGRAPH_CSV1_A",
    0xFD400FBC: "NV_PGRAPH_CSV1_B",
    0xFD400FB8: "NV_PGRAPH_CSV0_C",
    0xFD400FB4: "NV_PGRAPH_CSV0_D",
    0xFD400700: "NV_PGRAPH_STATUS",
    0xFD400750: "NV_PGRAPH_RDI_INDEX",
}

_REPO_ROOT = Path(__file__).resolve().parents[4]
_DEFAULT_HEADERS = (
    _REPO_ROOT / "third_party" / "nxdk" / "lib" / "pbkit" / "nv_regs.h",
    _REPO_ROOT / "third_party" / "pbkitplusplus" / "src" / "nxdk_ext.h",
)

# Matches both "#define NV097_FOO 0x123" and the indented nv_regs.h style "#   define NV097_FOO 0x123".
_DEFINE_RE = re.compile(r"^#(\s*)define\s+(NV097_\w+)\s+(0x[0-9a-fA-F]+|\d+)\b")


def header_paths() -> list[Path]:
    """Headers to scan for NV097 method names. Override with NV2A_METHOD_HEADERS (os.pathsep separated)."""
    override = os.environ.get("NV2A_METHOD_HEADERS")
    if override:
        return [Path(p) for p in override.split(os.pathsep) if p]
    return list(_DEFAULT_HEADERS)


@lru_cache(maxsize=1)
def _load_methods() -> tuple[dict[str, int], dict[int, str]]:
    by_name: dict[str, int] = {}
    by_address: dict[int, str] = {}
    for path in header_paths():
        if not path.is_file():
            continue
        is_nv_regs = path.name == "nv_regs.h"
        for line in path.read_text(errors="replace").splitlines():
            match = _DEFINE_RE.match(line)
            if not match:
                continue
            indent, name, value_str = match.groups()
            value = int(value_str, 0)
            if is_nv_regs:
                # In nv_regs.h methods are indented by 3 spaces and fields/values by more.
                is_method = len(indent) <= 3 and value <= 0x1FFC and not (value & 0x3)
            else:
                # Headers like nxdk_ext.h do not indent field/enum defines. Exclude names that extend a known method
                # prefix (e.g. NV097_SET_SWATH_WIDTH_V_04), except for *_BACK method counterparts.
                is_field = not name.endswith("_BACK") and any(name.startswith(f"{m}_") for m in by_name)
                is_method = not is_field and 0x100 <= value <= 0x1FFC and not (value & 0x3)
            if is_method:
                by_name.setdefault(name, value)
                by_address.setdefault(value, name)
    return by_name, by_address


def resolve_method(method: int | str) -> int:
    """Resolves a method name (e.g. "NV097_SET_MATERIAL_ALPHA") or number/hex string to an address."""
    if isinstance(method, int):
        return method
    text = method.strip()
    try:
        return int(text, 0)
    except ValueError:
        pass
    by_name, _ = _load_methods()
    if text in by_name:
        return by_name[text]
    msg = f"Unknown method '{method}'. Searched: {', '.join(str(p) for p in header_paths())}"
    raise ValueError(msg)


def method_name(address: int) -> str | None:
    """Returns the known name for a method address, if any."""
    _, by_address = _load_methods()
    return by_address.get(address)


def find_methods(substring: str, limit: int = 50) -> dict[str, int]:
    by_name, _ = _load_methods()
    needle = substring.upper()
    return dict(sorted((k, v) for k, v in by_name.items() if needle in k)[:limit])


def register_name(address: int) -> str | None:
    return KNOWN_REGISTERS.get(address)


def float_to_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def bits_to_float(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]


def bits_to_json_float(bits: int) -> float | str:
    """Interprets raw bits as an IEEE-754 float, returning 'NaN'/'Infinity'/'-Infinity' for non-finite values."""
    val = bits_to_float(bits)
    if math.isnan(val):
        return "NaN"
    if math.isinf(val):
        return "Infinity" if val > 0 else "-Infinity"
    return val


def parse_param(value: float | str, *, numbers_are_floats: bool = False) -> int:
    """Converts a parameter to a raw dword.

    - int: used as is (negative values are two's complement), or converted to float bits if numbers_are_floats.
    - float: converted to IEEE-754 single precision bits.
    - str: "0x..." / decimal integer, or "f:<float>" / "<float>f" for an explicit float.

    Callers receiving JSON should set numbers_are_floats for float methods since JSON (notably as serialized by
    JavaScript clients) does not keep 1.0 distinct from 1.
    """
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)) and numbers_are_floats:
        return float_to_bits(float(value))
    if isinstance(value, int):
        return value & 0xFFFFFFFF
    if isinstance(value, float):
        return float_to_bits(value)
    text = value.strip()
    lower = text.lower()
    if lower.startswith("f:"):
        return float_to_bits(float(text[2:]))
    if lower.endswith("f") and not lower.startswith("0x"):
        return float_to_bits(float(text[:-1]))
    try:
        return int(text, 0) & 0xFFFFFFFF
    except ValueError:
        return float_to_bits(float(text))
