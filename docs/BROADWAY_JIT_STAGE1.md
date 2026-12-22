# Broadway JIT — Stage 1

## Scope

This stage adds a real PowerPC instruction emitter for a deliberately small
straight-line subset of PSP MIPS integer instructions. It is compiled into the
Wii target and is covered by a host-side encoder regression test.

Supported source instructions:

- addi, addiu, andi, ori, xori, lui
- sll, srl, sra, sllv, srlv, srav
- add, addu, sub, subu, and, or, xor, nor

The emitter uses the Wii PowerPC EABI convention: at generated-function entry,
r3 points to the emulated MIPSState. It reads and writes the emulated GPR
array in place, writes the next guest PC, subtracts one downcount cycle per
source instruction, and returns through blr.

## Safety properties

- The block is limited to 32 guest instructions.
- Branches, delay slots, loads/stores, syscalls, traps, COP1/COP2, VFPU, and
  unsupported encodings are rejected.
- Register zero is treated as a constant and is never written.
- Output is staged in a fixed-size stack buffer; failures do not publish a
  partially generated block.
- No heap-backed code cache is allocated by this emitter.
- The emitter does not modify the existing interpreter or select itself at
  runtime.

## Not yet a runtime JIT

This is the first code-generation layer, NOT a completed or active JIT.
Generated words are not yet executed by the emulator. Runtime integration is
blocked until the following are implemented and validated:

1. A fixed-capacity executable block cache and allocation policy suitable for
   MEM1/MEM2, with no per-frame allocation.
2. Correct instruction-cache flush/invalidation after writing generated PPC
   code, following the Wii/libogc cache contract.
3. Guest code invalidation for self-modifying code, DMA writes, and PSP
   instruction-cache invalidation. The current MIPSState::InvalidateICache()
   is empty, and live instruction fetching alone is not sufficient once
   translated blocks are cached.
4. Dispatch integration that never runs past CoreTiming events, the caller's
   global tick deadline, a MIPS branch delay slot, debugger/trace boundaries,
   or a stop request.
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
the pinned upstream source. The test compiles the emitter with the host
compiler and checks supported output, branch/memory rejection, no partial
writes, and state-offset validation. The Wii cross-build separately compiles
the same emitter for Broadway.

These tests validate code emission structure; they do not execute the generated
PowerPC function or prove PSP game compatibility.
