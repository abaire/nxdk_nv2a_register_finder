#ifndef NV2A_REGISTER_FINDER_REMOTE_SERVER_H
#define NV2A_REGISTER_FINDER_REMOTE_SERVER_H

#include <cstdint>
#include <functional>

#include "remote_command_handler.h"

namespace remote {

//! Single-threaded TCP server that handles one client at a time.
class RemoteServer {
 public:
  using StatusCallback = std::function<void(const char* message)>;

  RemoteServer(RemoteCommandHandler& handler, uint16_t port, StatusCallback status_callback = nullptr)
      : handler_(handler), port_(port), status_callback_(std::move(status_callback)) {}

  //! Accepts and services clients until a REBOOT command is handled or a fatal
  //! socket error occurs. Returns true if a reboot was requested.
  bool Run();

 private:
  //! Services a single client connection. Returns false when the connection
  //! is closed, fails, or is preempted by a new incoming connection.
  bool ServiceClient(int listen_socket, int client_socket);

  void ReportStatus(const char* fmt, ...);

 private:
  RemoteCommandHandler& handler_;
  uint16_t port_;
  StatusCallback status_callback_;
};

}  // namespace remote

#endif  // NV2A_REGISTER_FINDER_REMOTE_SERVER_H
