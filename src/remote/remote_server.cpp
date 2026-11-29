#include "remote_server.h"

#ifdef NXDK
#include <lwip/sockets.h>
#else
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <vector>

namespace remote {

static constexpr int kMidFrameTimeoutSeconds = 10;

static bool RecvExact(int sock, uint8_t* buffer, size_t size, int timeout_seconds) {
  while (size) {
    fd_set read_fds;
    FD_ZERO(&read_fds);
    FD_SET(sock, &read_fds);
    struct timeval tv{};
    tv.tv_sec = timeout_seconds;
    int ready = select(sock + 1, &read_fds, nullptr, nullptr, &tv);
    if (ready < 0) {
      if (errno == EINTR) {
        continue;
      }
      return false;
    }
    if (ready == 0) {
      return false;
    }

    auto received = recv(sock, buffer, size, 0);
    if (received < 0 && errno == EINTR) {
      continue;
    }
    if (received <= 0) {
      return false;
    }
    buffer += received;
    size -= received;
  }
  return true;
}

static bool SendAll(int sock, const uint8_t* buffer, size_t size) {
  while (size) {
    auto sent = send(sock, buffer, size, 0);
    if (sent < 0 && errno == EINTR) {
      continue;
    }
    if (sent <= 0) {
      return false;
    }
    buffer += sent;
    size -= sent;
  }
  return true;
}

static uint32_t ReadLE32(const uint8_t* p) {
  return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) | (static_cast<uint32_t>(p[2]) << 16) |
         (static_cast<uint32_t>(p[3]) << 24);
}

static bool SendResponse(int sock, uint16_t command, Status status, const std::vector<uint8_t>& payload) {
  std::vector<uint8_t> header;
  header.reserve(kHeaderSize);
  Writer writer(header);
  writer.WriteU32(kMagic);
  writer.WriteU16(command);
  writer.WriteU16(status);
  writer.WriteU32(payload.size());
  if (!SendAll(sock, header.data(), header.size())) {
    return false;
  }
  return payload.empty() || SendAll(sock, payload.data(), payload.size());
}

void RemoteServer::ReportStatus(const char* fmt, ...) {
  if (!status_callback_) {
    return;
  }
  char buffer[128];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buffer, sizeof(buffer), fmt, args);
  va_end(args);
  status_callback_(buffer);
}

bool RemoteServer::Run() {
  int listen_socket = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (listen_socket < 0) {
    ReportStatus("socket() failed: %d", errno);
    return false;
  }

  int reuse = 1;
  setsockopt(listen_socket, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));

  struct sockaddr_in bind_addr{};
  bind_addr.sin_family = AF_INET;
  bind_addr.sin_port = htons(port_);
  bind_addr.sin_addr.s_addr = htonl(INADDR_ANY);

  if (bind(listen_socket, reinterpret_cast<struct sockaddr*>(&bind_addr), sizeof(bind_addr)) < 0) {
    ReportStatus("bind() failed: %d", errno);
    close(listen_socket);
    return false;
  }

  if (listen(listen_socket, 2) < 0) {
    ReportStatus("listen() failed: %d", errno);
    close(listen_socket);
    return false;
  }

  ReportStatus("Listening on port %u", port_);

  while (!handler_.reboot_requested()) {
    struct sockaddr_in client_addr{};
    socklen_t client_addr_len = sizeof(client_addr);
    int client_socket = accept(listen_socket, reinterpret_cast<struct sockaddr*>(&client_addr), &client_addr_len);
    if (client_socket < 0) {
      const int err = errno;
      if (err == EINTR || err == EAGAIN || err == EWOULDBLOCK || err == ECONNABORTED) {
        continue;
      }
      ReportStatus("accept() failed: %d", err);
      close(listen_socket);
      return false;
    }

    int no_delay = 1;
    setsockopt(client_socket, IPPROTO_TCP, TCP_NODELAY, &no_delay, sizeof(no_delay));

    ReportStatus("Client connected");
    while (ServiceClient(listen_socket, client_socket)) {
    }
    close(client_socket);
    ReportStatus("Client disconnected");
  }

  close(listen_socket);
  return handler_.reboot_requested();
}

bool RemoteServer::ServiceClient(int listen_socket, int client_socket) {
  // Wait for either the current client to send a request or a new client to
  // connect. If the current client went half-open (e.g. host sleep/crash),
  // accepting a new connection unblocks the server without requiring a reboot.
  fd_set read_fds;
  FD_ZERO(&read_fds);
  FD_SET(client_socket, &read_fds);
  FD_SET(listen_socket, &read_fds);
  const int max_fd = (client_socket > listen_socket ? client_socket : listen_socket) + 1;
  const int ready = select(max_fd, &read_fds, nullptr, nullptr, nullptr);
  if (ready < 0) {
    return errno == EINTR;
  }
  if (!FD_ISSET(client_socket, &read_fds) && FD_ISSET(listen_socket, &read_fds)) {
    return false;
  }

  uint8_t header[kHeaderSize];
  if (!RecvExact(client_socket, header, sizeof(header), kMidFrameTimeoutSeconds)) {
    return false;
  }

  const uint32_t magic = ReadLE32(header);
  const uint16_t command = static_cast<uint16_t>(header[4] | (header[5] << 8));
  const uint32_t payload_length = ReadLE32(header + 8);

  std::vector<uint8_t> response;
  if (magic != kMagic) {
    // The stream can not be resynchronized, so drop the client.
    SendResponse(client_socket, command, STATUS_BAD_REQUEST, response);
    return false;
  }
  if (payload_length > kMaxPayloadSize) {
    SendResponse(client_socket, command, STATUS_TOO_LARGE, response);
    return false;
  }

  std::vector<uint8_t> payload(payload_length);
  if (payload_length && !RecvExact(client_socket, payload.data(), payload_length, kMidFrameTimeoutSeconds)) {
    return false;
  }

  ReportStatus("Command %u (%u bytes)", command, payload_length);
  const Status status = handler_.Handle(command, payload, response);
  if (!SendResponse(client_socket, command, status, response)) {
    return false;
  }

  return !handler_.reboot_requested();
}

}  // namespace remote
