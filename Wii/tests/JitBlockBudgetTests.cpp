// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/JitBlockBudget.h"
#include "Wii/PowerPCJitEmitter.h"

#include <cassert>
#include <cstdint>
#include <cstdio>

int main() {
  using Wii::Jit::SafeBlockBudget;

  unsigned tickConversionCalls = 0;
  const auto ticks = [&tickConversionCalls](int downcount) -> uint64_t {
    ++tickConversionCalls;
    return uint64_t(100 - downcount);
  };

  assert(SafeBlockBudget(10, 100, false, false, false, false, 1000, ticks) == 11);
  assert(SafeBlockBudget(10, 100, false, false, false, false, 93, ticks) == 3);
  assert(SafeBlockBudget(10, 4095, false, false, false, false, 1000, ticks) == 1);
  assert(SafeBlockBudget(10, 4096, false, false, false, false, 1000, ticks) == 0);
  assert(SafeBlockBudget(10, 100, true, false, false, false, 1000, ticks) == 0);
  assert(SafeBlockBudget(10, 100, false, true, false, false, 1000, ticks) == 0);
  assert(SafeBlockBudget(10, 100, false, false, true, false, 1000, ticks) == 0);
  assert(SafeBlockBudget(10, 100, false, false, false, true, 1000, ticks) == 0);
  assert(SafeBlockBudget(-1, 100, false, false, false, false, 1000, ticks) == 0);

  // Exact CoreTiming deadline: no guest instruction may execute when the
  // current tick is already at the deadline; one instruction is allowed
  // when exactly one tick remains.
  assert(SafeBlockBudget(0, 0, false, false, false, false, 100, ticks) == 0);
  assert(SafeBlockBudget(0, 0, false, false, false, false, 101, ticks) == 1);

  // The downcount boundary permits exactly one instruction at zero and
  // never converts a negative remaining budget into an unsigned allowance.
  assert(SafeBlockBudget(0, 0, false, false, false, false, 1000, ticks) == 1);

  // The stop-poll boundary is exact: the final available instruction is
  // allowed, but the next dispatch must return to the interpreter.
  assert(SafeBlockBudget(20, 4095, false, false, false, false, 1000, ticks) == 1);
  assert(SafeBlockBudget(20, 4096, false, false, false, false, 1000, ticks) == 0);

  // Deadline computation performs one timing conversion, not one per
  // candidate instruction in the block.
  tickConversionCalls = 0;
  assert(SafeBlockBudget(10, 0, false, false, false, false, 100000,
                         ticks) == 11);
  assert(tickConversionCalls == 1);

  // The budget is capped at the emitter's hard block limit.
  const auto alwaysWithinDeadline = [](int) -> uint64_t { return 0; };
  assert(SafeBlockBudget(10000, 0, false, false, false, false, 100000,
                         alwaysWithinDeadline) == Wii::Jit::kMaxBlockInstructions);

  puts("PASS: JIT block budget respects downcount, CoreTiming deadline, stop polling, delay slots, tracing, and debug boundaries.");
}
