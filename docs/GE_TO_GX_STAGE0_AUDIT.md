# PSP GE → Wii GX: Stage 0 audit

## Finding

The current Wii GX code is not yet a general PSP GE hardware renderer.

The pinned upstream source at `d9c9bfebd4a84a94ad167e681be14605a9187d51`
shows three separate paths:

1. `SoftGPU::FastRunLoop()` fetches PSP GE command words and dispatches them
   through `SoftGPU::ExecuteOp()`.
2. `GE_CMD_PRIM` validates guest geometry, then calls
   `drawEngine_->transformUnit.SubmitPrimitive()`. The primitive is marked
   dirty for the software framebuffer path.
3. `Wii::GXPresent()` is called by `Wii/Video.cpp` to present the completed
   guest framebuffer. It uploads the 480x272 guest image to GX and copies the
   EFB to the Wii XFB. This is scanout acceleration, not GE primitive
   execution.

`Wii::GXSprite()` contains a hardware sprite path in `Wii/GXRender.cpp`,
but a repository-wide GitHub code search at the pinned source revision found
no call sites. It is therefore not evidence of an active GE-to-GX drawing
backend.

## Current status of obstacle 2

**Not solved.** PSP GE geometry, transforms, and rasterization still flow
through the software GPU. GX currently handles framebuffer presentation and
contains an isolated sprite experiment, not the complete PSP GE command
pipeline.

## Safe implementation sequence

1. Add a narrow GX primitive path for a precisely defined subset (initially
   untextured, opaque, non-blended triangles with supported vertex formats).
2. Preserve the software transform/rasterizer as the mandatory fallback for
   every unsupported state.
3. Add differential framebuffer tests: run identical GE command lists through
   the software reference and GX path, then compare color, alpha/stencil,
   clipping, and framebuffer side effects.
4. Extend only after correctness is demonstrated: depth, texture formats,
   perspective correction, lighting, blending/logic operations, and indexed
   geometry.
5. Measure CPU time, GX submission/readback cost, frame time, and memory use
   on real Wii hardware. A GPU path that requires a full EFB readback after
   every primitive may lose its intended performance benefit.

## Non-goals

- Do not replace the software renderer globally.
- Do not claim PSP GE-to-GX completion based on GX framebuffer scanout.
- Do not remove software fallback for unsupported or stateful GE operations.
- Do not claim FPS gains without a reproducible hardware benchmark.

## Source locations inspected

- `GPU/Software/SoftGpu.cpp`: GE command loop and `GE_CMD_PRIM`.
- `Wii/GXRender.cpp`: GX initialization, sprite experiment, and scanout.
- `Wii/Video.cpp`: call site for `GXPresent()`.
- `Wii/GXBridge.h`: public GX presentation/sprite API.
