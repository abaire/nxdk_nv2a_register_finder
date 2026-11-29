nxdk_nv2a_register_finder
====

Attempts to diff PGRAPH registers after sending pushbuffer commands.

## Usage

Tests will be executed automatically and results written to the Xbox harddrive
on completion.

## Remote control

A separate XBE, `nxdk_nv2a_register_finder_remote`, acts as a network server
that lets a host push arbitrary methods and get back the PGRAPH register diff.
This makes it possible to run experiments interactively (e.g., from an agent via
MCP) without rebuilding the XBE for each test. It does not run any of the batch
tests.

### Building the server

The server is built alongside the batch tests by the default build; no extra
CMake options are needed. Build the `nxdk_nv2a_register_finder_remote_xiso`
target to produce
`<build_dir>/xiso/nxdk_nv2a_register_finder_remote_xiso/nxdk_nv2a_register_finder_remote_xiso.iso`
(the bare XBE is staged in
`<build_dir>/xbe/nxdk_nv2a_register_finder_remote_xiso/default.xbe`, named after
the xiso target so tools that sync `xbe/<target name>` deploy the right XBE).

When launched, the Xbox brings up the network using the dashboard settings
(`NX_NET_AUTO`: DHCP or the manual IP configured in the dashboard), then shows
its IP address and port on screen and listens on TCP port `7357`. The port and
network mode are constants at the top of `src/remote/remote_main.cpp`. If the
network cannot be brought up, the `nxNetInit` error code is shown and the
program exits: `-2` means no DHCP lease was obtained within about 10 seconds,
and `-1` can mean the dashboard network configuration could not be read
(`NX_NET_AUTO` does not fall back to DHCP; set `kNetworkMode` to `NX_NET_DHCP`
in that case). When running under xemu with user mode (NAT) networking, forward
TCP port `7357` to the guest.

### Protocol

Length-prefixed binary over TCP; all integers are little endian u32 unless
noted. One request is handled at a time, and the connection stays open across
requests.

| Field | Request | Response |
|---|---|---|
| u32 | magic `0x5232564E` | magic `0x5232564E` |
| u16 | command | command (echoed) |
| u16 | reserved (0) | status |
| u32 | payload length | payload length |

Status: 0 `OK`, 1 `BAD_REQUEST`, 2 `UNKNOWN_COMMAND`, 3 `GPU_TIMEOUT`,
4 `ADDRESS_REJECTED`, 5 `TOO_LARGE`. Payloads are limited to 1 MiB.

A method entry is `method, param_count, params[param_count]`. The params are
written to incrementing method addresses on the 3D subchannel (so `0x17A0` with
3 params sets `0x17A0`, `0x17A4` and `0x17A8`). A method list is
`entry_count, entries[]`.

| Command | Request payload | Response payload |
|---|---|---|
| 1 `PING` | - | `version, pgraph_base, pgraph_size`, then an ASCII name |
| 2 `PUSH` | `timeout_ms`, method list | - |
| 3 `PUSH_AND_DIFF` | `timeout_ms, step_count`, `step_count` method lists, `rdi_range_count`, `{rdi_index, count}[]` | `step_count`, then per step: `diff_count, {address, old, new}[]`, `rdi_range_count, {rdi_index, count, before[count], after[count]}[]` |
| 4 `READ_PGRAPH` | - | `base, size`, then `size` bytes of PGRAPH (unreadable registers read `0xBAD0BAD0`) |
| 5 `READ_RDI` | `rdi_index, count` | `count` dwords read via `NV_PGRAPH_RDI_INDEX`/`NV_PGRAPH_RDI_DATA` |
| 6 `READ_NV2A` | `offset, count` | `count` dwords at `0xFD000000 + offset` |
| 7 `REBOOT` | - | - (the Xbox then reboots) |

`PUSH_AND_DIFF` waits for the GPU to go idle, reads the requested RDI ranges,
captures PGRAPH, pushes the step, waits again, captures PGRAPH, then reads the
RDI ranges again. Each step is diffed separately. If the GPU does not go idle
within `timeout_ms`, the response has status `GPU_TIMEOUT` and the payload
`failed_step, NV_PGRAPH_STATUS, NV_PGRAPH_INTR`.

`READ_NV2A` rejects PGRAPH `0x400200`-`0x4003FF` (reads there hang the Xbox)
and `NV_PGRAPH_RDI_DATA`. Other unmapped ranges, unknown RDI selects and
methods that draw with invalid state may still hang the console.

### Host client and MCP server

`tools/nv2a_remote` is a [uv](https://docs.astral.sh/uv/) project containing a
Python client (`nv2a_remote.client.Nv2aRemoteClient`), a small CLI, and an MCP
server built on the official `mcp` SDK.

```shell
cd tools/nv2a_remote
uv run nv2a-remote <xbox_ip> ping
uv run nv2a-remote <xbox_ip> diff NV097_SET_MATERIAL_ALPHA f:0.3
uv run --group dev pytest   # Tests against a fake Xbox, no hardware needed.
```

Method names are resolved from `third_party/nxdk/lib/pbkit/nv_regs.h` and
`third_party/pbkitplusplus/src/nxdk_ext.h` (override with
`NV2A_METHOD_HEADERS`). In the CLI, `0x...`/integer params are raw dwords and
decimal or `f:<value>`/`<value>f` params are float bits. In MCP tools, numbers
are raw dwords unless the method spec sets `"floats": true`; JSON does not keep
`1.0` distinct from `1`, so integral float values must use `floats` or the
`f:` string form.

To register the MCP server with an MCP client (e.g., Claude Code's
`.mcp.json`):

```json
{
  "mcpServers": {
    "nv2a-remote": {
      "command": "uv",
      "args": ["run", "--project", "<path_to_this_repo>/tools/nv2a_remote", "nv2a-remote-mcp"],
      "env": {"NV2A_REMOTE_HOST": "<xbox_ip>"}
    }
  }
}
```

MCP tools:

* `connect(host, port)` - set the Xbox address (or use `NV2A_REMOTE_HOST`/`NV2A_REMOTE_PORT`).
* `xbox_info()` - ping.
* `push_methods(methods)` - push methods without diffing, e.g., to set up state.
* `diff_methods(steps, filter_noise, rdi_ranges)` - push each step and return
  the annotated PGRAPH diff (old/new, changed bits, float interpretations,
  known register names). `filter_noise` drops the registers in
  `scripts/process_log.py`'s `SKIPLIST`.
* `read_pgraph(start, end, nonzero_only)` - PGRAPH snapshot.
* `read_rdi(rdi_index, count)` - experimental RDI read.
* `read_nv2a(offset, count)` - experimental NV2A MMIO read (e.g., `0x700000` for RAMIN).
* `lookup_method(query)` - find method defines by name or address.
* `convert_value(value)` - float/bits conversion.
* `reboot_xbox()` - end the session.

## Build prerequisites

This test suite requires some modifications to the pbkit used by the nxdk in order to operate.

To facilitate this, the nxdk is included as a submodule of this project, referencing the
`nxdk_pgraph_tester` branch from https://github.com/abaire/nxdk.

This project should be cloned with the `--recursive` flag to pull the submodules and their submodules,
after the fact this can be achieved via `git submodule update --init --recursive`.

As of July 2023, the nxdk's CMake implementation requires bootstrapping before it may be used. To facilitate this, run
the `prewarm-nxdk.sh` script from this project's root directory. It will navigate into the `nxdk` subdir and build all
of the sample projects, triggering the creation of the `nxdk` libraries needed for the toolchain and for this project.

### Building with CLion

The CMake target can be configured to use the toolchain from the nxdk:

* CMake options

  `-DCMAKE_TOOLCHAIN_FILE=<absolute_path_to_this_project>/third_party/nxdk/share/toolchain-nxdk.cmake`

* Environment

  `NXDK_DIR=<absolute_path_to_this_project>/third_party/nxdk`

On macOS you may also have to modify `PATH` in the `Environment` section such that a homebrew version of LLVM
is preferred over Xcode's (to supply `dlltool`).

#### Example settings

Assuming that this project has been checked out at `/development/nxdk_nv2a_register_finder`:

* CMake options: `-DCMAKE_TOOLCHAIN_FILE=/development/nxdk_nv2a_register_finder/third_party/nxdk/share/toolchain-nxdk.cmake`
* Environment: `NXDK_DIR=/development/nxdk_nv2a_register_finder/third_party/nxdk`

## Running with CLion

## Deploying with [xbdm_gdb_bridge](https://github.com/abaire/xbdm_gdb_bridge)

To create a launch configuration that deploys the devhost to an XBDM-enabled XBOX (devkit) with debugging enabled:

1. Upload the full set of resource files to the XBOX

   This can be done with [xbdm_gdb_bridge binary](https://github.com/abaire/xbdm_gdb_bridge) and a `CMake Application`
   target.
    1. Create a new `CMake Application` target
    2. Set `Target` to `nxdk_nv2a_register_finder_xiso`
    3. Set `Executable` to the full path to the [xbdm_gdb_bridge binary](https://github.com/abaire/xbdm_gdb_bridge)
       binary
    4. Set `Program arguments`
       to
       `<YOUR_XBOX_IP> -v3 -- mkdir e:\$CMakeCurrentTargetName$ && %syncdir $CMakeCurrentBuildDir$/xbe/$CMakeCurrentTargetName$ e:\$CMakeCurrentTargetName$ -f`
    5. Run the target. You will need to do this any time the resources are changed. The XBE can be uploaded as part of
       the debug step.

1. Create a new `Embedded GDB Server` run config.
    1. Set the "Target" to `nxdk_nv2a_register_finder`
    1. Set the "Executable binary" to `nxdk_nv2a_register_finder`
    1. Set "Download executable" to `Never`
    1. Set "'target remote' args" to `localhost:1999`
    1. Set "GDB Server" to the full path to the [xbdm_gdb_bridge binary](https://github.com/abaire/xbdm_gdb_bridge)
       binary
    1. Set "GDB Server args"
       to `<YOUR_XBOX_IP> -s -- gdb :1999 e:\$CMakeCurrentTargetName$`
    1. Under "Advanced GDB Server Options"
        1. Set "Reset command" to `Never`
    1. Add a "Before launch" > "Run External tool" to copy the default.xbe to the XBOX:
        1. Set "Program" to the full path to the [xbdm_gdb_bridge binary](https://github.com/abaire/xbdm_gdb_bridge)
           binary
        2. Set "Arguments"
           to
           `<YOUR_XBOX_IP> -- mkdir e:\$CMakeCurrentTargetName$ && putfile $CMakeCurrentBuildDir$/xbe/nxdk_nv2a_register_finder_xiso/default.xbe e:\$CMakeCurrentTargetName$ -f`
        3. Uncheck "Synchronize files after execution"
