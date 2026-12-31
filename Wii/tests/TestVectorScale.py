#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differentially verify the actual VFPU VSCL handler after paired-single routing."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = root / "Core/MIPS/MIPSIntVFPU.cpp"
text = source.read_text(encoding="utf-8")
start = text.index("void Int_VScl(MIPSOpcode op)")
end = text.index("\n\tvoid Int_Vrnds", start)
handler = text[start:end]
assert "Wii::VectorArithmetic<2>(d, s, t, count)" in handler
assert "ApplySwizzleT(&scale, V_Single)" in handler
assert "ApplyPrefixD(d, sz)" in handler

reference = r'''
void PreviousVScl(MIPSOpcode op) {
  float s[4];
  float d[4];
  int vd = _VD;
  int vs = _VS;
  int vt = _VT;
  VectorSize sz = GetVecSize(op);
  ReadVector(s, sz, vs);
  ApplySwizzleS(s, sz);
  float scale = V(vt);
  if (currentMIPS->vfpuCtrl[VFPU_CTRL_TPREFIX] != 0xE4) {
    ApplySwizzleT(&scale, V_Single);
  }
  int n = GetNumVectorElements(sz);
  for (int i = 0; i < n; i++) {
    d[i] = s[i] * scale;
  }
  ApplyPrefixD(d, sz);
  WriteVector(d, sz, vd);
  PC += 4;
  EatPrefixes();
}
'''
code = r'''
#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cmath>
#include "Wii/VectorArithmetic.h"
struct MIPSOpcode { uint32_t encoding; operator uint32_t() const { return encoding; } };
using VectorSize = unsigned;
static constexpr unsigned V_Single=1, V_Pair=2, V_Triple=3, V_Quad=4;
static float regs[128];
static unsigned pc, sp, tp, dp;
struct FakeState { unsigned vfpuCtrl[16]; } fakeState;
static FakeState *currentMIPS = &fakeState;
#define VFPU_CTRL_TPREFIX 1
#define _VD (op.encoding & 127)
#define _VS ((op.encoding >> 8) & 127)
#define _VT ((op.encoding >> 16) & 127)
#define V(i) regs[(i)&127]
#define PC pc
#define _dbg_assert_msg_(tag,condition,...) assert(condition)
unsigned GetVecSize(MIPSOpcode op) {
  return 1 + ((op.encoding >> 7) & 1) + 2 * ((op.encoding >> 15) & 1);
}
unsigned GetNumVectorElements(unsigned n) { return n; }
void ReadVector(float *d, unsigned n, int r) {
  for (unsigned i=0;i<n;++i) d[i]=regs[(r+i)&127];
}
void WriteVector(float *d, unsigned n, int r) {
  for (unsigned i=0;i<n;++i) if (!(dp & (1u << (8+i))) || (dp & 1))
    regs[(r+i)&127]=d[i];
}
void Swizzle(float *d,unsigned n,unsigned p) {
  float v[4]; std::memcpy(v,d,n*4);
  for(unsigned i=0;i<n;++i) {
    unsigned j=(i+(p&3))%n;
    d[i]=(p&4)?-v[j]:v[j];
  }
}
void ApplySwizzleS(float*d,unsigned n){Swizzle(d,n,sp);}
void ApplySwizzleT(float*d,unsigned n){Swizzle(d,n,tp);}
void ApplyPrefixD(float*d,unsigned n) {
  if(dp&1) for(unsigned i=0;i<n;++i) {
    if(d[i]<0)d[i]=0;
    if(d[i]>1)d[i]=1;
  }
}
void EatPrefixes(){sp=tp=dp=0;}
''' + reference + handler + r'''
static uint32_t Bits(float f){uint32_t u;std::memcpy(&u,&f,4);return u;}
int main() {
  uint32_t seed=0x8137a5u;
  auto random=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
  const uint32_t special[]={0,0x80000000u,1,0x807fffffu,0x7f800000u,
    0xff800000u,0x7fc12345u,0xffc54321u,0x3f800000u,0xbf800000u};
  unsigned cases=0;
  for(unsigned trial=0;trial<25000;++trial) {
    for(unsigned n=1;n<=4;++n) {
      float initial[128];
      for(unsigned i=0;i<128;++i) {
        uint32_t bits=trial<100?special[(trial+i)%10]:random();
        std::memcpy(&initial[i],&bits,4);
      }
      unsigned vd=random()%128,vs=random()%128,vt=random()%128;
      uint32_t word=uint32_t(vd)|(uint32_t(vs)<<8)|(uint32_t(vt)<<16);
      if(n==2||n==4)word|=0x80;
      if(n>=3)word|=0x8000;
      MIPSOpcode op{word};
      unsigned savedPrefixS=random()%8,savedPrefixT=random()%8;
      unsigned savedPrefixD=(random()%16)<<8|(random()&1);
      unsigned scalarBits=trial<100?special[trial%10]:random();
      float scale;std::memcpy(&scale,&scalarBits,4);
      fakeState.vfpuCtrl[VFPU_CTRL_TPREFIX]=(trial&1)?0xe4:(random()%256);
      memcpy(regs,initial,sizeof(regs));regs[vt]=scale;
      pc=0x8804000;sp=savedPrefixS;tp=savedPrefixT;dp=savedPrefixD;
      PreviousVScl(op);
      float expected[128];memcpy(expected,regs,sizeof(expected));unsigned expectedPC=pc;
      memcpy(regs,initial,sizeof(regs));regs[vt]=scale;
      pc=0x8804000;sp=savedPrefixS;tp=savedPrefixT;dp=savedPrefixD;
      Int_VScl(op);
      for(unsigned i=0;i<128;++i) {
        if(Bits(regs[i])!=Bits(expected[i]) &&
           !(std::isnan(regs[i])&&std::isnan(expected[i]))) {
          printf("VSCL mismatch trial=%u n=%u reg=%u got=%08x expected=%08x\n",
            trial,n,i,Bits(regs[i]),Bits(expected[i]));return 1;
        }
      }
      assert(pc==expectedPC&&!sp&&!tp&&!dp);
      ++cases;
    }
  }
  printf("PASS: %u VSCL cases; sizes, scalar T-prefix, aliases, masks, NaN/Inf/subnormal payloads\n",cases);
  return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="vfpu-vscl-",dir=root) as d:
    cpp=Path(d)/"test.cpp"; exe=Path(d)/"test"
    cpp.write_text(code,encoding="utf-8")
    subprocess.run(["g++","-std=c++11","-O2","-fsanitize=undefined",
        "-fno-sanitize-recover=all","-I"+str(root),str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe.resolve())],check=True)
