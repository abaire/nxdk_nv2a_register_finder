#ifndef NV2A_REGISTER_FINDER_REMOTE_COMMAND_HANDLER_H
#define NV2A_REGISTER_FINDER_REMOTE_COMMAND_HANDLER_H

#include <cstdint>
#include <vector>

#include "remote_protocol.h"

namespace remote {

//! A single method push: `params.size()` parameters written to consecutive
//! (incrementing) method addresses starting at `method`.
struct MethodEntry {
  uint32_t method;
  std::vector<uint32_t> params;
};

//! Abstracts the hardware so that the protocol handling can be exercised
//! without an Xbox.
class HardwareInterface {
 public:
  virtual ~HardwareInterface() = default;

  //! Size in bytes of a PGRAPH snapshot.
  [[nodiscard]] virtual uint32_t PGRAPHSnapshotSize() const = 0;
  //! Base address of the first byte in a PGRAPH snapshot.
  [[nodiscard]] virtual uint32_t PGRAPHSnapshotBase() const = 0;

  //! Captures PGRAPH into `out`, which must be PGRAPHSnapshotSize() bytes.
  //! Must only be called when the GPU is idle.
  virtual void CapturePGRAPH(uint8_t* out) = 0;

  //! Pushes the given methods to the 3D subchannel.
  virtual void Push(const std::vector<MethodEntry>& entries) = 0;

  //! Waits for the GPU to become idle. Returns false on timeout.
  virtual bool WaitForIdle(uint32_t timeout_milliseconds) = 0;

  //! Returns NV_PGRAPH_STATUS and NV_PGRAPH_INTR, used to diagnose timeouts.
  virtual void ReadStatus(uint32_t& pgraph_status, uint32_t& pgraph_intr) = 0;

  //! Reads `count` dwords through the PGRAPH RDI window starting at
  //! `rdi_index` (written to NV_PGRAPH_RDI_INDEX).
  virtual void ReadRDI(uint32_t rdi_index, uint32_t count, uint32_t* out) = 0;

  //! Returns true if `count` dwords at NV2A MMIO `offset` may be read safely.
  [[nodiscard]] virtual bool IsNV2AReadAllowed(uint32_t offset, uint32_t count) const = 0;

  //! Reads `count` dwords from NV2A MMIO at `offset` (relative to the NV2A
  //! register base).
  virtual void ReadNV2A(uint32_t offset, uint32_t count, uint32_t* out) = 0;
};

class RemoteCommandHandler {
 public:
  explicit RemoteCommandHandler(HardwareInterface& hardware) : hardware_(hardware) {}

  //! Processes a single request, filling `response` with the response payload.
  Status Handle(uint16_t command, const std::vector<uint8_t>& payload, std::vector<uint8_t>& response);

  //! True once a REBOOT command has been handled.
  [[nodiscard]] bool reboot_requested() const { return reboot_requested_; }

 private:
  Status HandlePing(std::vector<uint8_t>& response);
  Status HandlePush(Reader& reader, std::vector<uint8_t>& response);
  Status HandlePushAndDiff(Reader& reader, std::vector<uint8_t>& response);
  Status HandleReadPGRAPH(std::vector<uint8_t>& response);
  Status HandleReadRDI(Reader& reader, std::vector<uint8_t>& response);
  Status HandleReadNV2A(Reader& reader, std::vector<uint8_t>& response);

  //! Writes the timeout diagnostic payload.
  void WriteTimeout(uint32_t step, std::vector<uint8_t>& response);

 private:
  HardwareInterface& hardware_;
  bool reboot_requested_{false};
};

//! Parses `count` method entries from `reader`.
bool ReadMethodEntries(Reader& reader, std::vector<MethodEntry>& entries);

}  // namespace remote

#endif  // NV2A_REGISTER_FINDER_REMOTE_COMMAND_HANDLER_H
