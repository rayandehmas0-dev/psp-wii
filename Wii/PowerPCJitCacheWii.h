// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>

namespace Wii {
namespace Jit {
// Flush generated code from the data cache, invalidate matching instruction
// cache lines, then synchronize instruction fetch before execution.
void SyncGeneratedCode(void *address, size_t bytes);
}
}
