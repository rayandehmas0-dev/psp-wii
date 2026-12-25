// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitCache.h"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace {
size_t syncCalls;
size_t lastSyncBytes;
void MockSync(void *address, size_t bytes) {
  assert((reinterpret_cast<uintptr_t>(address) & 31u) == 0);
  assert((bytes & 31u) == 0);
  ++syncCalls;
  lastSyncBytes = bytes;
}
}

int main() {
  using Wii::Jit::PowerPCJitCache;
  using Wii::Jit::kCodeSlotBytes;
  using Wii::Jit::kMaxCodeCacheSlots;

  alignas(32) uint8_t storage[kCodeSlotBytes * kMaxCodeCacheSlots] = {};
  PowerPCJitCache cache;
  assert(!cache.Initialize(storage + 1, sizeof(storage) - 1, MockSync));
  assert(!cache.Initialize(storage, sizeof(storage), nullptr));
  assert(cache.Initialize(storage, sizeof(storage), MockSync));
  assert(cache.SlotCount() == kMaxCodeCacheSlots);

  const uint32_t guest[] = {0x24080005u, 0x2509fffdu};
  const uint32_t code[] = {0x38600005u, 0x4e800020u};
  assert(cache.Find(0x08801001u, guest, 2) == nullptr);
  assert(cache.Store(0x08801001u, guest, 2, code, 2) == nullptr);
  const uint32_t *stored = cache.Store(0x08801000u, guest, 2, code, 2);
  assert(stored != nullptr);
  assert(syncCalls == 1 && lastSyncBytes == 32);
  assert(std::memcmp(stored, code, sizeof(code)) == 0);
  size_t cachedWords = 0;
  assert(cache.Find(0x08801000u, guest, 2, &cachedWords) == stored);
  assert(cachedWords == 2);
  const uint32_t *cachedSource = nullptr;
  size_t cachedGuestWords = 0;
  size_t cachedCodeWords = 0;
  assert(cache.FindByPC(0x08801000u, 2, &cachedSource,
                        &cachedGuestWords, &cachedCodeWords) == stored);
  assert(cachedSource && std::memcmp(cachedSource, guest, sizeof(guest)) == 0);
  assert(cachedGuestWords == 2 && cachedCodeWords == 2);
  assert(cache.FindByPC(0x08801000u, 1, &cachedSource,
                        &cachedGuestWords, &cachedCodeWords) == nullptr);
  assert(cache.ValidEntries() == 1);

  // Exact source-word matching prevents stale translated code on self-modifying
  // guest code even when no explicit invalidation notification is received.
  uint32_t changed[] = {guest[0], guest[1] ^ 1u};
  assert(cache.Find(0x08801000u, changed, 2) == nullptr);
  assert(cache.Find(0x08801004u, guest, 2) == nullptr);
  assert(cache.Find(0x08801000u, guest, 1) == nullptr);

  // A non-overlapping write preserves the entry; an overlapping write evicts it.
  cache.InvalidateRange(0x08802000u, 4);
  assert(cache.Find(0x08801000u, guest, 2) == stored);
  cache.InvalidateRange(0x08801004u, 4);
  assert(cache.Find(0x08801000u, guest, 2) == nullptr);
  assert(cache.ValidEntries() == 0);

  // Address wraparound is conservatively treated as global invalidation.
  cache.Store(0xfffffffcu, guest, 2, code, 2);
  assert(cache.ValidEntries() == 1);
  cache.InvalidateRange(0xfffffff0u, 0x40u);
  assert(cache.ValidEntries() == 0);

  // The fixed ring replaces the oldest slot without allocating during Store.
  for (size_t i = 0; i < kMaxCodeCacheSlots + 1; ++i) {
    const uint32_t pc = 0x08810000u + uint32_t(i * 4);
    assert(cache.Store(pc, guest, 2, code, 2) != nullptr);
  }
  assert(cache.ValidEntries() == kMaxCodeCacheSlots);
  assert(cache.Find(0x08810000u, guest, 2) == nullptr);
  assert(cache.Find(0x08810000u + uint32_t(kMaxCodeCacheSlots * 4),
                    guest, 2) != nullptr);

  cache.Reset();
  assert(cache.ValidEntries() == 0);
  puts("PASS: fixed-slot JIT cache exact source matching, range invalidation, alignment, sync, and bounded replacement.");
}
