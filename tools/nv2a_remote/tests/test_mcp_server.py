from __future__ import annotations

import asyncio
import json

from fake_xbox import NOISE_REGISTER, fake_address

from nv2a_remote import annotate, mcp_server
from nv2a_remote.client import RegisterDiff


def test_tools_are_registered():
    tools = {tool.name for tool in asyncio.run(mcp_server.mcp.list_tools())}
    assert tools == {
        "connect",
        "xbox_info",
        "push_methods",
        "diff_methods",
        "read_pgraph",
        "read_rdi",
        "read_nv2a",
        "lookup_method",
        "convert_value",
        "reboot_xbox",
    }


def test_diff_methods_filters_noise_and_converts_floats(fake_xbox):
    mcp_server.connect("127.0.0.1", fake_xbox.port)
    try:
        steps = [[mcp_server.MethodSpec(method=0x3B4, params=[0.3])]]
        (step,) = mcp_server.diff_methods(steps)
        assert step["filtered_noise_registers"] == [f"0x{NOISE_REGISTER:08X}"]
        (diff,) = step["diffs"]
        assert diff["address"] == f"0x{fake_address(0x3B4):08X}"
        assert diff["new"] == "0x3E99999A"
        assert abs(diff["new_as_float"] - 0.3) < 1e-6

        (unfiltered,) = mcp_server.diff_methods(
            steps=[[mcp_server.MethodSpec(method=0x3B4, params=["f:0.5"])]], filter_noise=False
        )
        assert len(unfiltered["diffs"]) == 2
    finally:
        mcp_server._state.client.close()
        mcp_server._state.client = None
        mcp_server._state.host = None


def test_floats_flag_converts_integral_numbers(fake_xbox):
    mcp_server.connect("127.0.0.1", fake_xbox.port)
    try:
        (as_float,) = mcp_server.diff_methods([[mcp_server.MethodSpec(method=0x3B4, params=[1], floats=True)]])
        assert as_float["diffs"][0]["new"] == "0x3F800000"
        (raw,) = mcp_server.diff_methods([[mcp_server.MethodSpec(method=0x3B4, params=[1])]])
        assert raw["diffs"][0]["new"] == "0x00000001"
    finally:
        mcp_server._state.client.close()
        mcp_server._state.client = None
        mcp_server._state.host = None


def test_convert_value():
    assert mcp_server.convert_value(1)["bits"] == "0x00000001"
    assert mcp_server.convert_value(1, as_float=True)["bits"] == "0x3F800000"
    assert mcp_server.convert_value("f:-1")["bits"] == "0xBF800000"
    assert mcp_server.convert_value("0xFFFFFFFF")["as_float"] == "NaN"
    assert mcp_server.convert_value("0x7F800000")["as_float"] == "Infinity"
    assert mcp_server.convert_value("0xFF800000")["as_float"] == "-Infinity"
    json.dumps(mcp_server.convert_value("0xFFFFFFFF"), allow_nan=False)
    diff = annotate.annotate_diff(RegisterDiff(0xFD400FB8, 0xFFFFFFFF, 0x7F800000))
    assert diff["old_as_float"] == "NaN"
    assert diff["new_as_float"] == "Infinity"
    json.dumps(diff, allow_nan=False)
