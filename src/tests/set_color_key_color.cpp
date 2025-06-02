#include "set_color_key_color.h"

#include <pbkit/pbkit.h>

void SetColorKeyColor::Run() {

  auto reset = []() {
    auto p = pb_begin();
    p = pb_push1(p, NV097_SET_COLOR_KEY_COLOR, 0);
    pb_end(p);
    PBKitBusyWait();
  };

  reset();

  char buf[64];
  snprintf(buf, sizeof(buf), "NV097_SET_COLOR_KEY_COLOR 0xEABCFFF0");
  ApplyAndLog(buf, []() {
    auto p = pb_begin();
    p = pb_push1(p, NV097_SET_COLOR_KEY_COLOR, 0xEABCFFF0);
    pb_end(p);
  });

  snprintf(buf, sizeof(buf), "NV097_SET_COLOR_KEY_COLOR 0x00CCDD11");
  ApplyAndLog(buf, []() {
    auto p = pb_begin();
    p = pb_push1(p, NV097_SET_COLOR_KEY_COLOR, 0x00CCDD11);
    pb_end(p);
  });

  reset();
}
