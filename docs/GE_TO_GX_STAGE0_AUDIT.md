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
3. `Clipper::ProcessRect()` tries `Rasterizer::TryDrawSprite()` before
   expanding a rectangle into software triangles. For a restricted set of
   large, axis-aligned, non-feedback sprite states, the Wii path calls
   `Wii::GXSprite()`. That path submits a GX textured rectangle, waits for GX,
   reads the EFB result back, and copies the pixels into the guest framebuffer.
   Unsupported sprite states fall back to the software pixel pipeline.
4. `Wii::GXPresent()` is called by `Wii/Video.cpp` to present the completed
   guest framebuffer. It uploads the 480x272 guest image to GX and copies the
   EFB to the Wii XFB. This is scanout acceleration, separate from GE drawing.

## Current status of obstacle 2

**Partially solved.** There is a real but narrow GE-to-GX sprite path:
`Clipper::ProcessRect → Rasterizer::TryDrawSprite → Wii::GXSprite`. It
handles selected large rectangle/sprite draws and falls back to software for
unsupported states. However, general PSP GE geometry still flows through the
software GPU: `GE_CMD_PRIM` calls `TransformUnit::SubmitPrimitive`, then
`Clipper` and `Rasterizer` process triangles, lines, and points on the CPU.
The sprite path also performs a synchronous EFB readback to guest memory, so
its net speed benefit must be measured rather than assumed.

A dispatch inefficiency was found and fixed in this branch: the rasterizer
previously admitted standard alpha-blend sprites into the GX attempt gate,
although `GXSprite()` immediately rejects every `state.blend` request. The
shared `GXSpriteStateEligible()` predicate now rejects blend, depth, and
stencil states before the expensive GX attempt. A host truth-table test checks
all combinations, and the source patch is included in CI.

## Safe implementation sequence

1. Extend the existing sprite bridge into a narrow GX triangle path for a
   precisely defined subset (initially untextured, opaque, non-blended
   triangles with supported vertex formats).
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
- `GPU/Software/TransformUnit.cpp`: vertex transformation and primitive
  submission.
- `GPU/Software/Clipper.cpp`: rectangle and triangle clipping.
- `GPU/Software/Rasterizer.cpp`: sprite eligibility and the active
  `Wii::GXSprite()` call site.
- `Wii/GXRender.cpp`: GX sprite execution and framebuffer scanout.
- `Wii/Video.cpp`: call site for `GXPresent()`.
- `Wii/GXBridge.h`: public GX presentation/sprite API.
