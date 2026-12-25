// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Wii {
// GXSprite currently rejects destination blending, depth, and stencil.
// Keep the software fallback authoritative for those states.
inline bool GXSpriteStateEligible(bool textured, bool depthTest,
                                  bool stencilTest, bool blend) {
  return textured && !depthTest && !stencilTest && !blend;
}
}
