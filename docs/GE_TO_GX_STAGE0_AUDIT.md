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

**Partially solved.** Two conservative GE-to-GX routes now exist:

- The sprite bridge is `Clipper::ProcessRect → Rasterizer::TryDrawSprite →
  Wii::GXSprite`. It accepts selected large, axis-aligned, non-feedback
  sprites and retains software fallback for unsupported states.
- A first flat-triangle bridge is installed in the triangle rasterization
  path. `TryDrawGXFlatTriangle()` admits only through-mode, untextured,
  uniform-color, integer-vertex triangles with tests/effects/depth/blending
  disabled, RGB565 framebuffer format, and bounded aligned rectangles. The GX
  routine preloads the existing guest rectangle, draws the triangle, reads the
  EFB back, and copies the result into guest memory. Other triangles remain on
  the software path.

General PSP GE geometry is still predominantly software-rendered:
`GE_CMD_PRIM` continues through `TransformUnit::SubmitPrimitive`, and lines,
points, textured triangles, Gouraud shading, depth, blending and other stateful
operations have no general GX implementation. Both existing GX paths perform
synchronous EFB readback, so a performance benefit is not established.

A dispatch inefficiency was also fixed: the rasterizer previously admitted
standard alpha-blend sprites into the GX attempt gate even though `GXSprite()`
rejects `state.blend`. `GXSpriteStateEligible()` now rejects blend, depth, and
stencil states early. Host truth-table tests cover the sprite and flat-triangle
admission predicates, but they do not prove framebuffer equivalence on Wii.

## Safe implementation sequence

1. Add real-Wii differential framebuffer tests for the current sprite and
   flat-triangle subsets. Compare color/depth/alpha side effects against the
   software reference for identical GE command streams.
2. Measure CPU time, GX submission/readback cost, frame time and memory use;
   synchronous full-rectangle EFB readback may erase the GPU benefit.
3. Preserve the software transform/rasterizer as the mandatory fallback for
   every unsupported state and every failed GX precondition.
4. Broaden eligibility only after pixel-accurate evidence, one feature at a
   time: per-vertex color, more framebuffer formats, depth, texture formats,
   perspective correction, lighting, blending/logic operations and indexed
   geometry.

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
- `Wii/GXBridge.h`: public GX presentation/sprite/flat-triangle API.
- `Wii/GXFlatTriangleEligibility.h`: conservative state and geometry gate.
- `Wii/tests/GXFlatTriangleEligibilityTests.cpp`: host truth-table tests for the flat-triangle admission subset.
