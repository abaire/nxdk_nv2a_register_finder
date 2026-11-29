// Entry point for the remote control XBE. Brings up pbkit and the network,
// shows the address to connect to, and services remote control clients until a
// reboot is requested. None of the batch register finder tests are run.

#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wignored-attributes"
#include <hal/debug.h>
#pragma clang diagnostic pop
#include <hal/video.h>
#include <hal/xbox.h>
#include <lwip/inet.h>
#include <lwip/netif.h>
#include <nxdk/net.h>
#include <pbkit/pbkit.h>
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wmacro-redefined"
#include <windows.h>
#pragma clang diagnostic pop

#include <cstdio>
#include <string>

#include "debug_output.h"
#include "nv2a_hardware.h"
#include "remote_server.h"

//! TCP port on which the remote control server listens.
static constexpr uint16_t kRemoteControlPort = 7357;

//! Network configuration mode. NX_NET_AUTO follows the dashboard network
//! settings (DHCP or manual IP).
static constexpr nx_net_mode_t kNetworkMode = NX_NET_AUTO;

static constexpr int kDelayOnFailureMilliseconds = 4000;

static constexpr int kFramebufferWidth = 640;
static constexpr int kFramebufferHeight = 480;

static int RunRemoteControl();

int main() {
  XVideoSetMode(kFramebufferWidth, kFramebufferHeight, 32, REFRESH_DEFAULT);

  int status = pb_init();
  if (status) {
    debugPrint("pb_init Error %d\n", status);
    pb_show_debug_screen();
    Sleep(kDelayOnFailureMilliseconds);
    return 1;
  }

  return RunRemoteControl();
}

static int RunRemoteControl() {
  debugClearScreen();
  pb_show_debug_screen();
  debugPrint("Initializing network...\n");

  nx_net_parameters_t network_config{kNetworkMode, kNetworkMode, 0, 0, 0, 0, 0};
  int net_init_result = nxNetInit(&network_config);
  if (net_init_result || !netif_default) {
    debugPrint("nxNetInit failed: %d\n", net_init_result);
    Sleep(kDelayOnFailureMilliseconds);
    pb_kill();
    return 1;
  }

  char header[96];
  snprintf(header, sizeof(header), "NV2A register finder remote control\n%s:%d\n\n",
           ip4addr_ntoa(netif_ip4_addr(netif_default)), kRemoteControlPort);
  const std::string header_text = header;

  auto on_status = [&header_text](const char* message) {
    PrintMsg("RemoteControl: %s\n", message);
    debugClearScreen();
    debugPrint("%s%s\n", header_text.c_str(), message);
  };

  on_status("Starting server");

  remote::NV2AHardware hardware;
  remote::RemoteCommandHandler handler(hardware);
  remote::RemoteServer server(handler, kRemoteControlPort, on_status);

  if (server.Run()) {
    debugPrint("Rebooting...\n");
    Sleep(500);
    XReboot();
    return 0;
  }

  debugPrint("Remote control server failed.\n");
  Sleep(kDelayOnFailureMilliseconds);
  pb_kill();
  return 1;
}
