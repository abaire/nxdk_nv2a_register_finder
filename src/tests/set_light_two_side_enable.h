#ifndef SETLIGHTTWOSIDEENABLE_H
#define SETLIGHTTWOSIDEENABLE_H

#include "test_case.h"

struct SetLightTwoSideEnable : public TestCase {
  explicit SetLightTwoSideEnable(FILE *log_stream = nullptr)
      : TestCase("NV097_SET_LIGHT_TWO_SIDE_ENABLE", log_stream) {}

  void Run() override;
};

#endif  // SETLIGHTTWOSIDEENABLE_H
