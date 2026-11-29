#include "nv2a_hardware.h"

#include <pbkit/pbkit.h>
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wmacro-redefined"
#include <windows.h>
#pragma clang diagnostic pop

#include "pbkit_ext.h"
#include "pushbuffer.h"

namespace remote {

// Size of the NV2A MMIO region.
static constexpr uint32_t kNV2ARegionSize = 0x01000000;

// Reads of PGRAPH 0x200-0x3FF are known to hang the Xbox (see
// pb_fetch_pgraph_registers). NV_PGRAPH_RDI_DATA auto-increments the RDI index
// on read, so it must be read via READ_RDI instead.
static constexpr uint32_t kRejectedRangeStart = 0x00400200;
static constexpr uint32_t kRejectedRangeEnd = 0x00400400;

NV2AHardware::NV2AHardware() { PBKitPlusPlus::Pushbuffer::Initialize(); }

uint32_t NV2AHardware::PGRAPHSnapshotSize() const { return PGRAPH_REGISTER_ARRAY_SIZE; }

uint32_t NV2AHardware::PGRAPHSnapshotBase() const { return PGRAPH_REGISTER_BASE; }

void NV2AHardware::CapturePGRAPH(uint8_t* out) { pb_fetch_pgraph_registers(out); }

void NV2AHardware::Push(const std::vector<MethodEntry>& entries) {
  static_assert(sizeof(DWORD) == sizeof(uint32_t));
  if (entries.empty()) {
    return;
  }

  PBKitPlusPlus::Pushbuffer::Begin();
  for (const auto& entry : entries) {
    PBKitPlusPlus::Pushbuffer::PushN(entry.method, entry.params.size(),
                                     reinterpret_cast<const DWORD*>(entry.params.data()));
  }
  PBKitPlusPlus::Pushbuffer::End();
}

bool NV2AHardware::WaitForIdle(uint32_t timeout_milliseconds) {
  const DWORD start = GetTickCount();
  while (pb_busy()) {
    if (GetTickCount() - start > timeout_milliseconds) {
      return false;
    }
  }
  return true;
}

void NV2AHardware::ReadStatus(uint32_t& pgraph_status, uint32_t& pgraph_intr) {
  pgraph_status = VIDEOREG(NV_PGRAPH_STATUS);
  pgraph_intr = VIDEOREG(NV_PGRAPH_INTR);
}

void NV2AHardware::ReadRDI(uint32_t rdi_index, uint32_t count, uint32_t* out) {
  VIDEOREG(NV_PGRAPH_RDI_INDEX) = rdi_index;
  for (uint32_t i = 0; i < count; ++i) {
    out[i] = VIDEOREG(NV_PGRAPH_RDI_DATA);
  }
}

bool NV2AHardware::IsNV2AReadAllowed(uint32_t offset, uint32_t count) const {
  const uint64_t end = static_cast<uint64_t>(offset) + static_cast<uint64_t>(count) * 4;
  if (end > kNV2ARegionSize) {
    return false;
  }
  if (offset < kRejectedRangeEnd && end > kRejectedRangeStart) {
    return false;
  }
  if (offset <= NV_PGRAPH_RDI_DATA && end > NV_PGRAPH_RDI_DATA) {
    return false;
  }
  return true;
}

void NV2AHardware::ReadNV2A(uint32_t offset, uint32_t count, uint32_t* out) {
  for (uint32_t i = 0; i < count; ++i) {
    out[i] = VIDEOREG(offset + i * 4);
  }
}

}  // namespace remote
