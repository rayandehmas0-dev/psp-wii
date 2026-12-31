// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>

namespace Wii {
namespace Jit {

// Emit native Broadway code for a bounded, straight-line integer subset.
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

static constexpr size_t kMaxBlockInstructions = 64;
static constexpr size_t kMinJitBlockInstructions = 3;
// Fixed guest-state offsets verified against MIPSState in the runtime.
static constexpr int32_t kMIPSStateLoOffset = 968;
static constexpr int32_t kMIPSStateHiOffset = 972;
// Signed DIV emits at most 26 PPC words including all guarded edge paths.
// Reserve 26 words per guest instruction plus the fixed block epilogue.
static constexpr size_t kMaxWordsPerInstruction = 26;
static constexpr size_t kMaxEmittedWords = kMaxBlockInstructions * kMaxWordsPerInstruction + 8;

// True only for integer instructions with exact parity against this Wii interpreter.
bool IsSupportedInstruction(uint32_t guestWord);

// Emit a callable PowerPC EABI function. At entry, r3 must point to a MIPSState
// whose r[32] array begins at offset zero. The supplied offsets identify
// MIPSState::pc and MIPSState::downcount. On return, both are updated.
//
// Only straight-line integer ALU and HI/LO instructions are accepted.
// Branches, guest-memory operations, traps, coprocessors, VFPU, and other
// externally visible operations are rejected. The function writes into a
// fixed stack staging array first, so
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
