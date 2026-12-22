# PPSSPP4Wii — Original Wii Build

This repository builds a native Nintendo Wii Homebrew Channel executable from the archived PPSSPP4Wii source.

## Build source

- Upstream: https://github.com/geoticraft-cyber/PPSSPP4Wii
- Pinned upstream commit: `d9c9bfebd4a84a94ad167e681be14605a9187d51`
- Target: original Nintendo Wii (Broadway / Hollywood), not Wii U-only software.
- SDK: devkitPPC + libogc2 + Wii portlibs.

The build applies `tools/apply_hotpath_patch.py` and `tools/apply_psp_library_patch.py` to the pinned upstream source. Selected interpreter, guest-memory, GE, vertex, lighting, clipping and rasterizer translation units are compiled with `-O3`, while IEEE arithmetic and guest-memory ordering are preserved. The PSP library patch adds `.PBP` discovery and a bounds-checked PBP section-offset preflight, and changes the browser's default library folder to `psp/games/`.

## Broadway JIT — Stage 1

The build now compiles an experimental Broadway PowerPC code emitter for a
small straight-line MIPS integer subset and runs host regression tests for its
instruction encodings. This is a code-generation milestone only: generated
blocks are not dispatched or executed at runtime. The interpreter remains the
active CPU backend, and no FPS gain is claimed. See
docs/BROADWAY_JIT_STAGE1.md for the remaining cache, invalidation, timing,
differential-test, and real-Wii hardware gates.

## Conservative build options

- `WII_PAIRED_SINGLE=OFF` — experimental Broadway paired-single VFPU path remains disabled.
- `WII_FAST_MMU=ON`
- `WII_GX_DIRTY_UPLOAD=ON`
- `WII_CPU_PROFILING=OFF`

## CI validation

The workflow runs focused host-side regression checks, cross-compiles the Wii target, validates the DOL structure, then packages the executable with the required assets and runtime profile.

Host tests do not prove crash-free operation or performance on a physical Wii. This source still uses the MIPS interpreter and software GPU for most rendering; it does not contain a complete MIPS-to-PPC JIT or a full PSP GE-to-GX backend.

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

Copy both `apps/` and `psp/` to the root of the FAT32 SD/USB device. The browser searches recursively under `<device>:/psp/games/` for `.iso`, `.cso`, and `.pbp` images. The PSP-compatible storage layout is preserved: savedata goes in `psp/PSP/SAVEDATA/`, texture replacement files in `psp/PSP/TEXTURES/`, and PSP system data in `psp/PSP/SYSTEM/`. Emulator-specific options are stored in `psp/system/wii.ini` and `psp/system/ppsspp.ini`.

PBP support here includes filename discovery and structural preflight of the eight section offsets before the upstream PPSSPP loader receives the file. It does not, by itself, prove that every PBP subtype or protected PSN package can run. Keep the original DOL as a backup until the new build has been tested on a real Wii.

The Wii runtime trim also gates the half-second PerfSnapshot sampling behind
the performance-overlay setting. With the shipped overlay disabled, this
bookkeeping is skipped; the separate two-second memory-pressure check remains
active so disposable caches can still be released under heap pressure. See
docs/WII_CPU_MEMORY_TRIM.md for the memory allocations intentionally retained.

## Performance notes

The profile preserves movies and buffer effects, disables overlays and logging during normal play, and enables only the GX paths already guarded by the source's runtime checks. No FPS or compatibility guarantees are made. Real Wii measurements are required before changing more aggressive compiler or hardware-specific options.
