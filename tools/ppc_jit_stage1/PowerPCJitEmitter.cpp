// SPDX-License-Identifier: GPL-2.0-or-later
#include "Wii/PowerPCJitEmitter.h"

namespace Wii {
namespace Jit {
namespace {

static constexpr uint32_t kPPCBlr = 0x4e800020u;

inline uint32_t DForm(unsigned opcode, unsigned rt, unsigned ra, int32_t imm) {
  return (uint32_t(opcode) << 26) | (uint32_t(rt & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(imm) & 0xffffu);
}

inline uint32_t XFormArithmetic(unsigned rt, unsigned ra, unsigned rb,
                                unsigned xo) {
  return (31u << 26) | (uint32_t(rt & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(rb & 31) << 11) |
      (uint32_t(xo) << 1);
}

inline uint32_t XFormLogical(unsigned rs, unsigned ra, unsigned rb,
                             unsigned xo) {
  return (31u << 26) | (uint32_t(rs & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(rb & 31) << 11) |
      (uint32_t(xo) << 1);
}

inline uint32_t Rlwinm(unsigned rs, unsigned ra, unsigned sh,
                       unsigned mb, unsigned me) {
  return (21u << 26) | (uint32_t(rs & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(sh & 31) << 11) |
      (uint32_t(mb & 31) << 6) | (uint32_t(me & 31) << 1);
}

inline uint32_t Rlwimi(unsigned rs, unsigned ra, unsigned sh,
                       unsigned mb, unsigned me) {
  return (20u << 26) | (uint32_t(rs & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(sh & 31) << 11) |
      (uint32_t(mb & 31) << 6) | (uint32_t(me & 31) << 1);
}

inline uint32_t Rlwnm(unsigned rs, unsigned ra, unsigned rb,
                      unsigned mb, unsigned me) {
  return (23u << 26) | (uint32_t(rs & 31) << 21) |
      (uint32_t(ra & 31) << 16) | (uint32_t(rb & 31) << 11) |
      (uint32_t(mb & 31) << 6) | (uint32_t(me & 31) << 1);
}

inline uint32_t XFormCompare(unsigned ra, unsigned rb, unsigned xo) {
  return (31u << 26) | (uint32_t(ra & 31) << 16) |
      (uint32_t(rb & 31) << 11) | (uint32_t(xo) << 1);
}

inline void Append(uint32_t *words, size_t *count, uint32_t word);

inline uint32_t BForm(unsigned bo, unsigned bi, int32_t displacement) {
  return (16u << 26) | (uint32_t(bo & 31) << 21) |
      (uint32_t(bi & 31) << 16) | (uint32_t(displacement) & 0xfffcu);
}

inline size_t EmitBranch(uint32_t *words, size_t *count,
                         unsigned bo, unsigned bi) {
  const size_t position = *count;
  Append(words, count, BForm(bo, bi, 0));
  return position;
}

inline void PatchBranch(uint32_t *words, size_t branchPosition,
                        size_t targetPosition, unsigned bo, unsigned bi) {
  const int64_t displacement =
      (int64_t(targetPosition) - int64_t(branchPosition)) * 4;
  words[branchPosition] = BForm(bo, bi, int32_t(displacement));
}

inline uint32_t XFormMFCR(unsigned destination) {
  return (31u << 26) | (uint32_t(destination & 31) << 21) | (19u << 1);
}

inline bool FitsSigned16(int32_t value) {
  return value >= -32768 && value <= 32767;
}

inline void Append(uint32_t *words, size_t *count, uint32_t word) {
  words[(*count)++] = word;
}

inline void LoadGuestRegister(uint32_t *words, size_t *count,
                              unsigned guestReg, unsigned hostReg) {
  if (guestReg == 0) {
    // PowerPC D-form addi with RA=0 uses an architectural zero base.
    Append(words, count, DForm(14, hostReg, 0, 0));
  } else {
    Append(words, count, DForm(32, hostReg, 3, int32_t(guestReg * 4)));
  }
}

inline void StoreGuestRegister(uint32_t *words, size_t *count,
                               unsigned guestReg, unsigned hostReg) {
  if (guestReg != 0)
    Append(words, count, DForm(36, hostReg, 3, int32_t(guestReg * 4)));
}

inline void LoadMIPSStateWord(uint32_t *words, size_t *count,
                              unsigned hostReg, int32_t offset) {
  Append(words, count, DForm(32, hostReg, 3, offset));
}

inline void StoreMIPSStateWord(uint32_t *words, size_t *count,
                               unsigned hostReg, int32_t offset) {
  Append(words, count, DForm(36, hostReg, 3, offset));
}

bool EmitOne(uint32_t op, uint32_t *words, size_t *count) {
  // NOP is a real, common MIPS instruction encoding. It emits no PPC
  // operation; the block epilogue still advances PC and downcount for it.
  if (op == 0)
    return true;

  const unsigned primary = op >> 26;
  const unsigned rs = (op >> 21) & 31;
  const unsigned rt = (op >> 16) & 31;
  const unsigned rd = (op >> 11) & 31;
  const unsigned shamt = (op >> 6) & 31;
  const unsigned fn = op & 63;
  const int32_t simm = int32_t(int16_t(op & 0xffffu));
  const uint32_t uimm = op & 0xffffu;

  // The pinned Wii interpreter's SYNC handler only advances the guest PC.
  // The block epilogue performs that update and charges its guest cycle.
  if (primary == 0 && fn == 15 && rs == 0 && rt == 0 && rd == 0)
    return true;

  // The Wii interpreter's ADDI handler wraps just like ADDIU; it does not
  // dispatch an overflow exception, so these encodings share PPC ADDI.
  if (primary == 8 || primary == 9 || primary == 12 ||
      primary == 13 || primary == 14) {
    LoadGuestRegister(words, count, rs, 4);
    if (primary == 8 || primary == 9)
      Append(words, count, DForm(14, 6, 4, simm));  // addi/addiu
    else if (primary == 12)
      Append(words, count, DForm(28, 4, 6, int32_t(uimm)));  // andi.
    else if (primary == 13)
      Append(words, count, DForm(24, 4, 6, int32_t(uimm)));  // ori
    else
      Append(words, count, DForm(26, 4, 6, int32_t(uimm)));  // xori
    StoreGuestRegister(words, count, rt, 6);
    return true;
  }

  if (primary == 10 || primary == 11) {  // slti/sltiu
    LoadGuestRegister(words, count, rs, 4);
    // cmpi and cmpli set CR0 directly, avoiding materializing an immediate
    // in a second host register. Preserve this interpreter's distinct rules:
    // SLTI sign-extends; SLTIU compares against a zero-extended 16-bit value.
    Append(words, count, DForm(primary == 10 ? 11 : 10, 0, 4,
                               primary == 10 ? simm : int32_t(uimm)));
    Append(words, count, XFormMFCR(6));
    Append(words, count, Rlwinm(6, 6, 1, 31, 31));  // extract CR0.LT
    StoreGuestRegister(words, count, rt, 6);
    return true;
  }

  if (primary == 15) {  // lui
    if (rs != 0)
      return false;
    Append(words, count, DForm(15, 6, 0, int32_t(uimm)));  // lis
    StoreGuestRegister(words, count, rt, 6);
    return true;
  }

  // SPECIAL3 bitfield operations. EXT extracts a bounded low-width field
  // after a logical shift; INS inserts source low bits into the destination.
  if (primary == 31 && ((op & 63u) == 0u || (op & 63u) == 4u)) {
    if ((op & 63u) == 0u) {  // ext
      const unsigned size = rd + 1;
      if (shamt + size > 32)
        return false;
      LoadGuestRegister(words, count, rs, 4);
      Append(words, count, Rlwinm(4, 6, (32 - shamt) & 31, 32 - size, 31));
    } else {  // ins
      if (shamt > rd)
        return false;
      LoadGuestRegister(words, count, rt, 6);
      LoadGuestRegister(words, count, rs, 4);
      Append(words, count, Rlwimi(4, 6, shamt, 31 - rd, 31 - shamt));
    }
    StoreGuestRegister(words, count, rt, 6);
    return true;
  }

  // Allegrex byte shuffles are SPECIAL3/ALLEGREX0 encodings.
  // Four rotate-and-mask operations build the exact byte permutation.
  if (primary == 31 && (op & 63u) == 32u &&
      (shamt == 2 || shamt == 3)) {
    if (rs != 0)
      return false;
    LoadGuestRegister(words, count, rt, 4);
    if (shamt == 2) {  // wsbh: swap bytes within each halfword.
      Append(words, count, Rlwinm(4, 6, 24, 8, 15));
      Append(words, count, Rlwimi(4, 6, 8, 0, 7));
      Append(words, count, Rlwimi(4, 6, 24, 24, 31));
      Append(words, count, Rlwimi(4, 6, 8, 16, 23));
    } else {  // wsbw: reverse all four bytes.
      Append(words, count, Rlwinm(4, 6, 24, 0, 7));
      Append(words, count, Rlwimi(4, 6, 8, 8, 15));
      Append(words, count, Rlwimi(4, 6, 24, 16, 23));
      Append(words, count, Rlwimi(4, 6, 8, 24, 31));
    }
    StoreGuestRegister(words, count, rd, 6);
    return true;
  }

  // Allegrex byte/halfword sign extension. These encodings live in the
  // SPECIAL3 table and have no memory, exception, or control-flow effects.
  if (primary == 31 && (op & 63u) == 32u) {
    const unsigned subop = (op >> 6) & 31;
    if (rs != 0 || (subop != 16 && subop != 24))
      return false;
    LoadGuestRegister(words, count, rt, 4);
    Append(words, count, XFormLogical(4, 6, 0, subop == 16 ? 954 : 922));
    StoreGuestRegister(words, count, rd, 6);
    return true;
  }

  // The pinned interpreter treats these CACHE operations as no-ops.
  // Unknown functions stay interpreted to preserve its diagnostic logging.
  if (primary == 47) {
    switch (rt) {
      case 8: case 24: case 25: case 27: case 30:
        return true;
      default:
        return false;
    }
  }

  if (primary != 0)
    return false;

  // HI/LO transfers and 32x32->64 multiplies have no guest-memory,
  // exception, or control-flow effects. State offsets are compile-time
  // checked against MIPSState by the Wii runtime.
  if (fn == 10 || fn == 11) {  // movz / movn
    if (shamt != 0)
      return false;
    if (rd == 0)
      return true;
    LoadGuestRegister(words, count, rs, 4);
    LoadGuestRegister(words, count, rt, 5);
    Append(words, count, XFormCompare(5, 0, 0));  // cmpw r5,r0
    // BO=4 skips the store when EQ is false (MOVZ predicate failed);
    // BO=12 skips it when EQ is true (MOVN predicate failed).
    Append(words, count, BForm(fn == 10 ? 4 : 12, 2, 8));
    StoreGuestRegister(words, count, rd, 4);
    return true;
  }

  if (fn == 16 || fn == 18) {  // mfhi / mflo
    if (rs != 0 || rt != 0 || shamt != 0)
      return false;
    LoadMIPSStateWord(words, count, 6,
        fn == 16 ? kMIPSStateHiOffset : kMIPSStateLoOffset);
    StoreGuestRegister(words, count, rd, 6);
    return true;
  }
  if (fn == 17 || fn == 19) {  // mthi / mtlo
    if (rt != 0 || rd != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 6);
    StoreMIPSStateWord(words, count, 6,
        fn == 17 ? kMIPSStateHiOffset : kMIPSStateLoOffset);
    return true;
  }
  if (fn == 28 || fn == 29 || fn == 46 || fn == 47) {
    // MADD/MADDU/MSUB/MSUBU form a 64-bit product and add/subtract it
    // from the architectural HI:LO accumulator, modulo 2^64.
    if (rd != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 4);
    LoadGuestRegister(words, count, rt, 5);
    const bool signedMultiply = fn == 28 || fn == 46;
    Append(words, count, XFormArithmetic(6, 4, 5,
        signedMultiply ? 75 : 11));  // mulhw / mulhwu
    Append(words, count, XFormArithmetic(7, 4, 5, 235));  // mullw
    LoadMIPSStateWord(words, count, 8, kMIPSStateHiOffset);
    LoadMIPSStateWord(words, count, 9, kMIPSStateLoOffset);
    if (fn == 28 || fn == 29) {
      Append(words, count, XFormArithmetic(7, 9, 7, 10));  // addc LO
      Append(words, count, XFormArithmetic(6, 8, 6, 138)); // adde HI
    } else {
      Append(words, count, XFormArithmetic(7, 7, 9, 8));   // subfc LO
      Append(words, count, XFormArithmetic(6, 6, 8, 136)); // subfe HI
    }
    StoreMIPSStateWord(words, count, 6, kMIPSStateHiOffset);
    StoreMIPSStateWord(words, count, 7, kMIPSStateLoOffset);
    return true;
  }

  if (fn == 26) {  // div
    if (rd != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 4);  // dividend
    LoadGuestRegister(words, count, rt, 5);  // divisor
    // Establish CR0 from the divisor before taking the nonzero branch.
    // Never branch on condition flags inherited from an earlier guest op.
    Append(words, count, XFormCompare(5, 0, 0));  // cmpw divisor,0
    // A zero divisor follows the Wii interpreter's Allegrex-specific HI/LO
    // result rather than executing an undefined host divide instruction.
    const size_t nonZeroBranch = EmitBranch(words, count, 4, 2);  // bne -> nonzero
    Append(words, count, XFormCompare(4, 0, 0));  // cmpw dividend,0
    const size_t negativeBranch = EmitBranch(words, count, 12, 0);  // blt
    Append(words, count, DForm(14, 6, 0, -1));  // LO=-1 when dividend >= 0
    const size_t zeroStoreBranch = EmitBranch(words, count, 20, 0);
    const size_t negativeLabel = *count;
    Append(words, count, DForm(14, 6, 0, 1));  // LO=1 when dividend < 0
    const size_t zeroStoreLabel = *count;
    StoreMIPSStateWord(words, count, 6, kMIPSStateLoOffset);
    StoreMIPSStateWord(words, count, 4, kMIPSStateHiOffset);
    const size_t zeroDoneBranch = EmitBranch(words, count, 20, 0);

    const size_t nonZeroLabel = *count;
    PatchBranch(words, nonZeroBranch, nonZeroLabel, 4, 2);

    // divw's INT_MIN/-1 result is architecturally undefined. Match the
    // interpreter's explicit overflow result before entering the normal path.
    Append(words, count, DForm(15, 8, 0, 0x8000));  // r8=INT_MIN
    Append(words, count, XFormCompare(4, 8, 0));    // cmpw dividend,INT_MIN
    const size_t notOverflowA = EmitBranch(words, count, 4, 2);
    Append(words, count, DForm(14, 9, 0, -1));      // r9=-1
    Append(words, count, XFormCompare(5, 9, 0));    // cmpw divisor,-1
    const size_t notOverflowB = EmitBranch(words, count, 4, 2);
    StoreMIPSStateWord(words, count, 4, kMIPSStateLoOffset);
    StoreMIPSStateWord(words, count, 9, kMIPSStateHiOffset);
    const size_t overflowDoneBranch = EmitBranch(words, count, 20, 0);

    const size_t normalLabel = *count;
    PatchBranch(words, notOverflowA, normalLabel, 4, 2);
    PatchBranch(words, notOverflowB, normalLabel, 4, 2);
    Append(words, count, XFormArithmetic(6, 4, 5, 491));  // divw quotient
    Append(words, count, XFormArithmetic(7, 6, 5, 235));  // mullw quotient*divisor
    Append(words, count, XFormArithmetic(7, 7, 4, 40));   // subf remainder=dividend-product
    StoreMIPSStateWord(words, count, 6, kMIPSStateLoOffset);
    StoreMIPSStateWord(words, count, 7, kMIPSStateHiOffset);

    const size_t doneLabel = *count;
    PatchBranch(words, negativeBranch, negativeLabel, 12, 0);
    PatchBranch(words, zeroStoreBranch, zeroStoreLabel, 20, 0);
    PatchBranch(words, zeroDoneBranch, doneLabel, 20, 0);
    PatchBranch(words, overflowDoneBranch, doneLabel, 20, 0);
    return true;
  }

  if (fn == 27) {  // divu
    if (rd != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 4);  // dividend
    LoadGuestRegister(words, count, rt, 5);  // divisor
    // Establish CR0 from the divisor before taking the nonzero branch.
    Append(words, count, XFormCompare(5, 0, 0));  // cmpw divisor,0
    const size_t nonZeroBranch = EmitBranch(words, count, 4, 2);  // bne -> nonzero

    // The interpreter returns LO=0xFFFF for dividends <= 0xFFFF, and -1
    // for larger dividends, when DIVU is asked to divide by zero.
    Append(words, count, DForm(10, 0, 4, 0xffff));  // cmplwi dividend,0xffff
    const size_t largeDividendBranch = EmitBranch(words, count, 12, 1);  // bgt
    Append(words, count, DForm(24, 0, 6, 0xffff));  // ori r6,r0,0xffff
    const size_t zeroStoreBranch = EmitBranch(words, count, 20, 0);
    const size_t largeDividendLabel = *count;
    Append(words, count, DForm(14, 6, 0, -1));  // LO=0xffffffff
    const size_t zeroStoreLabel = *count;
    StoreMIPSStateWord(words, count, 6, kMIPSStateLoOffset);
    StoreMIPSStateWord(words, count, 4, kMIPSStateHiOffset);
    const size_t zeroDoneBranch = EmitBranch(words, count, 20, 0);

    const size_t nonZeroLabel = *count;
    PatchBranch(words, nonZeroBranch, nonZeroLabel, 4, 2);
    Append(words, count, XFormArithmetic(6, 4, 5, 459));  // divwu quotient
    Append(words, count, XFormArithmetic(7, 6, 5, 235));  // mullw quotient*divisor
    Append(words, count, XFormArithmetic(7, 7, 4, 40));   // subf remainder
    StoreMIPSStateWord(words, count, 6, kMIPSStateLoOffset);
    StoreMIPSStateWord(words, count, 7, kMIPSStateHiOffset);

    const size_t doneLabel = *count;
    PatchBranch(words, largeDividendBranch, largeDividendLabel, 12, 1);
    PatchBranch(words, zeroStoreBranch, zeroStoreLabel, 20, 0);
    PatchBranch(words, zeroDoneBranch, doneLabel, 20, 0);
    return true;
  }

  if (fn == 24 || fn == 25) {  // mult / multu
    if (rd != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 4);
    LoadGuestRegister(words, count, rt, 5);
    // PPC mulhw/mulhwu writes the signed/unsigned high half; mullw
    // writes the low 32 bits. The low half is identical modulo 2^32.
    Append(words, count, XFormArithmetic(6, 4, 5, fn == 24 ? 75 : 11));
    StoreMIPSStateWord(words, count, 6, kMIPSStateHiOffset);
    Append(words, count, XFormArithmetic(6, 4, 5, 235));
    StoreMIPSStateWord(words, count, 6, kMIPSStateLoOffset);
    return true;
  }

  // Fixed shifts use rt as their source. Variable shifts use rs as the
  // shift-count source and rt as the value source.
  // CLZ/CLO are Allegrex SPECIAL instructions. CLO is lowered as
  // complement followed by PowerPC count-leading-zeros.
  if (fn == 22 || fn == 23) {
    if (rt != 0 || shamt != 0)
      return false;
    LoadGuestRegister(words, count, rs, 4);
    if (fn == 23)
      Append(words, count, XFormLogical(4, 4, 4, 124));  // nor r4,r4,r4
    Append(words, count, XFormLogical(4, 6, 0, 26));  // cntlzw r6,r4
    StoreGuestRegister(words, count, rd, 6);
    return true;
  }

  switch (fn) {
    case 0:  // sll
    case 2:  // srl / rotr
    case 3:  // sra
      if ((fn == 2 && rs > 1) || (fn != 2 && rs != 0))
        return false;
      LoadGuestRegister(words, count, rt, 4);
      if (fn == 0) {
        Append(words, count, Rlwinm(4, 6, shamt, 0, 31 - shamt));
      } else if (fn == 2 && rs == 0) {
        const unsigned rotate = (32 - shamt) & 31;
        Append(words, count, Rlwinm(4, 6, rotate, shamt, 31));
      } else if (fn == 2) {  // rotr: rotate right by SH.
        const unsigned rotate = (32 - shamt) & 31;
        Append(words, count, Rlwinm(4, 6, rotate, 0, 31));
      } else {
        // srawi RA,RS,SH (XO=824).
        Append(words, count, XFormLogical(4, 6, shamt, 824));
      }
      StoreGuestRegister(words, count, rd, 6);
      return true;

    case 4:  // sllv
    case 6:  // srlv / rotrv
    case 7:  // srav
      if ((fn == 6 && shamt > 1) || (fn != 6 && shamt != 0))
        return false;
      LoadGuestRegister(words, count, rt, 4);
      LoadGuestRegister(words, count, rs, 5);
      // MIPS variable shifts use only the low five bits. PowerPC variable
      // shifts can treat a set sixth shift bit as an out-of-range shift.
      Append(words, count, Rlwinm(5, 5, 0, 27, 31));
      if (fn == 6 && shamt == 1) {
        // rotrv: negate the masked count, then rotate left by -count.
        Append(words, count, DForm(8, 5, 5, 0));  // subfic r5,r5,0
        Append(words, count, Rlwnm(4, 6, 5, 0, 31));
      } else {
        Append(words, count, XFormLogical(
            4, 6, 5, fn == 4 ? 24 : (fn == 6 ? 536 : 792)));
      }
      StoreGuestRegister(words, count, rd, 6);
      return true;

    case 32:  // add (wrapping behavior matches this interpreter)
    case 33:  // addu
    case 34:  // sub (wrapping behavior matches this interpreter)
    case 35:  // subu
    case 36:  // and
    case 37:  // or
    case 38:  // xor
    case 39:  // nor
    case 42:  // slt
    case 43:  // sltu
    case 44:  // max (signed)
    case 45:  // min (signed)
      if (shamt != 0)
        return false;
      LoadGuestRegister(words, count, rs, 4);
      LoadGuestRegister(words, count, rt, 5);
      switch (fn) {
        case 32:
        case 33:
          Append(words, count, XFormArithmetic(6, 4, 5, 266));  // add
          break;
        case 34:
        case 35:
          // subf r6,r5,r4 computes r4-r5.
          Append(words, count, XFormArithmetic(6, 5, 4, 40));
          break;
        case 36:
          Append(words, count, XFormLogical(4, 6, 5, 28));
          break;
        case 37:
          Append(words, count, XFormLogical(4, 6, 5, 444));
          break;
        case 38:
          Append(words, count, XFormLogical(4, 6, 5, 316));
          break;
        case 39:
          Append(words, count, XFormLogical(4, 6, 5, 124));
          break;
        case 42:
        case 43:
          Append(words, count, XFormCompare(4, 5, fn == 42 ? 0 : 32));
          Append(words, count, XFormMFCR(6));
          Append(words, count, Rlwinm(6, 6, 1, 31, 31));
          break;
        case 44:
        case 45:
          // Signed max/min use an internal PPC conditional branch. This is
          // host control flow only; the guest block remains straight-line.
          Append(words, count, XFormCompare(4, 5, 0));  // cmpw r4,r5
          Append(words, count, XFormLogical(4, 6, 4, 444));  // mr r6,r4
          Append(words, count, BForm(12, fn == 44 ? 1 : 0, 8));  // bgt/blt +8
          Append(words, count, XFormLogical(5, 6, 5, 444));  // mr r6,r5
          break;
      }
      StoreGuestRegister(words, count, rd, 6);
      return true;

    default:
      return false;
  }
}

}  // namespace

bool IsSupportedInstruction(uint32_t guestWord) {
  uint32_t staged[kMaxWordsPerInstruction];
  size_t count = 0;
  return EmitOne(guestWord, staged, &count);
}

EmitResult EmitStraightLine(const uint32_t *guestWords,
                            size_t guestWordCount,
                            uint32_t guestPC,
                            int32_t statePCOffset,
                            int32_t stateDowncountOffset,
                            uint32_t *output,
                            size_t outputCapacityWords) {
  EmitResult result = {EmitStatus::InvalidArgument, 0, 0, 0, guestPC};
  if (!guestWords || !output || guestWordCount == 0 ||
      guestWordCount > kMaxBlockInstructions ||
      statePCOffset < 128 || stateDowncountOffset < 128 ||
      !FitsSigned16(statePCOffset) || !FitsSigned16(stateDowncountOffset) ||
      (statePCOffset & 3) != 0 || (stateDowncountOffset & 3) != 0 ||
      statePCOffset == stateDowncountOffset || (guestPC & 3u) != 0)
    return result;

  // First pass validates every instruction using only a 26-word local
  // probe. Check the complete output size before touching the caller's buffer.
  uint32_t probe[kMaxWordsPerInstruction];
  size_t words = 0;
  for (size_t i = 0; i < guestWordCount; ++i) {
    size_t instructionWords = 0;
    if (!EmitOne(guestWords[i], probe, &instructionWords)) {
      result.status = EmitStatus::UnsupportedInstruction;
      result.failedInstruction = i;
      return result;
    }
    if (instructionWords > kMaxEmittedWords - words) {
      result.status = EmitStatus::OutputTooSmall;
      return result;
    }
    words += instructionWords;
  }

  const uint32_t nextPC = guestPC + uint32_t(guestWordCount * 4);
  const size_t finalWords = words + 7;  // fixed PC/downcount epilogue
  if (finalWords > outputCapacityWords || finalWords > kMaxEmittedWords) {
    result.status = EmitStatus::OutputTooSmall;
    return result;
  }

  // Second pass cannot fail: every guest word was just validated and there
  // is enough capacity. Emitting directly avoids a large nested stack buffer.
  words = 0;
  for (size_t i = 0; i < guestWordCount; ++i) {
    if (!EmitOne(guestWords[i], output, &words)) {
      result.status = EmitStatus::UnsupportedInstruction;
      result.failedInstruction = i;
      result.codeWords = 0;
      return result;
    }
  }

  // Commit architectural PC and the one-cycle-per-instruction downcount.
  Append(output, &words, DForm(15, 6, 0, int32_t(nextPC >> 16)));
  Append(output, &words, DForm(24, 6, 6, int32_t(nextPC & 0xffffu)));
  Append(output, &words, DForm(36, 6, 3, statePCOffset));
  Append(output, &words, DForm(32, 4, 3, stateDowncountOffset));
  Append(output, &words, DForm(14, 4, 4, -int32_t(guestWordCount)));
  Append(output, &words, DForm(36, 4, 3, stateDowncountOffset));
  Append(output, &words, kPPCBlr);

  result.status = EmitStatus::Ok;
  result.guestInstructions = guestWordCount;
  result.codeWords = words;
  result.failedInstruction = guestWordCount;
  result.nextPC = nextPC;
  return result;
}

}  // namespace Jit
}  // namespace Wii
