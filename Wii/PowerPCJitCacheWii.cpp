// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitCacheWii.h"

#include <ogc/cache.h>
#include <cstdint>

namespace Wii {
namespace Jit {

void SyncGeneratedCode(void *address, size_t bytes) {
  if (!address || !bytes)
    return;

  const uintptr_t begin = reinterpret_cast<uintptr_t>(address);
  const uintptr_t alignedBegin = begin & ~uintptr_t(31);
  const uintptr_t end = begin + bytes;
  if (end < begin)
    return;
  const uintptr_t alignedEnd = (end + 31u) & ~uintptr_t(31);
  if (alignedEnd < end || alignedEnd - alignedBegin > 0xffffffffu)
    return;

  const u32 length = u32(alignedEnd - alignedBegin);
  DCFlushRange(reinterpret_cast<void *>(alignedBegin), length);
  ICInvalidateRange(reinterpret_cast<void *>(alignedBegin), length);
  ICSync();
}

}  // namespace Jit
}  // namespace Wii
