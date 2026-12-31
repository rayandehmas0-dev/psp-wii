// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitEmitter.h"

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace {
struct TestMIPSStateLayout {
  uint32_t r[32];
  // Match the real MIPSState offsets touched by generated code.
  uint32_t reserved[209];
  uint32_t pc;
  uint32_t lo;
  uint32_t hi;
  uint32_t fcr31;
  uint32_t fpcond;
  uint32_t other5;
  uint32_t nextPC;
  int32_t downcount;
};
static_assert(offsetof(TestMIPSStateLayout, pc) == 964, "test PC offset");
static_assert(offsetof(TestMIPSStateLayout, lo) == 968, "test LO offset");
static_assert(offsetof(TestMIPSStateLayout, hi) == 972, "test HI offset");
static_assert(offsetof(TestMIPSStateLayout, downcount) == 992, "test downcount offset");

uint32_t I(unsigned op, unsigned rs, unsigned rt, uint16_t imm) {
  return (uint32_t(op) << 26) | (uint32_t(rs) << 21) |
      (uint32_t(rt) << 16) | imm;
}

uint32_t R(unsigned rs, unsigned rt, unsigned rd, unsigned sh, unsigned fn) {
  return (uint32_t(rs) << 21) | (uint32_t(rt) << 16) |
      (uint32_t(rd) << 11) | (uint32_t(sh) << 6) | fn;
}

uint32_t Special3(unsigned rs, unsigned rt, unsigned rd,
                  unsigned sh, unsigned fn) {
  return (31u << 26) | (uint32_t(rs) << 21) | (uint32_t(rt) << 16) |
      (uint32_t(rd) << 11) | (uint32_t(sh) << 6) | fn;
}

uint32_t D(unsigned op, unsigned rt, unsigned ra, int32_t imm) {
  return (uint32_t(op) << 26) | (uint32_t(rt) << 21) |
      (uint32_t(ra) << 16) | (uint32_t(imm) & 0xffffu);
}

uint32_t SignExtend16(uint32_t value) {
  return uint32_t(int32_t(int16_t(value & 0xffffu)));
}

uint32_t ArithmeticShiftRight(uint32_t value, unsigned amount) {
  if (amount == 0)
    return value;
  if (amount >= 32)
    return (value & 0x80000000u) ? 0xffffffffu : 0;
  uint32_t result = value >> amount;
  if (value & 0x80000000u)
    result |= 0xffffffffu << (32 - amount);
  return result;
}

uint32_t RotateLeft(uint32_t value, unsigned amount) {
  amount &= 31;
  return amount == 0 ? value : (value << amount) | (value >> (32 - amount));
}

uint32_t CountLeadingZeros(uint32_t value) {
  unsigned count = 0;
  while (count < 32 && (value & (0x80000000u >> count)) == 0)
    ++count;
  return count;
}

uint32_t PPCMask(unsigned begin, unsigned end) {
  uint32_t mask = 0;
  for (unsigned bit = begin & 31;; bit = (bit + 1) & 31) {
    mask |= 1u << (31 - bit);
    if (bit == (end & 31))
      break;
  }
  return mask;
}

uint32_t SwapBytesInHalfwords(uint32_t value) {
  return ((value & 0xff00ff00u) >> 8) | ((value & 0x00ff00ffu) << 8);
}

uint32_t ReverseBytes(uint32_t value) {
  return ((value & 0x000000ffu) << 24) |
      ((value & 0x0000ff00u) << 8) |
      ((value & 0x00ff0000u) >> 8) |
      ((value & 0xff000000u) >> 24);
}

uint32_t LowBitMask(unsigned bits) {
  return bits >= 32 ? 0xffffffffu : ((1u << bits) - 1u);
}

// Executes the exact PPC subset emitted by PowerPCJitEmitter. This small
// test interpreter lets host CI verify generated instruction semantics
// without attempting to execute Broadway machine code on the host CPU.
bool ExecuteEmittedPPC(const uint32_t *code, size_t count,
                       TestMIPSStateLayout *state) {
  static_assert(sizeof(TestMIPSStateLayout) == 249 * sizeof(uint32_t),
                "test MIPS state must match the guest-state layout");
  uint32_t memory[sizeof(TestMIPSStateLayout) / sizeof(uint32_t)] = {};
  uint32_t host[32] = {};
  uint32_t conditionRegister = 0;
  bool carry = false;  // XER[CA] for 64-bit HI/LO arithmetic.
  memcpy(memory, state, sizeof(memory));
  host[3] = 0;  // r3 is the base address of the test state.

  for (size_t pc = 0; pc < count; ++pc) {
    const uint32_t instruction = code[pc];
    if (instruction == 0x4e800020u) {  // blr
      memcpy(state, memory, sizeof(memory));
      return true;
    }

    const unsigned primary = instruction >> 26;
    const unsigned rt = (instruction >> 21) & 31;
    const unsigned ra = (instruction >> 16) & 31;
    const unsigned rb = (instruction >> 11) & 31;
    const int32_t simm = int32_t(int16_t(instruction & 0xffffu));
    const uint32_t uimm = instruction & 0xffffu;

    switch (primary) {
      case 8:  // subfic
        host[rt] = uint32_t(simm) - host[ra];
        break;
      case 10:  // cmplwi (CR0, unsigned compare-immediate)
      case 11: {  // cmpwi (CR0, signed compare-immediate)
        const uint32_t rhs = primary == 11 ? uint32_t(simm) : uimm;
        const bool less = primary == 11
            ? int32_t(host[ra]) < simm
            : host[ra] < uimm;
        const bool equal = host[ra] == rhs;
        const uint32_t cr0 = less ? 8u : (equal ? 2u : 4u);
        conditionRegister = cr0 << 28;
        break;
      }
      case 16: {  // bc, restricted to emitter's internal BO=12 branches.
        const unsigned bo = (instruction >> 21) & 31;
        const unsigned bi = (instruction >> 16) & 31;
        const int32_t displacement = int32_t(int16_t(instruction & 0xfffcu));
        if (bo != 12 && bo != 4 && bo != 20)
          return false;
        const bool condition = ((conditionRegister >> (31 - bi)) & 1u) != 0;
        if (bo == 20 || (bo == 12 && condition) || (bo == 4 && !condition))
          pc = size_t(int64_t(pc) + displacement / 4 - 1);
        break;
      }
      case 14:  // addi
      case 15: {  // addis
        const uint32_t base = ra == 0 ? 0 : host[ra];
        const uint32_t immediate = SignExtend16(instruction);
        host[rt] = base + (primary == 15 ? (immediate << 16) : immediate);
        break;
      }
      case 24:  // ori
        host[ra] = host[rt] | uimm;
        break;
      case 26:  // xori
        host[ra] = host[rt] ^ uimm;
        break;
      case 28:  // andi.
        host[ra] = host[rt] & uimm;
        break;
      case 32:  // lwz
      case 36: {  // stw
        const int64_t address = int64_t(host[ra]) + simm;
        if (address < 0 || (address & 3) != 0 ||
            uint64_t(address / 4) >= sizeof(memory) / sizeof(memory[0]))
          return false;
        if (primary == 32)
          host[rt] = memory[address / 4];
        else
          memory[address / 4] = host[rt];
        break;
      }
      case 23: {  // rlwnm
        const unsigned begin = (instruction >> 6) & 31;
        const unsigned end = (instruction >> 1) & 31;
        host[ra] = RotateLeft(host[rt], host[rb] & 31) & PPCMask(begin, end);
        break;
      }
      case 20: {  // rlwimi
        const unsigned shift = (instruction >> 11) & 31;
        const unsigned begin = (instruction >> 6) & 31;
        const unsigned end = (instruction >> 1) & 31;
        const uint32_t mask = PPCMask(begin, end);
        host[ra] = (host[ra] & ~mask) | (RotateLeft(host[rt], shift) & mask);
        break;
      }
      case 21: {  // rlwinm
        const unsigned shift = (instruction >> 11) & 31;
        const unsigned begin = (instruction >> 6) & 31;
        const unsigned end = (instruction >> 1) & 31;
        host[ra] = RotateLeft(host[rt], shift) & PPCMask(begin, end);
        break;
      }
      case 31: {
        const unsigned xo = (instruction >> 1) & 0x3ff;
        const unsigned rs = rt;
        switch (xo) {
          case 0:    // cmpw (CR0)
          case 32:   // cmplw (CR0)
            {
              const uint32_t lhs = host[ra];
              const uint32_t rhs = host[rb];
              const bool less = xo == 0 ? int32_t(lhs) < int32_t(rhs) : lhs < rhs;
              const bool equal = lhs == rhs;
              const uint32_t cr0 = less ? 8u : (equal ? 2u : 4u);
              conditionRegister = cr0 << 28;
            }
            break;
          case 19:  // mfcr
            host[rt] = conditionRegister;
            break;
          case 10: {  // addc: add and record carry-out in XER[CA].
            const uint64_t sum = uint64_t(host[ra]) + uint64_t(host[rb]);
            host[rt] = uint32_t(sum);
            carry = (sum >> 32) != 0;
            break;
          }
          case 138: {  // adde: add with carry-in and record carry-out.
            const uint64_t sum = uint64_t(host[ra]) + uint64_t(host[rb]) +
                uint64_t(carry);
            host[rt] = uint32_t(sum);
            carry = (sum >> 32) != 0;
            break;
          }
          case 8: {  // subfc: RB - RA; CA means no borrow.
            const uint64_t lhs = host[rb];
            const uint64_t rhs = host[ra];
            host[rt] = uint32_t(lhs - rhs);
            carry = lhs >= rhs;
            break;
          }
          case 136: {  // subfe: RB - RA - (1 - CA).
            const uint64_t lhs = host[rb];
            const uint64_t rhs = uint64_t(host[ra]) + (carry ? 0u : 1u);
            host[rt] = uint32_t(lhs - rhs);
            carry = lhs >= rhs;
            break;
          }
          case 266:  // add
            host[rt] = host[ra] + host[rb];
            break;
          case 40:  // subf: RB - RA
            host[rt] = host[rb] - host[ra];
            break;
          case 28:  // and
            host[ra] = host[rs] & host[rb];
            break;
          case 444:  // or
            host[ra] = host[rs] | host[rb];
            break;
          case 316:  // xor
            host[ra] = host[rs] ^ host[rb];
            break;
          case 124:  // nor
            host[ra] = ~(host[rs] | host[rb]);
            break;
          case 824:  // srawi
            host[ra] = ArithmeticShiftRight(host[rs], rb);
            break;
          case 954:  // extsb
            host[ra] = uint32_t(int32_t(int8_t(host[rs] & 0xffu)));
            break;
          case 922:  // extsh
            host[ra] = uint32_t(int32_t(int16_t(host[rs] & 0xffffu)));
            break;
          case 26:   // cntlzw
            host[ra] = CountLeadingZeros(host[rs]);
            break;
          case 24:  // slw
            host[ra] = (host[rb] & 0x20u) ? 0 : host[rs] << (host[rb] & 31);
            break;
          case 536:  // srw
            host[ra] = (host[rb] & 0x20u) ? 0 : host[rs] >> (host[rb] & 31);
            break;
          case 792:  // sraw
            host[ra] = ArithmeticShiftRight(host[rs], host[rb] & 63);
            break;
          case 75: {  // mulhw
            const int64_t product = int64_t(int32_t(host[ra])) *
                int64_t(int32_t(host[rb]));
            host[rt] = uint32_t(uint64_t(product) >> 32);
            break;
          }
          case 11: {  // mulhwu
            const uint64_t product = uint64_t(host[ra]) * uint64_t(host[rb]);
            host[rt] = uint32_t(product >> 32);
            break;
          }
          case 235: {  // mullw
            const uint64_t product = uint64_t(host[ra]) * uint64_t(host[rb]);
            host[rt] = uint32_t(product);
            break;
          }
          case 491: {  // divw
            const int32_t dividend = int32_t(host[ra]);
            const int32_t divisor = int32_t(host[rb]);
            if (divisor == 0 ||
                (host[ra] == 0x80000000u && host[rb] == 0xffffffffu))
              return false;
            host[rt] = uint32_t(dividend / divisor);
            break;
          }
          case 459:  // divwu
            if (host[rb] == 0)
              return false;
            host[rt] = host[ra] / host[rb];
            break;
          default:
            return false;
        }
        break;
      }
      default:
        return false;
    }
  }
  return false;  // Every emitted function must terminate with blr.
}

void TestHiLoInstruction(uint32_t guestInstruction, uint32_t source1,
                         uint32_t source2, uint32_t initialLo,
                         uint32_t initialHi, uint32_t expectedLo,
                         uint32_t expectedHi, uint32_t expectedR3) {
  using Wii::Jit::EmitResult;
  using Wii::Jit::EmitStatus;
  TestMIPSStateLayout state = {};
  state.r[1] = source1;
  state.r[2] = source2;
  state.r[3] = 0x13579bdfu;
  state.lo = initialLo;
  state.hi = initialHi;
  state.downcount = 100;
  const uint32_t guestPC = 0x08804000u;
  uint32_t code[Wii::Jit::kMaxEmittedWords] = {};
  const EmitResult result = Wii::Jit::EmitStraightLine(
      &guestInstruction, 1, guestPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      code, sizeof(code) / sizeof(code[0]));
  assert(result.status == EmitStatus::Ok);
  if (!ExecuteEmittedPPC(code, result.codeWords, &state)) {
    std::fprintf(stderr, "PPC execution failed guest=%08x rs=%08x rt=%08x emitted=%zu words\\n",
        guestInstruction, source1, source2, result.codeWords);
    for (size_t i = 0; i < result.codeWords; ++i)
      std::fprintf(stderr, "  [%02zu] %08x\\n", i, code[i]);
    assert(false && "generated PPC test interpreter rejected an instruction or branch");
  }
  if (state.lo != expectedLo || state.hi != expectedHi) {
    std::fprintf(stderr,
        "HI/LO mismatch guest=%08x rs=%08x rt=%08x got LO=%08x HI=%08x expected LO=%08x HI=%08x\\n",
        guestInstruction, source1, source2, state.lo, state.hi,
        expectedLo, expectedHi);
  }
  assert(state.lo == expectedLo && state.hi == expectedHi);
  assert(state.r[3] == expectedR3);
  assert(state.r[0] == 0);
  assert(state.pc == guestPC + 4 && state.downcount == 99);
}

void TestConditionalMoveInstruction(uint32_t guestInstruction,
                                    uint32_t source, uint32_t condition,
                                    uint32_t initialDestination,
                                    uint32_t expectedDestination) {
  using Wii::Jit::EmitResult;
  using Wii::Jit::EmitStatus;
  TestMIPSStateLayout state = {};
  state.r[1] = source;
  state.r[2] = condition;
  state.r[3] = initialDestination;
  state.downcount = 100;
  const uint32_t guestPC = 0x08804000u;
  uint32_t code[32] = {};
  const EmitResult result = Wii::Jit::EmitStraightLine(
      &guestInstruction, 1, guestPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      code, sizeof(code) / sizeof(code[0]));
  assert(result.status == EmitStatus::Ok);
  assert(ExecuteEmittedPPC(code, result.codeWords, &state));
  assert(state.r[3] == expectedDestination);
  assert(state.r[0] == 0);
  assert(state.pc == guestPC + 4 && state.downcount == 99);
}

void TestOneInstruction(uint32_t guestInstruction, unsigned destination,
                        uint32_t source1, uint32_t source2,
                        uint32_t expected) {
  using Wii::Jit::EmitResult;
  using Wii::Jit::EmitStatus;
  TestMIPSStateLayout state = {};
  state.r[1] = source1;
  state.r[2] = source2;
  state.downcount = 100;
  const uint32_t guestPC = 0x08804000u;
  uint32_t code[32] = {};
  EmitResult result = Wii::Jit::EmitStraightLine(
      &guestInstruction, 1, guestPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      code, sizeof(code) / sizeof(code[0]));
  assert(result.status == EmitStatus::Ok);
  assert(ExecuteEmittedPPC(code, result.codeWords, &state));
  assert(state.r[destination] == expected);
  assert(state.r[0] == 0);
  assert(state.pc == guestPC + 4);
  assert(state.downcount == 99);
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

  // NOPs must not split otherwise eligible straight-line blocks. They emit
  // no host instruction, but still count toward guest PC and downcount.
  {
    const uint32_t withNops[] = {0u, I(9, 1, 6, 5), 0u};
    TestMIPSStateLayout nopState = {};
    nopState.r[1] = 0x1000u;
    nopState.r[6] = 0xdeadbeefu;
    nopState.downcount = 9;
    result = Wii::Jit::EmitStraightLine(
        withNops, sizeof(withNops) / sizeof(withNops[0]), startPC,
        int32_t(offsetof(TestMIPSStateLayout, pc)),
        int32_t(offsetof(TestMIPSStateLayout, downcount)),
        code, sizeof(code) / sizeof(code[0]));
    assert(result.status == EmitStatus::Ok);
    assert(result.guestInstructions == 3);
    assert(Wii::Jit::IsSupportedInstruction(0u));
    assert(ExecuteEmittedPPC(code, result.codeWords, &nopState));
    assert(nopState.r[6] == 0x1005u);
    assert(nopState.r[0] == 0);
    assert(nopState.pc == startPC + 12);
    assert(nopState.downcount == 6);
  }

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

  // A signed/unsigned compare takes six PPC words at the worst case.
  uint32_t maximumBlock[Wii::Jit::kMaxBlockInstructions];
  uint32_t maximumCode[Wii::Jit::kMaxEmittedWords];
  for (size_t i = 0; i < Wii::Jit::kMaxBlockInstructions; ++i)
    maximumBlock[i] = R(1, 2, 3, 0, 42);
  for (size_t i = 0; i < sizeof(maximumCode) / sizeof(maximumCode[0]); ++i)
    maximumCode[i] = 0xa5a5a5a5u;
  result = Wii::Jit::EmitStraightLine(
      maximumBlock, Wii::Jit::kMaxBlockInstructions, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      maximumCode, sizeof(maximumCode) / sizeof(maximumCode[0]));
  assert(result.status == EmitStatus::Ok);
  assert(result.guestInstructions == Wii::Jit::kMaxBlockInstructions);
  assert(result.codeWords == Wii::Jit::kMaxBlockInstructions * 6 + 7);
  assert(maximumCode[result.codeWords - 1] == 0x4e800020u);

  // A full block of the most expensive supported operation must fit the
  // fixed emitter staging array and the per-slot executable cache.
  for (size_t i = 0; i < Wii::Jit::kMaxBlockInstructions; ++i)
    maximumBlock[i] = R(1, 2, 3, 0, 44);
  result = Wii::Jit::EmitStraightLine(
      maximumBlock, Wii::Jit::kMaxBlockInstructions, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      maximumCode, sizeof(maximumCode) / sizeof(maximumCode[0]));
  assert(result.status == EmitStatus::Ok);
  assert(result.codeWords == Wii::Jit::kMaxBlockInstructions * 7 + 7);
  assert(result.codeWords <= Wii::Jit::kMaxEmittedWords);
  assert(maximumCode[result.codeWords - 1] == 0x4e800020u);

  // A full block of the new 10-word HI/LO accumulate operation fits
  // the bounded emitter staging and executable cache slot.
  for (size_t i = 0; i < Wii::Jit::kMaxBlockInstructions; ++i)
    maximumBlock[i] = R(1, 2, 0, 0, 28);
  result = Wii::Jit::EmitStraightLine(
      maximumBlock, Wii::Jit::kMaxBlockInstructions, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      maximumCode, sizeof(maximumCode) / sizeof(maximumCode[0]));
  assert(result.status == EmitStatus::Ok);
  assert(result.codeWords == Wii::Jit::kMaxBlockInstructions * 10 + 7);
  assert(result.codeWords <= Wii::Jit::kMaxEmittedWords);
  assert(maximumCode[result.codeWords - 1] == 0x4e800020u);

  // A full block of the 26-word signed DIV path remains inside the
  // enlarged but bounded executable cache slot.
  for (size_t i = 0; i < Wii::Jit::kMaxBlockInstructions; ++i)
    maximumBlock[i] = R(1, 2, 0, 0, 26);
  result = Wii::Jit::EmitStraightLine(
      maximumBlock, Wii::Jit::kMaxBlockInstructions, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      maximumCode, sizeof(maximumCode) / sizeof(maximumCode[0]));
  assert(result.status == EmitStatus::Ok);
  assert(result.codeWords <= Wii::Jit::kMaxEmittedWords);
  assert(result.codeWords == Wii::Jit::kMaxBlockInstructions * 26 + 7);
  assert(maximumCode[result.codeWords - 1] == 0x4e800020u);

  // No generated store may modify the architecturally constant MIPS r0.
  // Inspect the maximum-block output, not the earlier small output buffer.
  for (size_t i = 0; i < result.codeWords; ++i) {
    const uint32_t word = maximumCode[i];
    // stw with base r3 and displacement zero would overwrite MIPS r[0].
    if ((word >> 26) == 36 && ((word >> 16) & 0xffffu) == 3)
      assert(false && "emitter attempted to store guest r0");
  }

  // Execute a dependent multi-instruction block. This checks that later
  // generated instructions observe earlier guest-register writes.
  TestMIPSStateLayout blockState = {};
  blockState.downcount = 50;
  const EmitResult blockResult = Wii::Jit::EmitStraightLine(
      guest, sizeof(guest) / sizeof(guest[0]), startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      code, sizeof(code) / sizeof(code[0]));
  assert(blockResult.status == EmitStatus::Ok);
  assert(ExecuteEmittedPPC(code, blockResult.codeWords, &blockState));
  assert(blockState.r[0] == 0 && blockState.r[8] == 5);
  assert(blockState.r[9] == 2 && blockState.r[10] == 7);
  assert(blockState.r[11] == 14);
  assert(blockState.pc == startPC + 16 && blockState.downcount == 46);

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

  // This Wii interpreter implements ADD/ADDI with wrapping arithmetic.
  const uint32_t signedAddi[] = {I(8, 4, 5, 1)};
  result = Wii::Jit::EmitStraightLine(
      signedAddi, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::Ok);

  const uint32_t signedAdd[] = {R(4, 5, 6, 0, 32)};
  result = Wii::Jit::EmitStraightLine(
      signedAdd, 1, startPC,
      int32_t(offsetof(TestMIPSStateLayout, pc)),
      int32_t(offsetof(TestMIPSStateLayout, downcount)),
      guarded, 16);
  assert(result.status == EmitStatus::Ok);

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

  // Execute generated Broadway words in the host-side PPC semantic harness
  // and compare against expected MIPS results, including wraparound and
  // variable-shift counts with high bits set.
  TestOneInstruction(I(8, 1, 3, 1), 3, 0x7fffffffu, 0, 0x80000000u);        // addi wrap
  TestOneInstruction(I(9, 1, 3, 0xffffu), 3, 0x80000000u, 0, 0x7fffffffu);  // addiu
  // SLTI/SLTIU now use one native PowerPC compare-immediate instruction.
  // Assert the actual opcodes as well as the end-to-end guest semantics.
  {
    const uint32_t slti = I(10, 1, 3, 0xfffeu);
    result = Wii::Jit::EmitStraightLine(
        &slti, 1, startPC,
        int32_t(offsetof(TestMIPSStateLayout, pc)),
        int32_t(offsetof(TestMIPSStateLayout, downcount)),
        code, sizeof(code) / sizeof(code[0]));
    assert(result.status == EmitStatus::Ok);
    assert((code[1] >> 26) == 11u);  // cmpwi
    const uint32_t sltiu = I(11, 1, 3, 0x8000u);
    result = Wii::Jit::EmitStraightLine(
        &sltiu, 1, startPC,
        int32_t(offsetof(TestMIPSStateLayout, pc)),
        int32_t(offsetof(TestMIPSStateLayout, downcount)),
        code, sizeof(code) / sizeof(code[0]));
    assert(result.status == EmitStatus::Ok);
    assert((code[1] >> 26) == 10u);  // cmplwi
  }
  TestOneInstruction(I(10, 1, 3, 0xfffeu), 3, 0xfffffffdu, 0, 1u);          // slti
  // This Wii interpreter zero-extends SLTIU's immediate. Exercise both
  // sides of the 16-bit boundary so accidental sign extension is detected.
  TestOneInstruction(I(11, 1, 3, 0xfffeu), 3, 0xfffffffdu, 0, 0u);          // sltiu: high unsigned source
  TestOneInstruction(I(11, 1, 3, 0xfffeu), 3, 0x0000fffdu, 0, 1u);          // sltiu: below 65534
  TestOneInstruction(I(11, 1, 3, 0xfffeu), 3, 0x0000ffffu, 0, 0u);          // sltiu: above 65534
  TestOneInstruction(I(11, 1, 3, 0x8000u), 3, 0x00007fffu, 0, 1u);          // sltiu: 0x8000 immediate
  TestOneInstruction(I(11, 1, 3, 0x8000u), 3, 0x00008000u, 0, 0u);          // sltiu: equality
  TestOneInstruction(I(12, 1, 3, 0xf00fu), 3, 0x89abcdefu, 0, 0x0000c00fu); // andi
  TestOneInstruction(I(13, 1, 3, 0xf00fu), 3, 0x89abcdefu, 0, 0x89abfdefu); // ori
  TestOneInstruction(I(14, 1, 3, 0xf00fu), 3, 0x89abcdefu, 0, 0x89ab3de0u); // xori
  TestOneInstruction(I(15, 0, 3, 0x8765u), 3, 0, 0, 0x87650000u);           // lui

  // These five CACHE hints are explicit no-ops in the pinned interpreter.
  TestOneInstruction(I(47, 1, 8, 0x0040u), 0, 0x08800000u, 0, 0);
  TestOneInstruction(I(47, 1, 24, 0x0040u), 0, 0x08800000u, 0, 0);
  TestOneInstruction(I(47, 1, 25, 0x0040u), 0, 0x08800000u, 0, 0);
  TestOneInstruction(I(47, 1, 27, 0x0040u), 0, 0x08800000u, 0, 0);
  TestOneInstruction(I(47, 1, 30, 0x0040u), 0, 0x08800000u, 0, 0);
  assert(Wii::Jit::IsSupportedInstruction(I(47, 1, 8, 0x0040u)));
  assert(Wii::Jit::IsSupportedInstruction(I(47, 1, 24, 0x0040u)));
  assert(Wii::Jit::IsSupportedInstruction(I(47, 1, 25, 0x0040u)));
  assert(Wii::Jit::IsSupportedInstruction(I(47, 1, 27, 0x0040u)));
  assert(Wii::Jit::IsSupportedInstruction(I(47, 1, 30, 0x0040u)));
  assert(!Wii::Jit::IsSupportedInstruction(I(47, 1, 0, 0x0040u)));
  assert(!Wii::Jit::IsSupportedInstruction(I(47, 1, 31, 0x0040u)));

  // SYNC is a zero-output instruction in this interpreter; its cycle and PC
  // are still committed by the JIT block epilogue.
  TestOneInstruction(R(0, 0, 0, 0, 15), 0, 0x12345678u, 0x87654321u, 0u);
  TestOneInstruction(R(0, 0, 0, 7, 15), 0, 0x12345678u, 0x87654321u, 0u);
  assert(Wii::Jit::IsSupportedInstruction(R(0, 0, 0, 31, 15)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 0, 0, 0, 15)));
  assert(!Wii::Jit::IsSupportedInstruction(R(0, 1, 0, 0, 15)));

  // Native signed/unsigned multiply and architectural HI/LO register moves.
  TestHiLoInstruction(R(1, 2, 0, 0, 24), 0xffffffffu, 2u, 0, 0,
                      0xfffffffeu, 0xffffffffu, 0x13579bdfu); // mult -1 * 2
  TestHiLoInstruction(R(1, 2, 0, 0, 25), 0xffffffffu, 2u, 0, 0,
                      0xfffffffeu, 1u, 0x13579bdfu); // multu 0xffffffff * 2
  TestHiLoInstruction(R(1, 2, 0, 0, 24), 0x80000000u, 0xffffffffu, 0, 0,
                      0x80000000u, 0u, 0x13579bdfu); // signed boundary
  TestHiLoInstruction(R(1, 2, 0, 0, 25), 0x80000000u, 2u, 0, 0,
                      0u, 1u, 0x13579bdfu); // unsigned high half
  TestHiLoInstruction(R(0, 0, 3, 0, 16), 0, 0, 0x12345678u, 0xdeadbeefu,
                      0x12345678u, 0xdeadbeefu, 0xdeadbeefu); // mfhi
  TestHiLoInstruction(R(0, 0, 3, 0, 18), 0, 0, 0x12345678u, 0xdeadbeefu,
                      0x12345678u, 0xdeadbeefu, 0x12345678u); // mflo
  TestHiLoInstruction(R(1, 0, 0, 0, 17), 0xa5a55a5au, 0, 0x12345678u, 0,
                      0x12345678u, 0xa5a55a5au, 0x13579bdfu); // mthi
  TestHiLoInstruction(R(1, 0, 0, 0, 19), 0x5aa5a55au, 0, 0, 0x87654321u,
                      0x5aa5a55au, 0x87654321u, 0x13579bdfu); // mtlo
  TestHiLoInstruction(R(0, 0, 0, 0, 17), 0, 0, 0, 0x12345678u,
                      0, 0, 0x13579bdfu); // mthi $zero
  TestHiLoInstruction(R(0, 0, 0, 0, 19), 0, 0, 0x12345678u, 0,
                      0, 0, 0x13579bdfu); // mtlo $zero
  TestHiLoInstruction(R(1, 2, 0, 0, 28), 0xffffffffu, 2u,
                      0xfffffffeu, 1u, 0xfffffffcu, 1u,
                      0x13579bdfu); // madd -1*2 + accumulator
  TestHiLoInstruction(R(1, 2, 0, 0, 29), 0xffffffffu, 2u,
                      0xfffffffeu, 1u, 0xfffffffcu, 3u,
                      0x13579bdfu); // maddu 0xffffffff*2 + accumulator
  TestHiLoInstruction(R(1, 2, 0, 0, 46), 0xffffffffu, 2u,
                      0x00000000u, 2u, 0x00000002u, 2u,
                      0x13579bdfu); // msub (-1*2) from 0x200000000
  TestHiLoInstruction(R(1, 2, 0, 0, 47), 0xffffffffu, 2u,
                      0x00000000u, 3u, 0x00000002u, 1u,
                      0x13579bdfu); // msubu (0xffffffff*2) from 0x300000000
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 28)));
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 29)));
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 46)));
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 47)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 2, 1, 0, 28)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 1, 24)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 0, 25)));

  // Native DIV/DIVU use guarded edge paths matching the Wii interpreter.
  TestHiLoInstruction(R(1, 2, 0, 0, 26), 10u, 3u, 0, 0,
                      3u, 1u, 0x13579bdfu); // 10 / 3
  TestHiLoInstruction(R(1, 2, 0, 0, 26), 0xfffffff9u, 3u, 0, 0,
                      0xfffffffeu, 0xffffffffu, 0x13579bdfu); // -7 / 3 (truncate toward zero)
  TestHiLoInstruction(R(1, 2, 0, 0, 26), 0x80000000u, 0xffffffffu, 0, 0,
                      0x80000000u, 0xffffffffu, 0x13579bdfu); // INT_MIN / -1
  TestHiLoInstruction(R(1, 2, 0, 0, 26), 7u, 0u, 0, 0,
                      0xffffffffu, 7u, 0x13579bdfu); // positive / zero
  TestHiLoInstruction(R(1, 2, 0, 0, 26), 0xfffffff9u, 0u, 0, 0,
                      1u, 0xfffffff9u, 0x13579bdfu); // negative / zero
  TestHiLoInstruction(R(1, 2, 0, 0, 27), 0xffffffffu, 3u, 0, 0,
                      0x55555555u, 0u, 0x13579bdfu); // UINT_MAX / 3
  TestHiLoInstruction(R(1, 2, 0, 0, 27), 0xffffu, 0u, 0, 0,
                      0xffffu, 0xffffu, 0x13579bdfu); // small / zero
  TestHiLoInstruction(R(1, 2, 0, 0, 27), 0x10000u, 0u, 0, 0,
                      0xffffffffu, 0x10000u, 0x13579bdfu); // large / zero
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 26)));
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 0, 0, 27)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 2, 1, 0, 26)));

  TestOneInstruction(R(0, 2, 3, 7, 0), 3, 0, 0x01234567u, 0x91a2b380u);     // sll
  TestOneInstruction(R(0, 2, 3, 4, 2), 3, 0, 0x81234567u, 0x08123456u);     // srl
  TestOneInstruction(R(0, 2, 3, 4, 3), 3, 0, 0x81234567u, 0xf8123456u);     // sra

  TestOneInstruction(R(1, 2, 3, 8, 2), 3, 0, 0x12345678u, 0x78123456u);     // rotr
  TestOneInstruction(R(1, 2, 3, 0, 2), 3, 0, 0x89abcdefu, 0x89abcdefu);     // rotr by zero
  TestOneInstruction(R(1, 2, 3, 1, 6), 3, 0xffffffe1u, 0x12345678u, 0x091a2b3cu); // rotrv count masked
  TestOneInstruction(R(1, 2, 3, 1, 6), 3, 0u, 0x80000001u, 0x80000001u);    // rotrv zero
  TestOneInstruction(R(1, 2, 3, 1, 6), 3, 31u, 0x80000001u, 0x00000003u);   // rotrv 31

  TestOneInstruction(Special3(0, 2, 3, 16, 32), 3, 0, 0x00000080u, 0xffffff80u);     // seb
  TestOneInstruction(Special3(0, 2, 3, 24, 32), 3, 0, 0x00008001u, 0xffff8001u);     // seh

  // EXT extracts and INS inserts MIPS bitfields using PPC rotate masks.
  TestOneInstruction(Special3(1, 2, 3, 4, 0), 2, 0xdeadbeefu, 0, 0x0000000eu); // ext 4 bits at pos 4
  TestOneInstruction(Special3(1, 2, 3, 28, 0), 2, 0xdeadbeefu, 0, 0x0000000du); // ext top nibble
  TestOneInstruction(Special3(1, 2, 31, 0, 0), 2, 0x89abcdefu, 0, 0x89abcdefu); // ext full word
  TestOneInstruction(Special3(1, 2, 15, 8, 4), 2, 0x0000000du, 0xa5a5a5a5u, 0xa5a50da5u); // ins byte
  TestOneInstruction(Special3(1, 2, 31, 0, 4), 2, 0x12345678u, 0xdeadbeefu, 0x12345678u); // ins full word
  TestOneInstruction(Special3(1, 2, 31, 31, 4), 2, 0x00000001u, 0, 0x80000000u); // ins bit 31
  assert(!Wii::Jit::IsSupportedInstruction(Special3(1, 2, 31, 1, 0))); // invalid ext range
  assert(!Wii::Jit::IsSupportedInstruction(Special3(1, 2, 3, 4, 4))); // invalid ins range

  // Differentially exercise every legal EXT position/width and every legal
  // INS start/end pair using deterministic changing source/destination words.
  uint32_t bitfieldSeed = 0x91e10da5u;
  for (unsigned pos = 0; pos < 32; ++pos) {
    for (unsigned size = 1; size <= 32 - pos; ++size) {
      bitfieldSeed = bitfieldSeed * 1664525u + 1013904223u;
      const unsigned sizeField = size - 1;
      const uint32_t ext = Special3(1, 2, sizeField, pos, 0);
      const uint32_t mask = LowBitMask(size);
      const uint32_t expected = (bitfieldSeed >> pos) & mask;
      TestOneInstruction(ext, 2, bitfieldSeed, 0, expected);
    }
  }
  for (unsigned pos = 0; pos < 32; ++pos) {
    for (unsigned end = pos; end < 32; ++end) {
      bitfieldSeed = bitfieldSeed * 1664525u + 1013904223u;
      const unsigned size = end - pos + 1;
      const uint32_t source = bitfieldSeed;
      const uint32_t oldDestination = bitfieldSeed ^ 0xa5a5a5a5u;
      const uint32_t lowMask = LowBitMask(size);
      const uint32_t fieldMask = lowMask << pos;
      const uint32_t expected = (oldDestination & ~fieldMask) |
          ((source & lowMask) << pos);
      const uint32_t ins = Special3(1, 2, end, pos, 4);
      TestOneInstruction(ins, 2, source, oldDestination, expected);
    }
  }

  // Allegrex WSBH swaps bytes within each 16-bit halfword; WSBW reverses
  // all four bytes. Exercise varied bit patterns through the PPC mask-insert
  // sequence, not only a single hand-picked value.
  const uint32_t wsbh = Special3(0, 2, 3, 2, 32);
  const uint32_t wsbw = Special3(0, 2, 3, 3, 32);
  assert(Wii::Jit::IsSupportedInstruction(wsbh));
  assert(Wii::Jit::IsSupportedInstruction(wsbw));
  TestOneInstruction(wsbh, 3, 0, 0x12345678u, 0x34127856u);
  TestOneInstruction(wsbw, 3, 0, 0x12345678u, 0x78563412u);
  TestOneInstruction(wsbh, 3, 0, 0xdeadbeefu, SwapBytesInHalfwords(0xdeadbeefu));
  TestOneInstruction(wsbw, 3, 0, 0xdeadbeefu, ReverseBytes(0xdeadbeefu));
  uint32_t shuffleSeed = 0x6d2b79f5u;
  for (unsigned i = 0; i < 256; ++i) {
    shuffleSeed = shuffleSeed * 1664525u + 1013904223u;
    TestOneInstruction(wsbh, 3, 0, shuffleSeed, SwapBytesInHalfwords(shuffleSeed));
    TestOneInstruction(wsbw, 3, 0, shuffleSeed, ReverseBytes(shuffleSeed));
  }
  assert(!Wii::Jit::IsSupportedInstruction(Special3(1, 2, 3, 2, 32)));

  // Exercise every possible low byte for SEB, including both sign regions.
  for (uint32_t value = 0; value <= 0xffu; ++value) {
    const uint32_t expected = uint32_t(int32_t(int8_t(value)));
    TestOneInstruction(Special3(0, 2, 3, 16, 32), 3, 0, value, expected);
  }
  // Halfword sign-extension boundaries cover positive, negative and all-ones.
  TestOneInstruction(Special3(0, 2, 3, 24, 32), 3, 0, 0x00007fffu, 0x00007fffu);
  TestOneInstruction(Special3(0, 2, 3, 24, 32), 3, 0, 0x00008000u, 0xffff8000u);
  TestOneInstruction(Special3(0, 2, 3, 24, 32), 3, 0, 0x0000ffffu, 0xffffffffu);
  TestOneInstruction(Special3(0, 2, 0, 16, 32), 0, 0, 0x00000080u, 0u);

  // Reserved/malformed SPECIAL3 encodings must remain on the interpreter.
  assert(!Wii::Jit::IsSupportedInstruction(Special3(1, 2, 3, 16, 32)));
  assert(!Wii::Jit::IsSupportedInstruction(Special3(0, 2, 3, 15, 32)));
  assert(!Wii::Jit::IsSupportedInstruction(Special3(0, 2, 3, 16, 33)));
  TestOneInstruction(R(1, 0, 3, 0, 22), 3, 0x00000010u, 0, 27u);              // clz
  TestOneInstruction(R(1, 0, 3, 0, 22), 3, 0u, 0, 32u);                       // clz zero
  TestOneInstruction(R(1, 0, 3, 0, 23), 3, 0xfffffff0u, 0, 28u);              // clo
  TestOneInstruction(R(1, 0, 3, 0, 23), 3, 0xffffffffu, 0, 32u);              // clo all ones
  TestOneInstruction(R(1, 2, 3, 0, 4), 3, 0xffffffe1u, 0x40000001u, 0x80000002u); // sllv
  TestOneInstruction(R(1, 2, 3, 0, 6), 3, 0xffffffe1u, 0x80000002u, 0x40000001u); // srlv
  TestOneInstruction(R(1, 2, 3, 0, 7), 3, 0xffffffe1u, 0x80000003u, 0xc0000001u); // srav

  // MOVZ/MOVN conditionally update the destination and preserve the old
  // destination value when their predicate is false.
  TestConditionalMoveInstruction(R(1, 2, 3, 0, 10), 0x12345678u, 0u,
                                 0xa5a5a5a5u, 0x12345678u); // movz true
  TestConditionalMoveInstruction(R(1, 2, 3, 0, 10), 0x12345678u, 7u,
                                 0xa5a5a5a5u, 0xa5a5a5a5u); // movz false
  TestConditionalMoveInstruction(R(1, 2, 3, 0, 11), 0x87654321u, 9u,
                                 0x5a5a5a5au, 0x87654321u); // movn true
  TestConditionalMoveInstruction(R(1, 2, 3, 0, 11), 0x87654321u, 0u,
                                 0x5a5a5a5au, 0x5a5a5a5au); // movn false
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 0, 10)));
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 0, 11)));
  assert(!Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 1, 10)));

  TestOneInstruction(R(1, 2, 3, 0, 32), 3, 0x7fffffffu, 1u, 0x80000000u); // add wrap
  TestOneInstruction(R(1, 2, 3, 0, 33), 3, 0x7fffffffu, 0x80000002u, 1u); // addu
  TestOneInstruction(R(1, 2, 3, 0, 34), 3, 2u, 3u, 0xffffffffu); // sub wrap
  TestOneInstruction(R(1, 2, 3, 0, 35), 3, 2u, 0x80000003u, 0x7fffffffu); // subu
  TestOneInstruction(R(1, 2, 3, 0, 42), 3, 0xfffffffbu, 3u, 1u); // slt
  TestOneInstruction(R(1, 2, 3, 0, 43), 3, 0xfffffffbu, 3u, 0u); // sltu

  TestOneInstruction(R(1, 2, 3, 0, 44), 3, 0x80000000u, 1u, 1u); // max signed negative vs positive
  TestOneInstruction(R(1, 2, 3, 0, 44), 3, 0x7fffffffu, 0xffffffffu, 0x7fffffffu); // max signed
  TestOneInstruction(R(1, 2, 3, 0, 44), 3, 0xffffffffu, 0xffffffffu, 0xffffffffu); // max equal
  TestOneInstruction(R(1, 2, 3, 0, 45), 3, 0x80000000u, 1u, 0x80000000u); // min signed negative vs positive
  TestOneInstruction(R(1, 2, 3, 0, 45), 3, 0x7fffffffu, 0xffffffffu, 0xffffffffu); // min signed
  TestOneInstruction(R(1, 2, 3, 0, 45), 3, 0x12345678u, 0x12345678u, 0x12345678u); // min equal
  TestOneInstruction(R(1, 2, 3, 0, 36), 3, 0x89abcdefu, 0x0ff0f0ffu, 0x09a0c0efu); // and
  TestOneInstruction(R(1, 2, 3, 0, 37), 3, 0x89abcdefu, 0x0ff0f0ffu, 0x8ffbfdffu); // or
  TestOneInstruction(R(1, 2, 3, 0, 38), 3, 0x89abcdefu, 0x0ff0f0ffu, 0x865b3d10u); // xor
  TestOneInstruction(R(1, 2, 3, 0, 39), 3, 0x89abcdefu, 0x0ff0f0ffu, 0x70040200u); // nor

  TestOneInstruction(R(1, 2, 0, 0, 33), 0, 0x7fffffffu, 0x80000002u, 0u); // writes to r0 are discarded

  assert(Wii::Jit::IsSupportedInstruction(I(8, 1, 2, 1)));
  assert(Wii::Jit::IsSupportedInstruction(Special3(0, 2, 3, 16, 32)));  // seb
  assert(Wii::Jit::IsSupportedInstruction(Special3(1, 2, 3, 4, 0)));   // ext
  assert(Wii::Jit::IsSupportedInstruction(Special3(1, 2, 15, 8, 4)));  // ins
  assert(Wii::Jit::IsSupportedInstruction(Special3(0, 2, 3, 24, 32)));  // seh
  assert(Wii::Jit::IsSupportedInstruction(R(1, 0, 3, 0, 22)));   // clz
  assert(Wii::Jit::IsSupportedInstruction(R(1, 0, 3, 0, 23)));   // clo
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 8, 2)));   // rotr
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 1, 6)));   // rotrv
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 0, 44)));   // max
  assert(Wii::Jit::IsSupportedInstruction(R(1, 2, 3, 0, 45)));   // min
  assert(!Wii::Jit::IsSupportedInstruction(I(4, 1, 2, 1)));
  puts("PASS: Broadway emitter host tests (integer ALU, HI/LO multiply/transfers, comparisons, timing epilogue, unsupported-op fallback).");
  return 0;
}
