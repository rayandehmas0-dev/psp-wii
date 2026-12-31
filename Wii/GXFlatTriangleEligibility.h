// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>

namespace Wii {
// This is deliberately a narrow admission gate for the first hardware
// triangle path. Every unsupported state remains on the software rasterizer.
inline bool GXFlatTriangleStateEligible(
    bool through, bool clearMode, bool textured,
    bool colorTest, bool alphaTest, bool stencilTest, bool depthTest,
    bool blending, bool logicOp, bool colorDoubling, bool fog,
    bool colorMasked, bool uniformColor, bool integerVertices,
    unsigned framebufferFormat, unsigned width, unsigned height) {
  return through && !clearMode && !textured &&
      !colorTest && !alphaTest && !stencilTest && !depthTest &&
      !blending && !logicOp && !colorDoubling && !fog && !colorMasked &&
      uniformColor && integerVertices && framebufferFormat == 0 &&
      width >= 16 && height >= 16 && width <= 512 && height <= 272 &&
      uint64_t(width) * uint64_t(height) >= 8192;
}
}
