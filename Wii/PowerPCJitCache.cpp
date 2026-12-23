// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitCache.h"

#include <cstring>

namespace Wii {
namespace Jit {

bool PowerPCJitCache::Initialize(void *storage, size_t storageBytes,
                                 CodeCacheSync sync) {
  if (!storage || !sync ||
      (reinterpret_cast<uintptr_t>(storage) & 31u) != 0 ||
      storageBytes < kCodeSlotBytes)
    return false;

  storage_ = static_cast<uint8_t *>(storage);
  storageBytes_ = storageBytes;
  slotCount_ = storageBytes_ / kCodeSlotBytes;
  if (slotCount_ > kMaxCodeCacheSlots)
    slotCount_ = kMaxCodeCacheSlots;
  nextVictim_ = 0;
  sync_ = sync;
  Reset();
  return slotCount_ != 0;
}

void PowerPCJitCache::Reset() {
  for (size_t i = 0; i < kMaxCodeCacheSlots; ++i)
    entries_[i].valid = false;
  nextVictim_ = 0;
}

const uint32_t *PowerPCJitCache::Find(uint32_t guestPC,
                                     const uint32_t *guestWords,
                                     size_t guestWordCount,
                                     size_t *codeWordCount) const {
  if (codeWordCount)
    *codeWordCount = 0;
  if (!storage_ || !guestWords || (guestPC & 3u) != 0 ||
      guestWordCount == 0 || guestWordCount > kMaxBlockInstructions)
    return nullptr;

  for (size_t i = 0; i < slotCount_; ++i) {
    const Entry &entry = entries_[i];
    if (!entry.valid || entry.guestPC != guestPC ||
        entry.guestCount != guestWordCount)
      continue;
    if (std::memcmp(entry.source, guestWords,
                    guestWordCount * sizeof(uint32_t)) == 0) {
      if (codeWordCount)
        *codeWordCount = entry.codeCount;
      return reinterpret_cast<const uint32_t *>(
          storage_ + i * kCodeSlotBytes);
    }
  }
  return nullptr;
}

const uint32_t *PowerPCJitCache::FindByPC(uint32_t guestPC,
                                          size_t maxGuestWordCount,
                                          const uint32_t **sourceWords,
                                          size_t *guestWordCount,
                                          size_t *codeWordCount) const {
  if (sourceWords)
    *sourceWords = nullptr;
  if (guestWordCount)
    *guestWordCount = 0;
  if (codeWordCount)
    *codeWordCount = 0;
  if (!storage_ || (guestPC & 3u) != 0 || maxGuestWordCount == 0)
    return nullptr;

  size_t best = slotCount_;
  size_t bestGuestCount = 0;
  for (size_t i = 0; i < slotCount_; ++i) {
    const Entry &entry = entries_[i];
    if (entry.valid && entry.guestPC == guestPC &&
        entry.guestCount <= maxGuestWordCount &&
        entry.guestCount > bestGuestCount) {
      best = i;
      bestGuestCount = entry.guestCount;
    }
  }
  if (best == slotCount_)
    return nullptr;

  const Entry &entry = entries_[best];
  if (sourceWords)
    *sourceWords = entry.source;
  if (guestWordCount)
    *guestWordCount = entry.guestCount;
  if (codeWordCount)
    *codeWordCount = entry.codeCount;
  return reinterpret_cast<const uint32_t *>(
      storage_ + best * kCodeSlotBytes);
}

const uint32_t *PowerPCJitCache::Store(uint32_t guestPC,
                                      const uint32_t *guestWords,
                                      size_t guestWordCount,
                                      const uint32_t *codeWords,
                                      size_t codeWordCount) {
  if (!storage_ || !sync_ || !guestWords || !codeWords ||
      (guestPC & 3u) != 0 || guestWordCount == 0 ||
      guestWordCount > kMaxBlockInstructions ||
      codeWordCount == 0 || codeWordCount > kMaxEmittedWords)
    return nullptr;

  size_t slot = slotCount_;
  for (size_t i = 0; i < slotCount_; ++i) {
    if (entries_[i].valid && entries_[i].guestPC == guestPC &&
        entries_[i].guestCount == guestWordCount) {
      slot = i;
      break;
    }
  }
  if (slot == slotCount_) {
    slot = nextVictim_++ % slotCount_;
  }

  uint8_t *destination = storage_ + slot * kCodeSlotBytes;
  const size_t codeBytes = codeWordCount * sizeof(uint32_t);
  const size_t syncBytes = (codeBytes + 31u) & ~size_t(31u);
  if (syncBytes > kCodeSlotBytes)
    return nullptr;

  std::memcpy(destination, codeWords, codeBytes);
  std::memset(destination + codeBytes, 0, syncBytes - codeBytes);
  sync_(destination, syncBytes);

  Entry &entry = entries_[slot];
  entry.guestPC = guestPC;
  entry.guestCount = uint16_t(guestWordCount);
  entry.codeCount = uint16_t(codeWordCount);
  std::memcpy(entry.source, guestWords,
              guestWordCount * sizeof(uint32_t));
  entry.valid = true;
  return reinterpret_cast<const uint32_t *>(destination);
}

void PowerPCJitCache::InvalidateRange(uint32_t guestAddress,
                                      uint32_t length) {
  if (!length)
    return;
  const uint64_t begin = guestAddress;
  const uint64_t end = begin + uint64_t(length);
  if (end > 0x100000000ULL) {
    Reset();
    return;
  }

  for (size_t i = 0; i < slotCount_; ++i) {
    Entry &entry = entries_[i];
    if (!entry.valid)
      continue;
    const uint64_t blockBegin = entry.guestPC;
    const uint64_t blockEnd = blockBegin + uint64_t(entry.guestCount) * 4;
    if (blockEnd > 0x100000000ULL ||
        (begin < blockEnd && blockBegin < end))
      entry.valid = false;
  }
}

size_t PowerPCJitCache::ValidEntries() const {
  size_t count = 0;
  for (size_t i = 0; i < slotCount_; ++i)
    count += entries_[i].valid ? 1 : 0;
  return count;
}

}  // namespace Jit
}  // namespace Wii
