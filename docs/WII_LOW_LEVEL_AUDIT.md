# PPSSPP4Wii — Wii Low-Level Engineering Audit

**Audit target:** archived upstream source pinned by the build recipe at
`d9c9bfebd4a84a94ad167e681be14605a9187d51`.

**Purpose:** record source-backed blockers before attempting invasive CPU/GPU rewrites.
This document is not a performance claim.

## Findings

### 1. CPU execution is explicitly locked to the interpreter

The Wii build has multiple interpreter selections:

- `Wii/Main.cpp` configures `g_Config.iCpuCore` as `CPUCore::INTERPRETER`.
- `Core/MIPS/MIPS.cpp` sets `PSP_CoreParameter().cpuCore` to `CPUCore::INTERPRETER` during initialization.
- `MIPSState::UpdateCore(CPUCore)` also forces the interpreter.

The Wii source manifest includes `Core/MIPS/MIPSInt.cpp` and
`Core/MIPS/MIPSIntVFPU.cpp`, but does not list a PowerPC JIT/Dynarec translation
unit. Therefore, changing only a configuration value cannot create a working
Broadway JIT. A PPC code generator, block cache, dispatch/invalidation path,
exception and delay-slot handling, and instruction-cache synchronization must
be implemented and tested before the interpreter lock is removed.

### 2. Software rendering is selected at startup

`Wii/Main.cpp` sets `g_Config.bSoftwareRendering = true`. The Wii GX code
contains real GX operations, including textured quad drawing and texture copies,
but that is not evidence of a complete PSP GE-to-GX implementation. The current
software renderer must remain available as a correctness fallback.

### 3. Useful performance instrumentation already exists

`Wii/Perf.cpp` computes rolling snapshots for:

- emulated SPEED percentage,
- presented FPS,
- CPU/HLE percentage,
- GE percentage,
- heap free space.

When diagnostic logging is enabled it also reports draw counts, GPU stats,
GX upload counters, sprite counters, vertex-cache data, pixel-slice counts,
and memory diagnostics. This is the correct starting point for a measured
baseline; do not invent FPS values from source inspection.

### 4. Memory layout

The Wii has 24 MiB MEM1 and 64 MiB MEM2. The 3 MiB EFB is a separate embedded
framebuffer region, not general-purpose application RAM. PSP guest RAM/VRAM
reservations must not be removed as if they were unused host allocations.

## Engineering decisions

1. Keep the interpreter and software renderer as fallback paths.
2. Do not enable a nonexistent JIT by changing a setting.
3. Capture a repeatable per-game baseline before changing compiler flags or
   memory behavior.
4. Implement a minimal, correctness-first Broadway JIT as a separate backend;
   only then route selected blocks through it.
5. Implement GE-to-GX incrementally by command class and retain software
   fallback for unsupported state.
6. Validate VFPU paired-single paths against scalar reference tests before
   enabling them by default.
7. Change memory placement only after profiling demonstrates a bandwidth or
   cache-locality bottleneck.

## Reproducible source audit

Run:

```sh
python3 tools/audit_wii_backend.py /path/to/PPSSPP4Wii
```

This script checks the source configuration and the presence of performance
counters. It is a static audit, not a runtime benchmark.

## Hardware facts and references

- PPSSPP developer tools: https://www.ppsspp.org/docs/development/developer-tools/
- PPSSPP development introduction: https://www.ppsspp.org/docs/development/getting-started/
- Wii hardware overview: https://www.wiibrew.org/wiki/Hardware
- Wii memory map: https://wiibrew.org/wiki/Memory_map

## Explicitly not yet implemented or proven

- Broadway PowerPC JIT/Dynarec.
- Complete PSP GE-to-GX backend.
- Real-Wii FPS or SPEED improvements.
- Compatibility percentage across the PSP library.
- Long-duration hardware stability.
