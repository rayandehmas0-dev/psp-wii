# Broadway JIT — Runtime Stage 2

## Runtime integration

The Wii build installs a bounded JIT runtime and inserts it into the real
`MIPSInterpret_RunUntil()` loop in `Core/MIPS/MIPSTables.cpp`. Generated
Broadway code is called with the current `MIPSState *` in EABI register r3.

The runtime executes straight-line blocks of 3–64 instructions; fetches live,
valid guest words; and uses a fixed 64-slot, 32-byte-aligned executable cache.
The 64 fixed code slots now reserve 6,688 bytes each (about 418 KiB total), trading a small bounded cache increase for fewer interpreter/JIT dispatches on longer eligible spans. Every cached source word is compared with live guest memory before execution,
covering self-modifying code and DMA writes even where no explicit invalidation
callback exists. Code publication synchronizes the data and instruction caches.

Branches, delay slots, guest-memory operations, syscalls, traps, coprocessor
instructions, unaccelerated VFPU commands, unsupported opcodes, debug builds
and full instruction tracing remain on the interpreter path. The VFPU still
uses interpreter dispatch, but selected arithmetic handlers now call guarded
Broadway paired-single helpers for VADD/VSUB/VMUL/VDIV/VMIN/VMAX/VSCL and the
multiply terms of VDOT/VHDP. The scalar fallback remains authoritative. Signed
and unsigned DIV/DIVU are translated with explicit zero-divisor and signed-
overflow paths that match the Wii interpreter's HI/LO results. The block budget respects downcount, CoreTiming deadlines,
the 4096-instruction stop-poll boundary and stop requests. The interpreter
rechecks the CoreTiming deadline immediately after a generated block.

## Expanded instruction set

Supported operations:
- `addi`, `addiu`, `slti`, `sltiu`, `andi`, `ori`, `xori`, `lui`
- `nop`, `sync` (zero-output instructions in the pinned interpreter; still charged in PC/downcount)
- `seb`, `seh`, `clz`, `clo` (Allegrex sign extension and leading-bit counts)
- `ext`, `ins` (validated SPECIAL3 bitfield extract/insert forms)
- `wsbh`, `wsbw` (Allegrex byte-lane shuffles via PowerPC rotate-mask instructions)
- `sll`, `srl`, `sra`, `sllv`, `srlv`, `srav`, `rotr`, `rotrv`
- `add`, `addu`, `sub`, `subu`, `slt`, `sltu`, signed `max`, `min`
- `and`, `or`, `xor`, `nor`
- `mult`, `multu`, `mfhi`, `mflo`, `mthi`, `mtlo` (native PPC multiply-high/low and checked `MIPSState` HI/LO offsets)
- VFPU `vadd`, `vsub`, `vmul`, `vdiv`, `vmin`, `vmax`, `vscl`, `vdot`, and `vhdp` use guarded paired-single arithmetic where applicable, with scalar fallback and original ordered accumulation for dot products. This is a partial VFPU fast path, not full VFPU coverage.
- `madd`, `maddu`, `msub`, `msubu` (native PPC 64-bit HI/LO accumulation using multiply-high/low and XER carry/borrow chains)
- `div`, `divu` (native PPC divide and remainder reconstruction, with guarded interpreter-compatible divide-by-zero/overflow outcomes)
- `movz`, `movn` (conditional move using CR0 and a local PPC branch)

The Wii interpreter currently performs wrapping ADD/ADDI arithmetic without
dispatching overflow exceptions; the generated instructions match that actual
interpreter behavior. Host semantic tests cover signed/unsigned comparisons,
negative values and the Wii interpreter's zero-extended SLTIU immediate semantics, including values around 0x8000 and 0xFFFF.

## Fallback and validation

The original interpreter remains authoritative for every unsupported or short
fragment. Debug builds and full instruction tracing bypass JIT. The cache picks
the largest block fitting the active timing budget. Live-word mismatches evict
old code before recompilation. Compile-time assertions protect the expected
MIPSState offsets. The generated function uses only EABI-volatile GPRs r4-r9, CR0 and XER; its translation scratch is a single-threaded static buffer to keep stack use bounded.

CI's host tests emulate the emitted PowerPC subset and verify guest state
updates. The Wii cross-build compiles the runtime, cache, cache-sync adapter
and interpreter dispatch. Passing CI does not prove the generated code has run
on a physical Wii, guarantee an FPS improvement, or certify every PSP game.
Physical Wii testing is still needed for executable-memory/cache behavior and
measured performance.

## Remaining work

This stage accelerates eligible integer-only spans up to 64 guest instructions,
including integer multiply/divide and HI/LO operations. Loads/stores and guest
branches remain interpreted; adding them safely requires memory/MMIO helpers,
precise exception behavior, and branch-delay-slot-aware block termination.
Selected VFPU arithmetic is accelerated inside interpreter handlers using
independently validated paired-single operations and scalar fallback. VDOT and
VHDP preserve the reference accumulation order; their lane multiplications use
the VMUL helper. This remains partial VFPU coverage. Graphics fidelity and
performance are separate GE-to-GX tasks; the CPU JIT does not itself improve
rendering.
 up to 64 guest instructions and lowers SLTI/SLTIU with native compare-immediate operations. Loads/stores and guest branches remain interpreted; signed/unsigned DIV still use the interpreter to preserve divide-by-zero and overflow semantics. VFPU `vadd`, `vsub`, `vmul`, `vdiv`, `vmin`, and `vmax` now have guarded Broadway paired-single fast paths; each operation validates independently against scalar reference results, and exceptional values retain the reference fallback. Further CPU gains require verified
memory helpers and branch/delay-slot-aware block termination. Graphics fidelity
and performance are separate GE-to-GX tasks; the CPU JIT does not itself
improve rendering.
