#ifndef SETCOLORKEYCOLOR_H
#define SETCOLORKEYCOLOR_H

#include "test_case.h"

struct SetColorKeyColor : public TestCase {

  explicit SetColorKeyColor(FILE *log_stream = nullptr)
      : TestCase("NV097_SET_COLOR_KEY_COLOR", log_stream) {}

  void Run() override;
};

#endif // SETCOLORKEYCOLOR_H
