#!/usr/bin/env python3
"""Keep the Wii GX sprite fast path aligned with GXSprite's actual state support."""
from pathlib import Path
import shutil
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_gx_sprite_gate_patch.py UPSTREAM_SOURCE_DIR")

    source = Path(sys.argv[1]).resolve()
    repo_root = Path(__file__).resolve().parent.parent
    origin = repo_root / "Wii/GXSpriteEligibility.h"
    destination = source / "Wii/GXSpriteEligibility.h"
    if not origin.is_file():
        raise SystemExit(f"Missing GX sprite eligibility header: {origin}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = origin.read_bytes()
    if destination.exists():
        if destination.read_bytes() != data:
            raise SystemExit(f"Refusing to overwrite different file: {destination}")
    else:
        shutil.copyfile(origin, destination)

    test_origin = repo_root / "Wii/tests/GXSpriteEligibilityTests.cpp"
    test_destination = source / "Wii/tests/GXSpriteEligibilityTests.cpp"
    test_destination.parent.mkdir(parents=True, exist_ok=True)
    if not test_origin.is_file():
        raise SystemExit(f"Missing GX sprite eligibility test: {test_origin}")
    test_data = test_origin.read_bytes()
    if test_destination.exists():
        if test_destination.read_bytes() != test_data:
            raise SystemExit(f"Refusing to overwrite different file: {test_destination}")
    else:
        shutil.copyfile(test_origin, test_destination)

    rasterizer = source / "GPU/Software/Rasterizer.cpp"
    text = rasterizer.read_text(encoding="utf-8")
    include = '#include "Wii/GXSpriteEligibility.h"\n'
    include_anchor = '#include "Wii/GXBridge.h"\n'
    if include not in text:
        if text.count(include_anchor) != 1:
            raise SystemExit("Expected exactly one Wii/GXBridge.h include anchor")
        text = text.replace(include_anchor, include_anchor + include, 1)

    old = """  const bool standardBlend=blend&&gstate.getBlendEq()==GE_BLENDMODE_MUL_AND_ADD&&
    gstate.getBlendFuncA()==GE_SRCBLEND_SRCALPHA&&gstate.getBlendFuncB()==GE_DSTBLEND_INVSRCALPHA;
  const bool secondary=br.color1.x||br.color1.y||br.color1.z;
  const bool gxState=!gstate.isDepthTestEnabled()&&!gstate.isStencilTestEnabled()&&
    (!blend||(standardBlend&&!gstate.isLogicOpEnabled()&&!gstate.isColorDoublingEnabled()&&!secondary));
"""
    new = """  const bool secondary=br.color1.x||br.color1.y||br.color1.z;
  const bool gxState=Wii::GXSpriteStateEligible(textured,
    gstate.isDepthTestEnabled(),gstate.isStencilTestEnabled(),blend);
"""
    if new not in text:
        if text.count(old) != 1:
            raise SystemExit("Expected exactly one GX sprite state gate anchor")
        text = text.replace(old, new, 1)
        rasterizer.write_text(text, encoding="utf-8")
        print("Updated GX sprite admission to reject states GXSprite always falls back from")
    else:
        print("GX sprite admission gate is already updated")

    # GXSprite itself rejects clipped destinations below 32K pixels. Reject
    # those quads here before constructing the reader/context or attempting GX.
    text = rasterizer.read_text(encoding="utf-8")
    old_condition = "if(textured&&gxState&&gstate.FrameBufFormat()<=GE_FORMAT_8888) {"
    new_condition = "if(textured&&gxState&&uint64_t(x1-x0)*(y1-y0)>=32768&&gstate.FrameBufFormat()<=GE_FORMAT_8888) {"
    if old_condition in text:
        if text.count(old_condition) != 1:
            raise SystemExit("Expected exactly one GX minimum-area admission condition")
        text = text.replace(old_condition, new_condition, 1)
        rasterizer.write_text(text, encoding="utf-8")
        print("Rejecting sub-32K-pixel sprites before GX submission")
    elif new_condition not in text:
        raise SystemExit("GX minimum-area admission condition is unexpected")

    # TryDrawSprite supports only mip level zero, so eight-entry arrays
    # waste stack space and zero-fill work. Keep the one live texture value
    # in scalars; all other texture formats/states still use the reference path.
    text = rasterizer.read_text(encoding="utf-8")
    sprite_start = text.find("bool TryDrawSprite(")
    sprite_end = text.find("\n// Draws triangle", sprite_start)
    if sprite_start < 0 or sprite_end < 0:
        raise SystemExit("Could not isolate the Wii TryDrawSprite function")
    sprite = text[sprite_start:sprite_end]
    array_decl = "int texbufw[8]{};u8 *texptr[8]{};"
    scalar_decl = "int textureBufferWidth=0;u8 *texturePointer=nullptr;"
    if array_decl in sprite:
        sprite = sprite.replace(array_decl, scalar_decl, 1)
        sprite = sprite.replace("texbufw[0]", "textureBufferWidth")
        sprite = sprite.replace("texptr[0]", "texturePointer")
        text = text[:sprite_start] + sprite + text[sprite_end:]
        rasterizer.write_text(text, encoding="utf-8")
        print("Removed unused mip-level scratch arrays from TryDrawSprite")
    elif scalar_decl not in sprite:
        raise SystemExit("TryDrawSprite texture scratch declaration is unexpected")

    # The upstream memo regression fixture extracts this function body and
    # supplies its own scratch declarations. Keep that fixture aligned with
    # the scalar implementation so it continues testing the real code.
    memo_test = source / "Wii/tests/TestSpriteMemo.py"
    if memo_test.is_file():
        test_text = memo_test.read_text(encoding="utf-8")
        old_setup = """bool textured=true;int texbufw[8]={16};
 uint8_t *texptr[8]={Wii::addressSpace.ram};
 if(feedback)texptr[0]=Wii::addressSpace.vram;"""
        new_setup = """bool textured=true;int textureBufferWidth=16;
 uint8_t *texturePointer=Wii::addressSpace.ram;
 if(feedback)texturePointer=Wii::addressSpace.vram;"""
        if old_setup in test_text:
            test_text = test_text.replace(old_setup, new_setup, 1)
            test_text = test_text.replace("texbufw[0]", "textureBufferWidth")
            test_text = test_text.replace("texptr[0]", "texturePointer")
            memo_test.write_text(test_text, encoding="utf-8")
            print("Updated extracted sprite-memo fixture for scalar texture state")
        elif new_setup not in test_text:
            raise SystemExit("Sprite-memo test scratch setup is unexpected")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
