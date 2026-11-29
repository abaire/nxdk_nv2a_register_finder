#ifndef NV2A_REGISTER_FINDER_NV2A_HARDWARE_H
#define NV2A_REGISTER_FINDER_NV2A_HARDWARE_H

#include "remote_command_handler.h"

namespace remote {

//! HardwareInterface implementation backed by pbkit and the real NV2A.
class NV2AHardware : public HardwareInterface {
 public:
  NV2AHardware();

  [[nodiscard]] uint32_t PGRAPHSnapshotSize() const override;
  [[nodiscard]] uint32_t PGRAPHSnapshotBase() const override;
  void CapturePGRAPH(uint8_t* out) override;
  void Push(const std::vector<MethodEntry>& entries) override;
  bool WaitForIdle(uint32_t timeout_milliseconds) override;
  void ReadStatus(uint32_t& pgraph_status, uint32_t& pgraph_intr) override;
  void ReadRDI(uint32_t rdi_index, uint32_t count, uint32_t* out) override;
  [[nodiscard]] bool IsNV2AReadAllowed(uint32_t offset, uint32_t count) const override;
  void ReadNV2A(uint32_t offset, uint32_t count, uint32_t* out) override;
};

}  // namespace remote

#endif  // NV2A_REGISTER_FINDER_NV2A_HARDWARE_H
