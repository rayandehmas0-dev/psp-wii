// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>

namespace Wii {
namespace Jit {

// Stage 1 emits native Broadway code for a bounded, straight-line integer
// subset. It deliberately does not execute or cache generated code yet.
enum class EmitStatus : uint8_t {
  Ok,
  InvalidArgument,
  UnsupportedInstruction,
  OutputTooSmall,
};

struct EmitResult {
  EmitStatus status;
  size_t guestInstructions;
  size_t codeWords;
  size_t failedInstruction;
  uint32_t nextPC;
};

static constexpr size_t kMaxBlockInstructions = 32;

// Emit a callable PowerPC EABI function. At entry, r3 must point to a MIPSState
// whose r[32] array begins at offset zero. The supplied offsets identify
// MIPSState::pc and MIPSState::downcount. On return, both are updated.
//
// Only straight-line integer ALU instructions are accepted. Branches, memory,
// traps, coprocessors, VFPU, and instructions with external side effects are
// rejected. The function writes into a fixed stack staging array first, so
// failure never leaves a partial block in the caller's output buffer.
EmitResult EmitStraightLine(
    const uint32_t *guestWords,
    size_t guestWordCount,
    uint32_t guestPC,
    int32_t statePCOffset,
    int32_t stateDowncountOffset,
    uint32_t *output,
    size_t outputCapacityWords);

}  // namespace Jit
}  // namespace Wii
