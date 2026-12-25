// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "Wii/PowerPCJitEmitter.h"
#include <cstddef>
#include <cstdint>

namespace Wii {
namespace Jit {

using CodeCacheSync = void (*)(void *address, size_t bytes);

static constexpr size_t kCodeSlotBytes = kMaxEmittedWords * sizeof(uint32_t);
static constexpr size_t kMaxCodeCacheSlots = 64;

// Fixed-slot cache for generated straight-line blocks. The caller supplies
// 32-byte-aligned executable storage and a platform cache-coherency callback.
// A hit is valid only when the guest PC, instruction count, and every source
// instruction word match exactly.
class PowerPCJitCache {
public:
  bool Initialize(void *storage, size_t storageBytes, CodeCacheSync sync);
  void Reset();
  const uint32_t *Find(uint32_t guestPC, const uint32_t *guestWords,
                       size_t guestWordCount,
                       size_t *codeWordCount = nullptr) const;
  const uint32_t *FindByPC(uint32_t guestPC, size_t maxGuestWordCount,
                           const uint32_t **sourceWords,
                           size_t *guestWordCount,
                           size_t *codeWordCount) const;
  const uint32_t *Store(uint32_t guestPC, const uint32_t *guestWords,
                        size_t guestWordCount, const uint32_t *codeWords,
                        size_t codeWordCount);
  void InvalidateRange(uint32_t guestAddress, uint32_t length);
  size_t ValidEntries() const;
  size_t SlotCount() const { return slotCount_; }

private:
  struct Entry {
    uint32_t guestPC = 0;
    uint32_t source[kMaxBlockInstructions] = {};
    uint16_t guestCount = 0;
    uint16_t codeCount = 0;
    bool valid = false;
  };

  uint8_t *storage_ = nullptr;
  size_t storageBytes_ = 0;
  size_t slotCount_ = 0;
  size_t nextVictim_ = 0;
  CodeCacheSync sync_ = nullptr;
  Entry entries_[kMaxCodeCacheSlots];
};

}  // namespace Jit
}  // namespace Wii
