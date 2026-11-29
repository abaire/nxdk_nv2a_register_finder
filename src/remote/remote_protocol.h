#ifndef NV2A_REGISTER_FINDER_REMOTE_PROTOCOL_H
#define NV2A_REGISTER_FINDER_REMOTE_PROTOCOL_H

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>

// Wire protocol for remote control. See README.md ("Remote control") for the
// full description. All integers are little endian.
//
// Request:  u32 magic, u16 command, u16 reserved (0), u32 payload_length, payload
// Response: u32 magic, u16 command, u16 status,       u32 payload_length, payload
namespace remote {

constexpr uint32_t kMagic = 0x5232564E;  // "NV2R" when read as bytes.
constexpr uint32_t kProtocolVersion = 1;
constexpr uint32_t kHeaderSize = 12;
constexpr uint32_t kMaxPayloadSize = 1024 * 1024;

// Maximum number of parameters in a single method entry (the method header
// count field is 11 bits wide).
constexpr uint32_t kMaxMethodParams = 2047;
// Maximum number of dwords returned by a single READ_RDI or READ_NV2A.
constexpr uint32_t kMaxReadDwords = 0x4000;

enum Command : uint16_t {
  CMD_PING = 1,
  CMD_PUSH = 2,
  CMD_PUSH_AND_DIFF = 3,
  CMD_READ_PGRAPH = 4,
  CMD_READ_RDI = 5,
  CMD_READ_NV2A = 6,
  CMD_REBOOT = 7,
};

enum Status : uint16_t {
  STATUS_OK = 0,
  STATUS_BAD_REQUEST = 1,
  STATUS_UNKNOWN_COMMAND = 2,
  STATUS_GPU_TIMEOUT = 3,
  STATUS_ADDRESS_REJECTED = 4,
  STATUS_TOO_LARGE = 5,
};

//! Reads little endian values from a buffer, tracking overruns.
class Reader {
 public:
  Reader(const uint8_t* data, size_t size) : data_(data), size_(size) {}

  bool ReadU32(uint32_t& out) {
    if (size_ - offset_ < 4) {
      ok_ = false;
      return false;
    }
    const uint8_t* p = data_ + offset_;
    out = static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) | (static_cast<uint32_t>(p[2]) << 16) |
          (static_cast<uint32_t>(p[3]) << 24);
    offset_ += 4;
    return true;
  }

  [[nodiscard]] bool ok() const { return ok_; }
  [[nodiscard]] size_t remaining() const { return size_ - offset_; }

 private:
  const uint8_t* data_;
  size_t size_;
  size_t offset_{0};
  bool ok_{true};
};

//! Appends little endian values to a byte vector.
class Writer {
 public:
  explicit Writer(std::vector<uint8_t>& out) : out_(out) {}

  void WriteU32(uint32_t value) {
    out_.push_back(value & 0xFF);
    out_.push_back((value >> 8) & 0xFF);
    out_.push_back((value >> 16) & 0xFF);
    out_.push_back((value >> 24) & 0xFF);
  }

  void WriteU16(uint16_t value) {
    out_.push_back(value & 0xFF);
    out_.push_back((value >> 8) & 0xFF);
  }

  void WriteBytes(const void* data, size_t size) {
    auto bytes = static_cast<const uint8_t*>(data);
    out_.insert(out_.end(), bytes, bytes + size);
  }

 private:
  std::vector<uint8_t>& out_;
};

}  // namespace remote

#endif  // NV2A_REGISTER_FINDER_REMOTE_PROTOCOL_H
