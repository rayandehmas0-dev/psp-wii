// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "Wii/PowerPCJitEmitter.h"
#include <cstddef>
#include <cstdint>

namespace Wii {
namespace Jit {

static constexpr unsigned kInterpreterStopPollInterval = 4096;

// Compute the largest straight-line JIT block that cannot cross any
// interpreter-visible boundary. ticksFromDowncount must match CoreTiming's
// conversion for the current emulated CPU state.
template <typename TickFromDowncount>
size_t SafeBlockBudget(int downcount, unsigned hostCheck,
                       bool inDelaySlot, bool traceEnabled,
                       bool debugStepping, bool stopRequested,
                       uint64_t globalTicks,
                       TickFromDowncount ticksFromDowncount) {
  if (downcount < 0 || hostCheck >= kInterpreterStopPollInterval ||
      inDelaySlot || traceEnabled || debugStepping || stopRequested)
    return 0;

  const uint64_t byDowncount = uint64_t(int64_t(downcount) + 1);
  const unsigned byStopPoll = kInterpreterStopPollInterval - hostCheck;
  size_t budget = byDowncount < byStopPoll
      ? size_t(byDowncount) : size_t(byStopPoll);
  if (budget > kMaxBlockInstructions)
    budget = kMaxBlockInstructions;

  // Wii CoreTiming maps each consumed guest cycle to exactly one tick:
  // ticks(downcount - n) == ticks(downcount) + n. Calculate the deadline
  // allowance once instead of calling the timing conversion up to 32 times.
  const uint64_t currentTicks = ticksFromDowncount(downcount);
  if (currentTicks >= globalTicks)
    return 0;
  const uint64_t byDeadline = globalTicks - currentTicks;
  if (byDeadline < budget)
    budget = size_t(byDeadline);
  return budget;
}

}  // namespace Jit
}  // namespace Wii
