// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitEmitter.h"

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>

namespace {
struct TestMIPSStateLayout {
  uint32_t r[32];
  uint32_t pc;
  int32_t downcount;
};

uint32_t I(unsigned op, unsigned rs, unsigned rt, uint16_t imm) {
  return (uint32_t(op) << 26) | (uint32_t(rs) << 21) |
      (uint32_t(rt) << 16) | imm;
}

uint32_t R(unsigned rs, unsigned rt, unsigned rd, unsigned sh, unsigned fn) {
  return (uint32_t(rs) << 21) | (uint32_t(rt) << 16) |
      (uint32_t(rd) << 11) | (uint32_t(sh) << 6) | fn;
}

uint32_t D(unsigned op, unsigned rt, unsigned ra, int32_t imm) {
  return (uint32_t(op) << 26) | (uint32_t(rt) << 21) |
      (uint32_t(ra) << 16) | (uint32_t(imm) & 0xffffu);
}
}

int main() {
  using Wii::Jit::EmitResult;
  using Wii::Jit::EmitStatus;

  const uint32_t guest[] = {
    I(9, 0, 8, 5),                 // addiu r8,r0,5
    I(9, 8, 9, uint16_t(-3)),     // addiu r9,r8,-3
    R(8, 9, 10, 0, 33),           // addu r10,r8,r9
    R(0, 10, 11, 1, 0),           // sll r11,r10,1
  };
  uint32_t code[160] = {};
  const uint32_t startPC = 0x08804000u;
  EmitResult result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      code, sizeof(code) / sizeof(code[0]));

  assert(result.status == EmitStatus::Ok);
  assert(result.guestInstructions == 4);
  assert(result.nextPC == startPC + 16);
  assert(result.codeWords > 7);
  assert(code[result.codeWords - 1] == 0x4e800020u);  // blr
  assert(code[0] == D(14, 4, 0, 0));                 // zero-valued guest r0
  assert(code[1] == D(14, 6, 4, 5));                 // addi r6,r4,5

  // All MIPS variable shifts must mask the count to five bits before
  // using PowerPC's variable-shift instructions.
  const uint32_t variableShifts[] = {
    R(12, 13, 14, 0, 4),  // sllv
    R(12, 13, 14, 0, 6),  // srlv
    R(12, 13, 14, 0, 7),  // srav
  };
  for (size_t i = 0; i < sizeof(variableShifts) / sizeof(variableShifts[0]); ++i) {
    result = Wii::Jit::EmitStraightLine(
        &variableShifts[i], 1, startPC,
        int32_t(offsetof(TestMIPSStateLayout, pc)),
        int32_t(offsetof(TestMIPSStateLayout, downcount)),
        code, sizeof(code) / sizeof(code[0]));
    assert(result.status == EmitStatus::Ok);
    assert(code[2] == 0x54a506feu);  // rlwinm r5,r5,0,27,31
  }

  // No generated store may modify the architecturally constant MIPS r0.
  for (size_t i = 0; i < result.codeWords; ++i) {
    const uint32_t word = code[i];
    if ((word >> 26) == 36 && ((word >> 16) & 0xffffu) == 0)
      assert(false && "emitter attempted to store guest r0");
  }

  // Branches are a hard block boundary and must not publish partial code.
  uint32_t guarded[16];
  for (size_t i = 0; i < 16; ++i)
    guarded[i] = 0xdeadbeefu;
  const uint32_t branch[] = {I(4, 1, 2, 1)};
  result = Wii::Jit::EmitStraightLine(
      branch, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::UnsupportedInstruction);
  assert(result.failedInstruction == 0 && result.codeWords == 0);
  for (size_t i = 0; i < 16; ++i)
    assert(guarded[i] == 0xdeadbeefu);

  // Signed add/addi can raise MIPS overflow exceptions, so they remain
  // on the interpreter path until the JIT has exact exception semantics.
  const uint32_t signedAddi[] = {I(8, 4, 5, 1)};
  result = Wii::Jit::EmitStraightLine(
      signedAddi, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::UnsupportedInstruction);

  const uint32_t signedAdd[] = {R(4, 5, 6, 0, 32)};
  result = Wii::Jit::EmitStraightLine(
      signedAdd, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::UnsupportedInstruction);

  // Memory operations remain on the interpreter path in this first tier.
  const uint32_t load[] = {I(35, 4, 5, 0)};
  result = Wii::Jit::EmitStraightLine(
      load, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::UnsupportedInstruction);

  // A too-small output buffer must not receive a truncated function.
  for (size_t i = 0; i < 16; ++i)
    guarded[i] = 0xcafebabeu;
  result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 1);
  assert(result.status == EmitStatus::OutputTooSmall);
  for (size_t i = 0; i < 16; ++i)
    assert(guarded[i] == 0xcafebabeu);

  // Invalid state offsets are rejected before code generation.
  result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      0x10000, int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::InvalidArgument);

  // State fields may not alias the architectural GPR array or each other.
  result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      0, int32_t(offsetof(TestMIPSStateLayout, downcount)), guarded, 16);
  assert(result.status == EmitStatus::InvalidArgument);
  result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, pc)), guarded, 16);
  assert(result.status == EmitStatus::InvalidArgument);

  // MIPS instruction addresses must be word-aligned.
  result = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC + 1,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)), guarded, 16);
  assert(result.status == EmitStatus::InvalidArgument);

  puts("PASS: Broadway emitter host tests (integer subset, PC/downcount epilogue, unsupported-op fallback, and no partial writes).");
  return 0;
}
