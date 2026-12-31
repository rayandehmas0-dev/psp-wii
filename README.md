# PPSSPP4Wii — Original Wii Build

This repository builds a native Nintendo Wii Homebrew Channel executable from the archived PPSSPP4Wii source.

## Build source

- Upstream: https://github.com/geoticraft-cyber/PPSSPP4Wii
- Pinned upstream commit: `d9c9bfebd4a84a94ad167e681be14605a9187d51`
- Target: original Nintendo Wii (Broadway / Hollywood), not Wii U-only software.
- SDK: devkitPPC + libogc2 + Wii portlibs.

The build applies `tools/apply_hotpath_patch.py` and `tools/apply_psp_library_patch.py` to the pinned upstream source. Selected interpreter, guest-memory, GE, vertex, lighting, clipping and rasterizer translation units are compiled with `-O3`, while IEEE arithmetic and guest-memory ordering are preserved. The PSP library patch adds `.PBP` discovery and a bounds-checked PBP section-offset preflight, and changes the browser's default library folder to `psp/games/`.

## Broadway JIT — experimental runtime stage

A guarded Broadway PowerPC JIT is now connected to the Wii `MIPSInterpret_RunUntil()` execution loop. It compiles and executes bounded straight-line guest blocks containing supported Allegrex integer operations: immediate/register arithmetic and logic, signed/unsigned comparisons, fixed/variable shifts and rotate-right, NOP, signed MAX/MIN, SEB/SEH, CLZ/CLO, EXT/INS bitfield operations, and WSBH/WSBW. MAX/MIN use a small internal PowerPC conditional branch; guest control flow remains at the interpreter boundary. The runtime uses a fixed 64-slot code cache, validates cached guest instruction words against live memory before reuse, synchronizes Wii data/instruction caches after code publication, and respects the active instruction budget and interpreter stop/timing boundaries.

This is **not** a complete Allegrex JIT. Loads/stores, branches and delay slots, VFPU/coprocessor operations, traps, and unsupported instructions still fall back to the interpreter. Debug/full-trace paths also bypass the JIT. Host-side semantic tests validate the emitted PowerPC subset with a test interpreter; they do not execute Broadway machine code. A Wii cross-build verifies compilation and DOL packaging, not execution on physical hardware. No FPS improvement or game-compatibility guarantee is claimed. See `docs/BROADWAY_JIT_STAGE1.md`.

## GE → GX status

The Wii backend has a narrow guarded GX sprite bridge for selected large, axis-aligned, non-feedback sprite states. Unsupported blend, depth, and stencil states are rejected before attempting that path and remain on the software renderer. General PSP triangles, lines, and points still use the software transform/rasterization path. The sprite bridge performs EFB readback, so its net performance benefit must be measured. This is not a complete PSP GE-to-GX renderer. See `docs/GE_TO_GX_STAGE0_AUDIT.md`.

## Memory and runtime status

The runtime avoids hidden half-second performance-snapshot sampling when the performance overlay is disabled, retains the periodic memory-pressure check, and routes ordinary aligned PSP loads/stores through the precomputed Wii page table. Unaligned, partial-page, MMIO, and unsupported operations keep the reference path. This reduces redundant address translation; it does not establish total Wii process RAM use or prove a sub-40 MiB footprint. Guest PSP RAM/VRAM are not the same as the host Wii process's total memory consumption. Actual MEM1/MEM2 usage and peak allocation still require instrumentation and hardware measurement. See `docs/WII_CPU_MEMORY_TRIM.md`.

## Conservative build options

- `WII_PAIRED_SINGLE=OFF` — experimental Broadway paired-single VFPU path remains disabled.
- `WII_FAST_MMU=ON`
- `WII_GX_DIRTY_UPLOAD=ON`
- `WII_CPU_PROFILING=OFF`

## CI validation

The workflow runs focused host-side regression checks, cross-compiles the Wii target, validates the DOL structure, then packages the executable with the required assets and runtime profile.

Passing CI does not prove crash-free operation, real-Wii JIT execution, game compatibility, or performance. Physical Wii testing is still required for executable-memory/cache behavior, graphics correctness, audio timing, memory peaks, and measured frame pacing.

## Install

Extract the release ZIP to the root of a FAT32 SD card or USB device. It creates:

```
apps/ppsspp-wii/boot.dol
apps/ppsspp-wii/assets/
psp/games/
psp/PSP/SAVEDATA/
psp/PSP/SYSTEM/
psp/PSP/TEXTURES/
psp/system/wii.ini
psp/system/ppsspp.ini
```

Copy both `apps/` and `psp/` to the root of the FAT32 SD/USB device. The browser searches recursively under `<device>:/psp/games/` for `.iso`, `.cso`, and `.pbp` images. The PSP-compatible storage layout is preserved: savedata goes in `psp/PSP/SAVEDATA/`, per-game texture replacement files in `psp/PSP/TEXTURES/<GAME_ID>/`, and PSP system data in `psp/PSP/SYSTEM/`. Emulator-specific options are stored in `psp/system/wii.ini` and `psp/system/ppsspp.ini`.

PBP support here includes filename discovery and structural preflight of the eight section offsets before the upstream PPSSPP loader receives the file. It does not, by itself, prove that every PBP subtype or protected PSN package can run. Keep the original DOL as a backup until the new build has been tested on a real Wii.

## Performance notes and remaining work

The profile preserves movies and buffer effects, disables overlays and logging during normal play, and enables only GX paths already guarded by runtime checks. The next engineering work is to expand JIT coverage only with correct memory/exception/delay-slot semantics and differential tests; extend GX drawing only where framebuffer equivalence can be checked; add reliable MEM1/MEM2 and frame-time instrumentation; and validate audio, input, saves, and game compatibility on physical Wii hardware.

No 30/60 FPS, full-speed, 1.5× quality, sub-40 MiB RAM, or universal compatibility target is a measured result at this stage.
