#!/usr/bin/env python3
"""Build 69: display-clock coalescing and actual paint flow."""
import argparse
from pathlib import Path
import subprocess
EDITS = [
    ("src/ui/window_sdl.cpp", "void SDLWindow::RequestPaintImpl() {\n  bool expected = false;", "#if REX_PLATFORM_IOS\nextern \"C\" bool xowue2ios_defer_paint(uint32_t window_id);\nextern \"C\" bool xowue2ios_post_paint_event(uint32_t window_id) {\n  SDL_Event event = {};\n  event.type = SDL_EVENT_WINDOW_EXPOSED;\n  event.window.windowID = window_id;\n  return SDL_PushEvent(&event);\n}\n#endif\n\nvoid SDLWindow::RequestPaintImpl() {\n#if REX_PLATFORM_IOS\n  // Only during active gameplay. Preserve original immediate behavior for\n  // launcher, expired display clock and lifecycle transitions.\n  if (paint_event_queued_.load(std::memory_order_acquire)) return;\n  if (xowue2ios_defer_paint(SDL_GetWindowID(window_))) return;\n#endif\n  bool expected = false;"),
    ("src/ui/presenter.cpp", "  assert_not_zero(flow.effect_count);\n\n  if (config.GetDither()) {", "  assert_not_zero(flow.effect_count);\n#if REX_PLATFORM_IOS\n  // This is the actual planned render flow, not just the selected preference.\n  // Log only when its dimensions/effects change, including after orientation.\n  struct WolverineFlowKey {\n    uint32_t src_w, src_h, out_w, out_h;\n    size_t count;\n    std::array<std::pair<uint32_t,uint32_t>, kMaxGuestOutputPaintEffects> sizes{};\n    std::array<GuestOutputPaintEffect, kMaxGuestOutputPaintEffects> effects{};\n    bool operator==(const WolverineFlowKey&) const = default;\n  };\n  static thread_local WolverineFlowKey last{};\n  WolverineFlowKey key{properties.frontbuffer_width, properties.frontbuffer_height,\n                       output_width, output_height, flow.effect_count};\n  for (size_t i=0;i<flow.effect_count;++i) {\n    key.sizes[i]=flow.effect_output_sizes[i];\n    key.effects[i]=flow.effects[i];\n  }\n  if (!(key == last)) {\n    last=key;\n    REXLOG_INFO(\"Wolverine actual paint flow: src={}x{} output={}x{} passes={}\",\n                key.src_w,key.src_h,key.out_w,key.out_h,key.count);\n    for (size_t i=0;i<key.count;++i)\n      REXLOG_INFO(\"Wolverine actual paint pass {}: effect={} size={}x{}\",\n                  i,int(key.effects[i]),key.sizes[i].first,key.sizes[i].second);\n  }\n#endif\n\n  if (config.GetDither()) {"),
]
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--sdk",required=True,type=Path)
    args=ap.parse_args()
    root=args.sdk.resolve()
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()!="68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("unexpected SDK revision")
    files={p:(root/p).read_text(encoding="utf-8") for p,_,_ in EDITS}
    def apply():
        for p,old,new in EDITS:
            if files[p].count(new)==1: continue
            if files[p].count(old)!=1: raise RuntimeError(f"{p}: Build69 anchor mismatch: {old[:100]}")
            files[p]=files[p].replace(old,new,1)
    apply()
    first=files.copy()
    apply()
    if files!=first: raise RuntimeError("Build69 reapply mismatch")
    for p,s in files.items(): (root/p).write_text(s,encoding="utf-8")
    print("Wolverine display-clock coalescing and actual FSR flow applied")
if __name__=="__main__":
    main()
