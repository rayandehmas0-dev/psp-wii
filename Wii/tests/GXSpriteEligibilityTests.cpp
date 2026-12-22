// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/GXSpriteEligibility.h"

#include <cassert>
#include <cstdio>

int main() {
  for (int textured = 0; textured != 2; ++textured) {
    for (int depth = 0; depth != 2; ++depth) {
      for (int stencil = 0; stencil != 2; ++stencil) {
        for (int blend = 0; blend != 2; ++blend) {
          const bool expected = textured && !depth && !stencil && !blend;
          assert(Wii::GXSpriteStateEligible(textured, depth, stencil, blend) == expected);
        }
      }
    }
  }
  puts("PASS: GX sprite admission rejects untextured, depth, stencil, and blend states.");
}
