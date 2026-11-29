#include "remote_command_handler.h"

#include <cstring>

namespace remote {

static constexpr char kServerName[] = "nxdk_nv2a_register_finder";

// Kelvin methods occupy 0x0000 - 0x1FFC.
static constexpr uint32_t kMaxMethod = 0x1FFC;

// Upper bound on the number of entries/steps/ranges in a single request, to
// bound memory use on the Xbox.
static constexpr uint32_t kMaxEntries = 4096;
static constexpr uint32_t kMaxSteps = 256;
static constexpr uint32_t kMaxRDIRanges = 16;

namespace {

struct RDIRange {
  uint32_t index;
  uint32_t count;
};

}  // namespace

bool ReadMethodEntries(Reader& reader, std::vector<MethodEntry>& entries) {
  uint32_t entry_count;
  if (!reader.ReadU32(entry_count) || entry_count > kMaxEntries) {
    return false;
  }

  entries.clear();
  entries.reserve(entry_count);
  for (uint32_t i = 0; i < entry_count; ++i) {
    MethodEntry entry;
    uint32_t param_count;
    if (!reader.ReadU32(entry.method) || !reader.ReadU32(param_count)) {
      return false;
    }
    if (entry.method & 0x03 || entry.method > kMaxMethod || !param_count || param_count > kMaxMethodParams ||
        entry.method + (param_count - 1) * 4 > kMaxMethod || reader.remaining() < param_count * 4) {
      return false;
    }
    entry.params.resize(param_count);
    for (auto& param : entry.params) {
      reader.ReadU32(param);
    }
    entries.push_back(std::move(entry));
  }

  return reader.ok();
}

static bool ReadRDIRanges(Reader& reader, std::vector<RDIRange>& ranges) {
  uint32_t range_count;
  if (!reader.ReadU32(range_count) || range_count > kMaxRDIRanges) {
    return false;
  }
  ranges.resize(range_count);
  for (auto& range : ranges) {
    if (!reader.ReadU32(range.index) || !reader.ReadU32(range.count)) {
      return false;
    }
    if (!range.count || range.count > kMaxReadDwords) {
      return false;
    }
  }
  return true;
}

Status RemoteCommandHandler::Handle(uint16_t command, const std::vector<uint8_t>& payload,
                                    std::vector<uint8_t>& response) {
  response.clear();
  Reader reader(payload.data(), payload.size());

  switch (command) {
    case CMD_PING:
      return HandlePing(response);
    case CMD_PUSH:
      return HandlePush(reader, response);
    case CMD_PUSH_AND_DIFF:
      return HandlePushAndDiff(reader, response);
    case CMD_READ_PGRAPH:
      return HandleReadPGRAPH(response);
    case CMD_READ_RDI:
      return HandleReadRDI(reader, response);
    case CMD_READ_NV2A:
      return HandleReadNV2A(reader, response);
    case CMD_REBOOT:
      reboot_requested_ = true;
      return STATUS_OK;
    default:
      return STATUS_UNKNOWN_COMMAND;
  }
}

Status RemoteCommandHandler::HandlePing(std::vector<uint8_t>& response) {
  Writer writer(response);
  writer.WriteU32(kProtocolVersion);
  writer.WriteU32(hardware_.PGRAPHSnapshotBase());
  writer.WriteU32(hardware_.PGRAPHSnapshotSize());
  writer.WriteBytes(kServerName, strlen(kServerName));
  return STATUS_OK;
}

void RemoteCommandHandler::WriteTimeout(uint32_t step, std::vector<uint8_t>& response) {
  uint32_t pgraph_status = 0;
  uint32_t pgraph_intr = 0;
  hardware_.ReadStatus(pgraph_status, pgraph_intr);

  response.clear();
  Writer writer(response);
  writer.WriteU32(step);
  writer.WriteU32(pgraph_status);
  writer.WriteU32(pgraph_intr);
}

Status RemoteCommandHandler::HandlePush(Reader& reader, std::vector<uint8_t>& response) {
  uint32_t timeout_milliseconds;
  std::vector<MethodEntry> entries;
  if (!reader.ReadU32(timeout_milliseconds) || !ReadMethodEntries(reader, entries) || reader.remaining()) {
    return STATUS_BAD_REQUEST;
  }

  if (!hardware_.WaitForIdle(timeout_milliseconds)) {
    WriteTimeout(0, response);
    return STATUS_GPU_TIMEOUT;
  }

  hardware_.Push(entries);
  if (!hardware_.WaitForIdle(timeout_milliseconds)) {
    WriteTimeout(0, response);
    return STATUS_GPU_TIMEOUT;
  }

  return STATUS_OK;
}

Status RemoteCommandHandler::HandlePushAndDiff(Reader& reader, std::vector<uint8_t>& response) {
  uint32_t timeout_milliseconds;
  uint32_t step_count;
  if (!reader.ReadU32(timeout_milliseconds) || !reader.ReadU32(step_count) || step_count > kMaxSteps) {
    return STATUS_BAD_REQUEST;
  }

  std::vector<std::vector<MethodEntry>> steps(step_count);
  for (auto& step : steps) {
    if (!ReadMethodEntries(reader, step)) {
      return STATUS_BAD_REQUEST;
    }
  }

  std::vector<RDIRange> rdi_ranges;
  if (!ReadRDIRanges(reader, rdi_ranges) || reader.remaining()) {
    return STATUS_BAD_REQUEST;
  }

  uint64_t rdi_bytes_per_step = 4;
  for (const auto& range : rdi_ranges) {
    rdi_bytes_per_step += 8 + static_cast<uint64_t>(range.count) * 8;
  }
  const uint64_t min_response_bytes = 4 + static_cast<uint64_t>(step_count) * (4 + rdi_bytes_per_step);
  if (min_response_bytes > kMaxPayloadSize) {
    return STATUS_TOO_LARGE;
  }

  const uint32_t snapshot_size = hardware_.PGRAPHSnapshotSize();
  const uint32_t snapshot_base = hardware_.PGRAPHSnapshotBase();
  std::vector<uint8_t> before(snapshot_size);
  std::vector<uint8_t> after(snapshot_size);

  std::vector<std::vector<uint32_t>> rdi_before(rdi_ranges.size());
  std::vector<std::vector<uint32_t>> rdi_after(rdi_ranges.size());
  for (size_t i = 0; i < rdi_ranges.size(); ++i) {
    rdi_before[i].resize(rdi_ranges[i].count);
    rdi_after[i].resize(rdi_ranges[i].count);
  }

  Writer writer(response);
  writer.WriteU32(step_count);

  for (uint32_t step_index = 0; step_index < step_count; ++step_index) {
    if (!hardware_.WaitForIdle(timeout_milliseconds)) {
      WriteTimeout(step_index, response);
      return STATUS_GPU_TIMEOUT;
    }

    // RDI is read before the PGRAPH capture on the way in and after it on the
    // way out so that NV_PGRAPH_RDI_INDEX is identical in both snapshots.
    for (size_t i = 0; i < rdi_ranges.size(); ++i) {
      hardware_.ReadRDI(rdi_ranges[i].index, rdi_ranges[i].count, rdi_before[i].data());
    }
    hardware_.CapturePGRAPH(before.data());

    hardware_.Push(steps[step_index]);
    if (!hardware_.WaitForIdle(timeout_milliseconds)) {
      WriteTimeout(step_index, response);
      return STATUS_GPU_TIMEOUT;
    }

    hardware_.CapturePGRAPH(after.data());
    for (size_t i = 0; i < rdi_ranges.size(); ++i) {
      hardware_.ReadRDI(rdi_ranges[i].index, rdi_ranges[i].count, rdi_after[i].data());
    }

    auto old_vals = reinterpret_cast<const uint32_t*>(before.data());
    auto new_vals = reinterpret_cast<const uint32_t*>(after.data());
    const uint32_t num_registers = snapshot_size / 4;

    uint32_t diff_count = 0;
    for (uint32_t i = 0; i < num_registers; ++i) {
      if (old_vals[i] != new_vals[i]) {
        ++diff_count;
      }
    }

    const uint64_t step_bytes = 4 + static_cast<uint64_t>(diff_count) * 12 + rdi_bytes_per_step;
    if (response.size() + step_bytes > kMaxPayloadSize) {
      response.clear();
      return STATUS_TOO_LARGE;
    }

    writer.WriteU32(diff_count);
    for (uint32_t i = 0; i < num_registers; ++i) {
      if (old_vals[i] != new_vals[i]) {
        writer.WriteU32(snapshot_base + i * 4);
        writer.WriteU32(old_vals[i]);
        writer.WriteU32(new_vals[i]);
      }
    }

    writer.WriteU32(rdi_ranges.size());
    for (size_t i = 0; i < rdi_ranges.size(); ++i) {
      writer.WriteU32(rdi_ranges[i].index);
      writer.WriteU32(rdi_ranges[i].count);
      for (auto value : rdi_before[i]) {
        writer.WriteU32(value);
      }
      for (auto value : rdi_after[i]) {
        writer.WriteU32(value);
      }
    }
  }

  return STATUS_OK;
}

Status RemoteCommandHandler::HandleReadPGRAPH(std::vector<uint8_t>& response) {
  if (!hardware_.WaitForIdle(1000)) {
    WriteTimeout(0, response);
    return STATUS_GPU_TIMEOUT;
  }

  const uint32_t snapshot_size = hardware_.PGRAPHSnapshotSize();
  std::vector<uint8_t> snapshot(snapshot_size);
  hardware_.CapturePGRAPH(snapshot.data());

  Writer writer(response);
  writer.WriteU32(hardware_.PGRAPHSnapshotBase());
  writer.WriteU32(snapshot_size);
  writer.WriteBytes(snapshot.data(), snapshot.size());
  return STATUS_OK;
}

Status RemoteCommandHandler::HandleReadRDI(Reader& reader, std::vector<uint8_t>& response) {
  uint32_t rdi_index;
  uint32_t count;
  if (!reader.ReadU32(rdi_index) || !reader.ReadU32(count) || reader.remaining() || !count) {
    return STATUS_BAD_REQUEST;
  }
  if (count > kMaxReadDwords) {
    return STATUS_TOO_LARGE;
  }

  if (!hardware_.WaitForIdle(1000)) {
    WriteTimeout(0, response);
    return STATUS_GPU_TIMEOUT;
  }

  std::vector<uint32_t> values(count);
  hardware_.ReadRDI(rdi_index, count, values.data());

  Writer writer(response);
  for (auto value : values) {
    writer.WriteU32(value);
  }
  return STATUS_OK;
}

Status RemoteCommandHandler::HandleReadNV2A(Reader& reader, std::vector<uint8_t>& response) {
  uint32_t offset;
  uint32_t count;
  if (!reader.ReadU32(offset) || !reader.ReadU32(count) || reader.remaining() || !count || (offset & 0x03)) {
    return STATUS_BAD_REQUEST;
  }
  if (count > kMaxReadDwords) {
    return STATUS_TOO_LARGE;
  }
  if (!hardware_.IsNV2AReadAllowed(offset, count)) {
    return STATUS_ADDRESS_REJECTED;
  }

  std::vector<uint32_t> values(count);
  hardware_.ReadNV2A(offset, count, values.data());

  Writer writer(response);
  for (auto value : values) {
    writer.WriteU32(value);
  }
  return STATUS_OK;
}

}  // namespace remote
