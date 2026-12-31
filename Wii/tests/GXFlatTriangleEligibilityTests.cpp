// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/GXFlatTriangleEligibility.h"
#include <cassert>
#include <cstdio>

int main() {
  using Wii::GXFlatTriangleStateEligible;
  const auto eligible = [](bool through=true, bool clear=false,
      bool textured=false, bool color=false, bool alpha=false,
      bool stencil=false, bool depth=false, bool blend=false,
      bool logic=false, bool doubled=false, bool fog=false,
      bool masked=false, bool uniform=true, bool integer=true,
      unsigned format=0, unsigned width=128, unsigned height=128) {
    return GXFlatTriangleStateEligible(through,clear,textured,color,alpha,
        stencil,depth,blend,logic,doubled,fog,masked,uniform,integer,
        format,width,height);
  };
  assert(eligible());
  assert(!eligible(false));
  assert(!eligible(true,true));
  assert(!eligible(true,false,true));
  assert(!eligible(true,false,false,true));
  assert(!eligible(true,false,false,false,true));
  assert(!eligible(true,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,true));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,false));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,false));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,1));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,0,64,64));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,0,513,128));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,0,128,273));
  assert(!eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,0,16,512));
  assert(eligible(true,false,false,false,false,false,false,false,false,false,false,false,true,true,0,128,64));
  puts("PASS: GX flat-triangle admission rejects unsupported GE state and small/invalid bounds.");
  return 0;
}
