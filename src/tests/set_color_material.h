#ifndef SETCOLORMATERIAL_H
#define SETCOLORMATERIAL_H

#include "test_case.h"

// Sweeps the back material source fields (bits 8-15) of
// NV097_SET_COLOR_MATERIAL, once with two-sided lighting disabled and once with
// it enabled. A front field value is included as a control, since the front
// sources are known to land in NV_PGRAPH_CSV0_C.
struct SetColorMaterial : public TestCase {
  explicit SetColorMaterial(FILE *log_stream = nullptr) : TestCase("NV097_SET_COLOR_MATERIAL", log_stream) {}

  void Run() override;

  // Handled in Run
  void Initialize() override {}
  void Cleanup() override {}

 private:
  void RunSweep(const char *block_name, bool two_side_enable);
};

#endif  // SETCOLORMATERIAL_H
