# Broadway JIT — Stage 1

## Scope

This stage adds a real PowerPC instruction emitter for a deliberately small
straight-line subset of PSP MIPS integer instructions. It is compiled into the
Wii target and is covered by a host-side encoder regression test.

Supported source instructions:

- addiu, andi, ori, xori, lui
- sll, srl, sra, sllv, srlv, srav
- addu, subu, and, or, xor, nor

The emitter uses the Wii PowerPC EABI convention: at generated-function entry,
r3 points to the emulated MIPSState. It reads and writes the emulated GPR
array in place, writes the next guest PC, subtracts one downcount cycle per
source instruction, and returns through blr.

## Safety properties

- The block is limited to 32 guest instructions.
- Variable MIPS shifts explicitly mask the guest shift count to five bits
  before using PowerPC variable-shift instructions, preserving MIPS semantics
  even when the upper bits of the source register are set.
- Branches, delay slots, loads/stores, syscalls, traps, COP1/COP2, VFPU, and
  unsupported encodings are rejected.
- Register zero is treated as a constant and is never written.
- Output is staged in a fixed-size stack buffer; failures do not publish a
  partially generated block.
- No heap-backed code cache is allocated by this emitter.
- The emitter does not modify the existing interpreter or select itself at
  runtime.

## Not yet a runtime JIT

This is JIT infrastructure, NOT yet a completed or active runtime JIT.
Generated words are not yet executed by the emulator. Runtime integration is
blocked until the following are implemented and validated:

1. Runtime ownership/allocation of the fixed-slot executable block cache in
   MEM1/MEM2, with no per-frame allocation. `Wii/PowerPCJitCache.h/.cpp` now
   provides 64 fixed slots, exact guest-source snapshots, bounded replacement,
   and guest-address range invalidation. Host tests cover source changes,
   overlap invalidation, wraparound, and ring replacement.
2. The Wii cache-sync adapter now performs aligned `DCFlushRange`,
   `ICInvalidateRange`, and `ICSync` calls after code publication. The
   PowerPC 750 instruction cache is not hardware-snooped, so this ordering is
   required. The adapter is compiled into the Wii target, but the runtime cache
   has not yet been connected to dispatch.
3. Guest code invalidation for self-modifying code, DMA writes, and PSP
   instruction-cache invalidation. The current MIPSState::InvalidateICache()
   is empty, and live instruction fetching alone is not sufficient once
   translated blocks are cached.
4. Dispatch integration that never runs past CoreTiming events, the caller's
   global tick deadline, a MIPS branch delay slot, debugger/trace boundaries,
   or a stop request. `Wii/JitBlockBudget.h` now calculates a conservative
   maximum block length from the downcount, CoreTiming deadline, 4096-instruction
   stop-poll boundary, delay-slot state, tracing/debug state, and stop request.
   Its host regression test is run by CI. This is a tested admission policy,
   not yet wired into the interpreter dispatch loop.
5. Differential tests comparing every supported instruction and generated
   block state against the existing interpreter, including register zero,
   PC wraparound, downcount, save states, and block invalidation.
6. A Wii hardware test for correctness, executable-memory permissions/cache
   behavior, and measured speed. Dolphin validation is useful but does not
   replace a physical Wii test.

Until those gates pass, the interpreter remains the only active execution
backend and the authoritative fallback. No FPS gain is claimed by Stage 1.

## Tests

CI runs tools/test_ppc_jit_emitter.py after applying the stage-one files to
the pinned upstream source. The host test compiles the emitter, checks
unsupported-op fallback and no-partial-write behavior, then interprets the
emitted PowerPC instruction subset in a small test-only semantic harness. It
compares the resulting MIPS registers, PC, and downcount against expected
results for every currently supported operation, including variable shifts
with high bits set in the count register. The Wii cross-build separately
compiles the emitter for Broadway.

The semantic harness is not a native PowerPC CPU and does not execute code on
the Wii. These tests provide stronger code-generation coverage, but do not
prove hardware cache behavior, runtime dispatch correctness, or PSP game
compatibility.
