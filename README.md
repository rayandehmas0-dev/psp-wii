# PPSSPP4Wii — Original Wii Build

This repository builds a native Nintendo Wii Homebrew Channel executable from the archived PPSSPP4Wii source.

## Build source

- Upstream: https://github.com/geoticraft-cyber/PPSSPP4Wii
- Pinned upstream commit: `d9c9bfebd4a84a94ad167e681be14605a9187d51`
- Target: original Nintendo Wii (Broadway / Hollywood), not Wii U-only software.
- SDK: devkitPPC + libogc2 + Wii portlibs.

The build applies `tools/apply_hotpath_patch.py` to the pinned upstream source. It compiles selected MIPS interpreter, guest memory, GE, vertex, lighting, clipping and rasterizer translation units with `-O3`, while keeping IEEE arithmetic and guest memory ordering unchanged. It compiles selected MIPS interpreter, guest memory, GE, vertex, lighting, clipping and rasterizer units with `-O3`, while keeping IEEE arithmetic and guest memory ordering unchanged.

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
apps/ppsspp-wii/wii.ini
apps/ppsspp-wii/assets/
```

Put PSP ISO/CSO files in `USB:/Disks` or `SD:/Disks`. Keep the original DOL as a backup until the new build has been tested on a real Wii.

## Performance notes

The profile preserves movies and buffer effects, disables overlays and logging during normal play, and enables only the GX paths already guarded by the source's runtime checks. No FPS or compatibility guarantees are made. Real Wii measurements are required before changing more aggressive compiler or hardware-specific options.
