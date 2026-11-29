#include "set_float_method.h"

#include <pbkit/pbkit.h>

#include <cstring>

#include "printf/printf.h"

static constexpr float kValues[] = {1.0f, 0.5f, 0.3f, 0.0f, 0.123456f, 2.0f, -1.0f};

static uint32_t FloatBits(float value) {
  uint32_t ret;
  memcpy(&ret, &value, sizeof(ret));
  return ret;
}

void SetFloatMethod::Run() {
  auto set_component = [this](uint32_t component, uint32_t value) {
    auto p = pb_begin();
    p = pb_push1(p, method_ + component * 4, value);
    pb_end(p);
  };

  char block_name[96];
  char buf[128];

  for (uint32_t component = 0; component < num_components_; ++component) {
    if (num_components_ > 1) {
      snprintf(block_name, sizeof(block_name), "%s_%u", name_.c_str(), component);
    } else {
      snprintf(block_name, sizeof(block_name), "%s", name_.c_str());
    }

    set_component(component, FloatBits(0.0f));
    PBKitBusyWait();

    fprintf(log_stream_, "BEGIN %s\n", block_name);

    for (auto value : kValues) {
      const uint32_t bits = FloatBits(value);
      // The full-featured printf is used for the float since pdclib's does not
      // support it. The hex value must remain the first hex token for
      // process_log.py.
      snprintf_(buf, sizeof(buf), "%s 0x%08X float=%f", block_name, bits, value);
      ApplyAndLog(buf, [set_component, component, bits]() { set_component(component, bits); });
    }

    fprintf(log_stream_, "END %s\n\n", block_name);

    set_component(component, FloatBits(0.0f));
    PBKitBusyWait();
  }
}
