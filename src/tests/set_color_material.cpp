#include "set_color_material.h"

#include <pbkit/pbkit.h>

// Each value is applied from a baseline of 0 (all sources from material).
// Field layout (2 bits each, 0 = material, 1 = vertex diffuse,
// 2 = vertex specular):
//   bits 0-1 emission, 2-3 ambient, 4-5 diffuse, 6-7 specular,
//   bits 8-9 back emission, 10-11 back ambient, 12-13 back diffuse,
//   bits 14-15 back specular.
static constexpr uint32_t kValues[] = {
    // Front emission from vertex diffuse, a control for the known
    // NV_PGRAPH_CSV0_C location.
    NV097_SET_COLOR_MATERIAL_EMISSIVE_FROM_VERTEX_DIFFUSE,
    NV097_SET_COLOR_MATERIAL_BACK_EMISSIVE_FROM_VERTEX_DIFFUSE,
    NV097_SET_COLOR_MATERIAL_BACK_EMISSIVE_FROM_VERTEX_SPECULAR,
    NV097_SET_COLOR_MATERIAL_BACK_AMBIENT_FROM_VERTEX_DIFFUSE,
    NV097_SET_COLOR_MATERIAL_BACK_AMBIENT_FROM_VERTEX_SPECULAR,
    NV097_SET_COLOR_MATERIAL_BACK_DIFFUSE_FROM_VERTEX_DIFFUSE,
    NV097_SET_COLOR_MATERIAL_BACK_DIFFUSE_FROM_VERTEX_SPECULAR,
    NV097_SET_COLOR_MATERIAL_BACK_SPECULAR_FROM_VERTEX_DIFFUSE,
    NV097_SET_COLOR_MATERIAL_BACK_SPECULAR_FROM_VERTEX_SPECULAR,
    // All back fields from vertex diffuse.
    0x00005500,
    // All back fields from vertex specular.
    0x0000AA00,
};

static void SetTwoSideEnable(bool enable) {
  auto p = pb_begin();
  p = pb_push1(p, NV097_SET_LIGHT_TWO_SIDE_ENABLE, enable ? 1 : 0);
  pb_end(p);
  TestCase::PBKitBusyWait();
}

static void ResetColorMaterial() {
  auto p = pb_begin();
  p = pb_push1(p, NV097_SET_COLOR_MATERIAL, 0);
  pb_end(p);
  TestCase::PBKitBusyWait();
}

void SetColorMaterial::Run() {
  RunSweep("NV097_SET_COLOR_MATERIAL_TWO_SIDE_OFF", false);
  RunSweep("NV097_SET_COLOR_MATERIAL_TWO_SIDE_ON", true);

  SetTwoSideEnable(false);
  ResetColorMaterial();
}

void SetColorMaterial::RunSweep(const char *block_name, bool two_side_enable) {
  SetTwoSideEnable(two_side_enable);
  ResetColorMaterial();

  fprintf(log_stream_, "BEGIN %s\n", block_name);

  char buf[96];
  for (auto value : kValues) {
    snprintf(buf, sizeof(buf), "%s 0x%X", block_name, value);
    ApplyAndLog(buf, [value]() {
      auto p = pb_begin();
      p = pb_push1(p, NV097_SET_COLOR_MATERIAL, value);
      pb_end(p);
    });
    ResetColorMaterial();
  }

  fprintf(log_stream_, "END %s\n\n", block_name);
}
