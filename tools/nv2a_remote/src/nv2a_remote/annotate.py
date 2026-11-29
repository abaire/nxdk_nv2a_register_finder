"""Converts client results into JSON friendly, annotated structures."""

from __future__ import annotations

from nv2a_remote import registers
from nv2a_remote.client import RdiCapture, RegisterDiff


def _hex(value: int) -> str:
    return f"0x{value:08X}"


def annotate_diff(diff: RegisterDiff) -> dict:
    ret = {
        "address": _hex(diff.address),
        "old": _hex(diff.old),
        "new": _hex(diff.new),
        "changed_bits": _hex(diff.old ^ diff.new),
        "old_as_float": registers.bits_to_json_float(diff.old),
        "new_as_float": registers.bits_to_json_float(diff.new),
    }
    name = registers.register_name(diff.address)
    if name:
        ret["name"] = name
    return ret


def is_noise(address: int, *, rdi_used: bool) -> bool:
    if address in registers.NOISE_REGISTERS:
        return True
    return rdi_used and address == registers.RDI_INDEX_REGISTER


def annotate_rdi(capture: RdiCapture) -> dict:
    changes = [
        {"offset": i, "old": _hex(old), "new": _hex(new), "new_as_float": registers.bits_to_json_float(new)}
        for i, (old, new) in enumerate(zip(capture.before, capture.after))
        if old != new
    ]
    return {
        "rdi_index": _hex(capture.index),
        "count": len(capture.after),
        "after": [_hex(v) for v in capture.after],
        "changes": changes,
    }
