# Wii + Dolphin validation plan

This document defines how to verify performance and compatibility without confusing a successful build with a successful emulation result.

## Current baseline (source/build facts)

- The Wii target currently selects the MIPS interpreter and software renderer at startup.
- GX is used for selected presentation/sprite paths; this is not a complete PSP GE-to-GX renderer.
- A Broadway PowerPC JIT is not present in the Wii source manifest.
- The build pipeline can compile and structurally validate a DOL, but CI does not measure real gameplay FPS.
- PSP guest RAM and guest VRAM reservations are part of the emulated machine and must not be deleted as a generic memory optimization.

Consequently, do not expect a profile-only change to deliver a large CPU or 3D performance jump. The highest-impact future work remains a correct Broadway JIT and a broader GE-to-GX backend, each with a software/interpreter fallback.

## Two distinct test targets

### Original Wii

Record:
- Console revision and video mode (480i/480p, 4:3/16:9).
- Storage device and filesystem; use the same device for repeated runs.
- Game image format (ISO/CSO/PBP), exact game ID, region, and checksum.
- PPSSPP4Wii commit and DOL SHA-256.
- FPS, emulation SPEED %, audio status, input latency observations, and crashes.
- Warm-up duration and test segment. Repeat each run at least three times.

A displayed 30 FPS is not sufficient if emulation SPEED is below 100%. Record both.

### Dolphin

Use a Wii homebrew launch path, not a native desktop PPSSPP build. Record:
- Dolphin version and host CPU/GPU.
- Wii emulated CPU clock setting, JIT/interpreter mode, and graphics backend.
- Internal resolution and V-Sync/frame pacing.
- The same DOL hash, game image, save data, and test segment as the Wii run.

Dolphin is useful for functional regression and repeatability, but it cannot certify real-Wii speed. A desktop host may conceal Broadway CPU and Hollywood GX limits.

## Minimum regression suite

| Area | Test | Pass condition |
|---|---|---|
| Launch | Start HBC app from SD and USB | No hang; correct device is selected |
| Library | Scan nested ISO, CSO, and PBP files | Valid images appear; invalid/truncated files are rejected safely |
| Game boot | Boot a homebrew or known-simple PSP title | Reaches gameplay without a loader crash |
| Controls | D-pad, face buttons, Start/Select, analog directions | Each mapped input is recognized once; no stuck input |
| Responsiveness | Repeat a fixed menu navigation sequence | No missed/repeated inputs; compare latency consistently |
| Save | Create in-game save, exit cleanly, relaunch | Save remains visible and loads |
| Save state | Save state, restart app, load state | State restores, or feature is explicitly reported unsupported |
| Storage | Repeat save test on SD and USB | Correct device path; no silent cross-device writes |
| Graphics | Test sprites, textured 3D, alpha, framebuffer effects | No major corruption; unsupported effects fall back safely |
| Stability | 20-minute repeatable gameplay loop | No crash, lockup, or steadily growing memory loss |
| Performance | Fixed scene measured three times | Report median FPS and median SPEED %, not a single best run |

Do not use save-state success as a substitute for native in-game savedata testing. They are separate systems.

## Results table

Fill this only with measured results. Use NOT TESTED instead of estimates.

| Game / ID | Image format | Device | Wii FPS | Wii SPEED % | Dolphin FPS | Controls | In-game save | Stability |
|---|---|---|---:|---:|---:|---|---|---|
| — | — | — | NOT TESTED | NOT TESTED | NOT TESTED | NOT TESTED | NOT TESTED | NOT TESTED |

## Optimization order

1. Establish the baseline above with diagnostics enabled; identify whether time is dominated by MIPS interpretation, software rasterization, texture upload, or storage.
2. Fix correctness and input/save regressions before optimizing.
3. Optimize hot interpreter/VFPU/rasterizer routines only when profiling identifies them. Keep scalar/reference paths for differential tests.
4. Add a minimal Broadway JIT as a separate backend. Start with a small integer instruction subset, test register/flag/exception behavior against the interpreter, then expand. Never select it by default until the differential suite passes.
5. Expand GE-to-GX by command/state groups. Keep software fallback for unsupported blend, depth, framebuffer, and texture states.
6. Measure texture-cache and upload changes on real hardware; avoid assuming Dolphin timings transfer to Wii.
7. Tune per-game compatibility profiles only after repeatable measurements. Do not globally enable frame skipping or remove effects as a substitute for emulation speed.

## Acceptance criteria for a performance claim

A change may be called a speed improvement only when:
- the same game, image checksum, scene, device, video mode, and build conditions were used;
- at least three runs were recorded before and after;
- median SPEED % improves without new visual/input/save regressions;
- both Wii and Dolphin results are reported separately;
- the exact commit and DOL hash are included.

Until those conditions are met, describe changes as build, safety, compatibility, or instrumentation work—not an FPS improvement.
