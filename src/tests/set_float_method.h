#ifndef SETFLOATMETHOD_H
#define SETFLOATMETHOD_H

#include <cstdint>
#include <string>

#include "test_case.h"

// Applies a sequence of distinct float values to each component of a method
// that takes one or more float parameters.
//
// The values are chosen so that the register encoding can be inferred:
// 1.0, 0.5 and 0.0 have no low mantissa bits set, 0.3 and 0.123456 do (to
// distinguish a full float from a truncated float or fixed point value), and
// 2.0 and -1.0 reveal clamping. Each value differs from the one before it so
// that every application produces a diff.
struct SetFloatMethod : public TestCase {
  SetFloatMethod(const std::string &name, uint32_t method, uint32_t num_components, FILE *log_stream = nullptr)
      : TestCase(name, log_stream), method_{method}, num_components_{num_components} {}

  void Run() override;

  // Handled in Run
  void Initialize() override {}
  void Cleanup() override {}

 private:
  uint32_t method_;
  uint32_t num_components_;
};

#endif  // SETFLOATMETHOD_H
