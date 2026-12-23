// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
class MIPSState;
namespace Wii {
class InstructionFetch;
namespace Jit {
bool TryRunBlock(::MIPSState *state, InstructionFetch &fetch,
                 uint64_t globalTicks, unsigned &hostCheck,
                 bool traceInstructions, bool inDelaySlot,
                 bool stopRequested);
}
}
