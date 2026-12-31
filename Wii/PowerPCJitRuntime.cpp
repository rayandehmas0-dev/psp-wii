// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitRuntime.h"
#include "Core/CoreTiming.h"
#include "Core/MIPS/MIPS.h"
#include "Wii/CpuProfile.h"
#include "Wii/InstructionFetch.h"
#include "Wii/JitBlockBudget.h"
#include "Wii/PowerPCJitCache.h"
#include "Wii/PowerPCJitCacheWii.h"
#include "Wii/PowerPCJitEmitter.h"
#include <cstddef>
#include <cstdint>

namespace Wii {
namespace Jit {
namespace {
using JitEntryPoint = void (*)(MIPSState *);
alignas(32) uint8_t codeStorage[kCodeSlotBytes * kMaxCodeCacheSlots];
PowerPCJitCache codeCache;
int cacheInitState = 0;
// Scratch is shared by the single Wii interpreter thread; generated code is
// copied into the cache before execution, avoiding a second large stack frame.
alignas(32) uint32_t translationScratch[kMaxEmittedWords];

static_assert(offsetof(MIPSState, r) == 0, "JIT expects MIPSState::r at offset zero");
static_assert(offsetof(MIPSState, pc) == 964, "MIPSState::pc offset changed");
static_assert(offsetof(MIPSState, lo) == kMIPSStateLoOffset, "MIPSState::lo offset changed");
static_assert(offsetof(MIPSState, hi) == kMIPSStateHiOffset, "MIPSState::hi offset changed");
static_assert(offsetof(MIPSState, downcount) == 992, "MIPSState::downcount offset changed");

bool EnsureCache() {
  if (cacheInitState == 0)
    cacheInitState = codeCache.Initialize(codeStorage, sizeof(codeStorage),
                                          &SyncGeneratedCode) ? 1 : -1;
  return cacheInitState == 1;
}

void ExecuteBlock(MIPSState *state, const uint32_t *code, size_t guestInstructions) {
  // Generated code touches only EABI-volatile r4-r9, CR0 and XER; r3 holds state.
  JitEntryPoint entry = reinterpret_cast<JitEntryPoint>(const_cast<uint32_t *>(code));
  CpuScope profiling(CpuPhase::Interpreter, true, state->pc);
  CpuProfileCount(5, guestInstructions);
  entry(state);
}
}

bool TryRunBlock(MIPSState *state, InstructionFetch &fetch,
                 uint64_t globalTicks, unsigned &hostCheck,
                 bool traceInstructions, bool inDelaySlot,
                 bool stopRequested) {
  if (!state || inDelaySlot || state->inDelaySlot || traceInstructions ||
      stopRequested || state->downcount < 0)
    return false;

  const size_t budget = SafeBlockBudget(
      state->downcount, hostCheck, state->inDelaySlot, traceInstructions,
      false, stopRequested, globalTicks,
      [](int downcount) -> uint64_t {
        return uint64_t(CoreTiming::GetTicksFromDowncount(downcount));
      });
  if (budget < kMinJitBlockInstructions || !EnsureCache())
    return false;

  const uint32_t guestPC = state->pc;
  const uint32_t *cachedSource = nullptr;
  size_t cachedGuestCount = 0, cachedCodeCount = 0;
  const uint32_t *cachedCode = codeCache.FindByPC(
      guestPC, budget, &cachedSource, &cachedGuestCount, &cachedCodeCount);

  if (cachedCode && cachedSource && cachedGuestCount >= kMinJitBlockInstructions &&
      cachedCodeCount != 0) {
    bool unchanged = true;
    for (size_t i = 0; i < cachedGuestCount; ++i) {
      uint32_t liveWord = 0;
      const uint32_t address = guestPC + uint32_t(i * sizeof(uint32_t));
      if (!fetch.ReadCommand(address, liveWord) || liveWord != cachedSource[i]) {
        unchanged = false;
        break;
      }
    }
    if (unchanged) {
      ExecuteBlock(state, cachedCode, cachedGuestCount);
      hostCheck += unsigned(cachedGuestCount - 1);
      return true;
    }
    codeCache.InvalidateRange(guestPC,
                              uint32_t(cachedGuestCount * sizeof(uint32_t)));
  }

  uint32_t guestWords[kMaxBlockInstructions];
  size_t guestCount = 0;
  for (size_t i = 0; i < budget && i < kMaxBlockInstructions; ++i) {
    uint32_t word = 0;
    const uint32_t address = guestPC + uint32_t(i * sizeof(uint32_t));
    if (!fetch.ReadCommand(address, word) || !IsSupportedInstruction(word))
      break;
    guestWords[guestCount++] = word;
  }
  if (guestCount < kMinJitBlockInstructions)
    return false;

  const EmitResult emitted = EmitStraightLine(
      guestWords, guestCount, guestPC,
      int32_t(offsetof(MIPSState, pc)),
      int32_t(offsetof(MIPSState, downcount)),
      translationScratch, kMaxEmittedWords);
  if (emitted.status != EmitStatus::Ok || emitted.guestInstructions != guestCount)
    return false;

  const uint32_t *published = codeCache.Store(
      guestPC, guestWords, guestCount, translationScratch, emitted.codeWords);
  if (!published)
    return false;

  ExecuteBlock(state, published, guestCount);
  hostCheck += unsigned(guestCount - 1);
  return true;
}
}
}
