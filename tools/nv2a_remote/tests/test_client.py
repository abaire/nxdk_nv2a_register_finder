from __future__ import annotations

import pytest
from fake_xbox import HANG_METHOD, NOISE_REGISTER, fake_address

from nv2a_remote import protocol, registers
from nv2a_remote.client import GpuTimeoutError, MethodEntry, Nv2aRemoteClient, RemoteError


def test_ping(fake_xbox):
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        info = client.ping()
    assert info.protocol_version == protocol.PROTOCOL_VERSION
    assert info.pgraph_base == 0xFD400000
    assert info.pgraph_size == 0x2000
    assert info.name == "fake_xbox"


def test_push_and_diff_reports_changes_per_step(fake_xbox):
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        results = client.push_and_diff(
            [
                [MethodEntry(0x3B4, [registers.float_to_bits(0.3)])],
                [(0x3B4, [registers.float_to_bits(0.3)])],
                [(0x17A0, [1, 2, 3])],
            ]
        )

    assert len(results) == 3
    first = {d.address: (d.old, d.new) for d in results[0].diffs}
    assert first == {fake_address(0x3B4): (0, 0x3E99999A), NOISE_REGISTER: (0, 0x3E99999A)}
    assert results[1].diffs == []
    third = {d.address: d.new for d in results[2].diffs}
    assert third[fake_address(0x17A0)] == 1
    assert third[fake_address(0x17A4)] == 2
    assert third[fake_address(0x17A8)] == 3


def test_push_and_diff_captures_rdi(fake_xbox):
    index = (0x14 << 16) + 0x17B0
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        (result,) = client.push_and_diff([[(0x17B0, [7, 8])]], rdi_ranges=[(index, 3)])
    (capture,) = result.rdi
    assert capture.index == index
    assert capture.before == [0, 0, 0]
    assert capture.after == [7, 8, 0]


def test_push_then_read_pgraph(fake_xbox):
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        client.push([(0x17C4, [1])])
        values = client.read_pgraph()
    assert len(values) == 0x800
    assert values[fake_address(0x17C4)] == 1
    assert fake_xbox.pushed == [(0x17C4, [1])]


def test_gpu_timeout_is_reported(fake_xbox):
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        with pytest.raises(GpuTimeoutError) as exc_info:
            client.push_and_diff([[(0x3B4, [0])], [(HANG_METHOD, [0])]])
        # The connection remains usable after an error status.
        assert client.ping().name == "fake_xbox"
    assert exc_info.value.step == 1
    assert exc_info.value.pgraph_status == 0x1
    assert exc_info.value.pgraph_intr == 0x100000


def test_rejected_read(fake_xbox):
    with Nv2aRemoteClient("127.0.0.1", fake_xbox.port) as client:
        with pytest.raises(RemoteError) as exc_info:
            client.read_nv2a(0x400200, 1)
        assert client.read_nv2a(0x400000, 2) == [0x400000, 0x400004]
    assert exc_info.value.status == protocol.Status.ADDRESS_REJECTED


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ([(0x3B5, [0])], "Invalid method"),
        ([(0x3B4, [])], "between 1 and"),
        ([(0x1FFC, [0, 0])], "past the end"),
    ],
)
def test_invalid_entries_rejected_locally(entries, message):
    with pytest.raises(ValueError, match=message):
        protocol.pack_method_entries(entries)


def test_parse_param():
    assert registers.parse_param(1) == 1
    assert registers.parse_param(1.0) == 0x3F800000
    assert registers.parse_param(0.3) == 0x3E99999A
    assert registers.parse_param("0x3F000000") == 0x3F000000
    assert registers.parse_param("f:0.5") == 0x3F000000
    assert registers.parse_param("0.5f") == 0x3F000000
    assert registers.parse_param("-1.0") == 0xBF800000
    assert registers.parse_param(-1) == 0xFFFFFFFF
