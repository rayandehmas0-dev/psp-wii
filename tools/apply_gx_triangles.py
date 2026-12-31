#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install the first guarded GX flat-triangle path with software fallback."""
from pathlib import Path
import shutil
import sys


def install_file(origin: Path, destination: Path) -> None:
    if not origin.is_file():
        raise SystemExit(f"Missing GX triangle overlay file: {origin}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = origin.read_bytes()
    if destination.exists():
        if destination.read_bytes() != data:
            raise SystemExit(f"Refusing to overwrite different file: {destination}")
    else:
        shutil.copyfile(origin, destination)


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_gx_triangles.py UPSTREAM_SOURCE_DIR")
    source = Path(sys.argv[1]).resolve()
    repo_root = Path(__file__).resolve().parent.parent

    install_file(repo_root / "Wii/GXFlatTriangleEligibility.h",
                 source / "Wii/GXFlatTriangleEligibility.h")

    bridge = source / "Wii/GXBridge.h"
    text = bridge.read_text(encoding="utf-8")
    declaration = """bool GXFlatTriangle(uint32_t frame,unsigned stride,unsigned format,
  int x,int y,unsigned w,unsigned h,float ax,float ay,float bx,float by,
  float cx,float cy,uint32_t rgb);
"""
    marker = "bool GXPresent("
    if declaration not in text:
        if text.count(marker) != 1:
            raise SystemExit("Expected exactly one GXPresent declaration")
        text = text.replace(marker, declaration + marker, 1)
        bridge.write_text(text, encoding="utf-8")

    gx = source / "Wii/GXRender.cpp"
    text = gx.read_text(encoding="utf-8")
    implementation = r'''
bool GXFlatTriangle(uint32_t frame,unsigned stride,unsigned format,
  int x,int y,unsigned w,unsigned h,float ax,float ay,float bx,float by,
  float cx,float cy,uint32_t rgb) {
  // First GE-to-GX triangle tier: opaque, untextured RGB565 triangles only.
  // The guest rectangle is preloaded, so pixels outside the triangle survive.
  if(!enabled||format!=0||x<0||y<0||!w||!h||w>512||h>272||
     (w&3)||(h&3)||uint64_t(x)+w>stride||rgb>0xffffff||
     !std::isfinite(ax)||!std::isfinite(ay)||!std::isfinite(bx)||
     !std::isfinite(by)||!std::isfinite(cx)||!std::isfinite(cy)||
     ax<0||ay<0||bx<0||by<0||cx<0||cy<0||
     ax>float(w)||bx>float(w)||cx>float(w)||
     ay>float(h)||by>float(h)||cy>float(h))return false;
  if(!ValidSurface(frame,stride,x,y,w,h,2))return false;
  if(!Init()||!EnsureReadback(w*h*4))return false;
  presentTextureValid=false;

  // Validate and preload every destination row before submitting GPU work.
  for(unsigned row=0;row<h;++row) {
    const uint64_t address=uint64_t(frame)+(uint64_t(y+int(row))*stride+x)*2;
    if(address>0xffffffffULL)return false;
    const uint8_t *source=addressSpace.Contiguous(uint32_t(address),w*2);
    if(!source)return false;
    UploadPreloadRow(readback,w,row,source,w,0);
  }

  // EFB contents become the original guest rectangle first; the triangle is
  // then drawn over it. GX command ordering is preserved through ReadColor().
  TexturedRectangle(w,h,w,h,0,0,float(w),float(h),GX_TF_RGBA8,nullptr,true,readback);
  Setup(w,h,false);
  const uint8_t red=uint8_t(rgb>>16),green=uint8_t(rgb>>8),blue=uint8_t(rgb);
  GX_Begin(GX_TRIANGLES,GX_VTXFMT0,3);
  GX_Position3f32(ax,ay,0);GX_Color4u8(red,green,blue,255);
  GX_Position3f32(bx,by,0);GX_Color4u8(red,green,blue,255);
  GX_Position3f32(cx,cy,0);GX_Color4u8(red,green,blue,255);
  GX_End();
  if(!ReadColor(w,h))return false;

  // Only RGB565 is admitted, so no PSP alpha/stencil plane is overwritten.
  for(unsigned row=0;row<h;++row) {
    const uint64_t address=uint64_t(frame)+(uint64_t(y+int(row))*stride+x)*2;
    if(address>0xffffffffULL)return false;
    uint8_t *destination=addressSpace.Contiguous(uint32_t(address),w*2);
    if(!destination)return false;
    CopyGXColorRow(destination,readback,w,row,w,0,0);
  }
  static unsigned reports=0;
  if(reports++<4)INFO_LOG(G3D,"GX flat triangle rendered: bounds=%ux%u",w,h);
  return true;
}
'''
    marker = "\nbool GXPresent("
    if "bool GXFlatTriangle(" not in text:
        if text.count(marker) != 1:
            raise SystemExit("Expected exactly one GXPresent implementation")
        text = text.replace(marker, "\n" + implementation + marker, 1)
        gx.write_text(text, encoding="utf-8")

    rasterizer = source / "GPU/Software/Rasterizer.cpp"
    text = rasterizer.read_text(encoding="utf-8")
    include_marker = '#include "Wii/GXBridge.h"\n'
    include = '#include "Wii/GXFlatTriangleEligibility.h"\n'
    if include not in text:
        if text.count(include_marker) != 1:
            raise SystemExit("Expected exactly one Wii/GXBridge.h include")
        text = text.replace(include_marker, include_marker + include, 1)

    helper = r'''
#if PPSSPP_PLATFORM(WII) && !defined(PPSSPP_WII_PORTABLE_TEST)
bool TryDrawGXFlatTriangle(const VertexData &v0,const VertexData &v1,
    const VertexData &v2,int minX,int minY,int maxX,int maxY) {
  if(maxX<=minX||maxY<=minY||((maxX-minX)&15)||((maxY-minY)&15))
    return false;
  const unsigned width=unsigned(maxX-minX)/16;
  const unsigned height=unsigned(maxY-minY)/16;
  const bool uniformColor=
      v0.color0.x==v1.color0.x&&v0.color0.x==v2.color0.x&&
      v0.color0.y==v1.color0.y&&v0.color0.y==v2.color0.y&&
      v0.color0.z==v1.color0.z&&v0.color0.z==v2.color0.z&&
      v0.color0.w==v1.color0.w&&v0.color0.w==v2.color0.w&&
      !v0.color1.x&&!v0.color1.y&&!v0.color1.z&&
      !v1.color1.x&&!v1.color1.y&&!v1.color1.z&&
      !v2.color1.x&&!v2.color1.y&&!v2.color1.z;
  const auto integerPosition=[](const VertexData &v) {
    return (v.screenpos.x&15)==0&&(v.screenpos.y&15)==0;
  };
  const bool integerVertices=integerPosition(v0)&&integerPosition(v1)&&
      integerPosition(v2);
  const bool insideCrop=
      v0.screenpos.x>=minX&&v0.screenpos.x<=maxX&&
      v1.screenpos.x>=minX&&v1.screenpos.x<=maxX&&
      v2.screenpos.x>=minX&&v2.screenpos.x<=maxX&&
      v0.screenpos.y>=minY&&v0.screenpos.y<=maxY&&
      v1.screenpos.y>=minY&&v1.screenpos.y<=maxY&&
      v2.screenpos.y>=minY&&v2.screenpos.y<=maxY;
  if(!insideCrop||!Wii::GXFlatTriangleStateEligible(
      gstate.isModeThrough(),gstate.isModeClear(),gstate.isTextureMapEnabled(),
      gstate.isColorTestEnabled(),gstate.isAlphaTestEnabled(),
      gstate.isStencilTestEnabled(),gstate.isDepthTestEnabled(),
      gstate.isAlphaBlendEnabled(),gstate.isLogicOpEnabled(),
      gstate.isColorDoublingEnabled(),gstate.isFogEnabled(),
      gstate.getColorMask()!=0,uniformColor,integerVertices,
      unsigned(gstate.FrameBufFormat()),width,height))
    return false;

  const DrawingCoords origin=TransformUnit::ScreenToDrawing(
      ScreenCoords(minX,minY,0));
  const uint32_t rgb=(uint32_t(v0.color0.x)&255u)<<16|
      (uint32_t(v0.color0.y)&255u)<<8|(uint32_t(v0.color0.z)&255u);
  return Wii::GXFlatTriangle(gstate.getFrameBufAddress(),
      gstate.FrameBufStride(),unsigned(gstate.FrameBufFormat()),
      origin.x,origin.y,width,height,
      float(v0.screenpos.x-minX)/16.0f,float(v0.screenpos.y-minY)/16.0f,
      float(v1.screenpos.x-minX)/16.0f,float(v1.screenpos.y-minY)/16.0f,
      float(v2.screenpos.x-minX)/16.0f,float(v2.screenpos.y-minY)/16.0f,
      rgb);
}
#endif

'''
    marker = "\nvoid DrawTriangle(const VertexData& v0, const VertexData& v1, const VertexData& v2)"
    if "bool TryDrawGXFlatTriangle(" not in text:
        if text.count(marker) != 1:
            raise SystemExit("Expected exactly one Rasterizer::DrawTriangle implementation")
        text = text.replace(marker, "\n" + helper + marker, 1)

    hook_marker = """\tmaxY = std::min(maxY, (int)TransformUnit::DrawingToScreen(scissorBR).y);

\t// 32 because"""
    hook = """\tmaxY = std::min(maxY, (int)TransformUnit::DrawingToScreen(scissorBR).y);

#if PPSSPP_PLATFORM(WII) && !defined(PPSSPP_WII_PORTABLE_TEST)
  if(TryDrawGXFlatTriangle(v0,v1,v2,minX,minY,maxX,maxY))
    return;
#endif

\t// 32 because"""
    if "TryDrawGXFlatTriangle(v0,v1,v2,minX,minY,maxX,maxY)" not in text:
        if text.count(hook_marker) != 1:
            raise SystemExit("Expected exactly one DrawTriangle scissor hook")
        text = text.replace(hook_marker, hook, 1)
    rasterizer.write_text(text, encoding="utf-8")
    print("Installed guarded RGB565 flat-triangle GX submission with software fallback")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
