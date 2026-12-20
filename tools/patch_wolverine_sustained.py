#!/usr/bin/env python3
"""Build 68: post-submit pacing, exact float register path and bounded FSR."""
import argparse
from pathlib import Path
import subprocess

EDITS = [
    ("src/graphics/vulkan/command_processor.cpp", "  PaceXowue2iOSGuestFrame();\n  SCOPE_profile_cpu_f(\"gpu\");\n  const auto rex_swap_t0 = std::chrono::steady_clock::now();", "  // Sleep only after submission, never while the GPU is waiting for this frame.\n  struct WolverinePostSubmitPace {\n    bool submitted = false;\n    ~WolverinePostSubmitPace() {\n      if (submitted) {\n        PaceXowue2iOSGuestFrame();\n      }\n    }\n  } wolverine_post_submit_pace;\n  SCOPE_profile_cpu_f(\"gpu\");\n  const auto rex_swap_t0 = std::chrono::steady_clock::now();"),
    ("src/graphics/vulkan/command_processor.cpp", "  // End the frame even if did not present for any reason (the image refresher\n  // was not called), to prevent leaking per-frame resources.\n  EndSubmission(true);\n}", "  // End the frame even if did not present for any reason (the image refresher\n  // was not called), to prevent leaking per-frame resources.\n  EndSubmission(true);\n  wolverine_post_submit_pace.submitted = true;\n}"),
    ("src/graphics/command_processor.cpp", "  const_cast<volatile uint32_t&>(regs.values[index]) = value;\n  // Ask the logger before asking the register table.", "  const_cast<volatile uint32_t&>(regs.values[index]) = value;\n#if REX_PLATFORM_IOS\n  // All 2048 float constant registers are ordinary, named register storage.\n  // Retain the volatile write and derived Vulkan invalidation, but bypass\n  // logger lookup and unrelated scratch/coherency/gamma cases for these only.\n  if (index >= XE_GPU_REG_SHADER_CONSTANT_000_X &&\n      index <= XE_GPU_REG_SHADER_CONSTANT_511_W) {\n    return;\n  }\n#endif\n  // Ask the logger before asking the register table."),
    ("src/ui/presenter.cpp", "REXCVAR_DEFINE_BOOL(host_present_from_non_ui_thread, true, \"UI/Presenter\",", "REXCVAR_DEFINE_INT32(xowue2ios_fsr_output_limit, 1080, \"UI/Presenter\",\n                     \"Spatial FSR short-edge limit; zero uses full display\")\n    .range(0, 2160)\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\nREXCVAR_DEFINE_BOOL(host_present_from_non_ui_thread, true, \"UI/Presenter\","),
    ("src/ui/presenter.cpp", "  uint32_t output_height_clamped = std::min(output_height, max_rt_height);\n\n#if defined(REX_HAS_FIDELITYFX_SDK)", "  uint32_t output_height_clamped = std::min(output_height, max_rt_height);\n\n#if defined(REX_HAS_FIDELITYFX_SDK)\n#if REX_PLATFORM_IOS\n  // FSR EASU/RCAS at a bounded intermediate size, then the existing\n  // bilinear final stretch. Never downsample a higher-resolution guest.\n  const int32_t fsr_limit = REXCVAR_GET(xowue2ios_fsr_output_limit);\n  if (config.GetEffect() == GuestOutputPaintConfig::Effect::kFsr && fsr_limit > 0) {\n    const uint32_t short_edge = std::min(output_width_clamped, output_height_clamped);\n    if (short_edge > uint32_t(fsr_limit)) {\n      const uint32_t w = uint32_t(uint64_t(output_width_clamped) * fsr_limit / short_edge);\n      const uint32_t h = uint32_t(uint64_t(output_height_clamped) * fsr_limit / short_edge);\n      if (w >= properties.frontbuffer_width && h >= properties.frontbuffer_height) {\n        output_width_clamped = w;\n        output_height_clamped = h;\n      }\n    }\n  }\n#endif"),
]

def normalize_presenter(files):
    # Input and FSR patches share a trailing anchor. A cached SDK can
    # contain alternating copies of both blocks. Canonicalize exact copies.
    path = "src/ui/presenter.cpp"
    anchor, value = next((a,b) for f,a,b in EDITS if f == path and
                         b.startswith("REXCVAR_DEFINE_INT32(xowue2ios_fsr_output_limit,"))
    fsr = value.removesuffix(anchor)
    lifecycle = '#if REX_PLATFORM_IOS\nextern "C" uint64_t xowue2ios_lifecycle_epoch();\n#endif\n'
    data = files[path]
    if data.count(anchor) != 1 or not data.count(lifecycle):
        raise RuntimeError("unexpected iOS presenter lifecycle anchor")
    data = data.replace(fsr, "").replace(lifecycle, "")
    if "REXCVAR_DEFINE_INT32(xowue2ios_fsr_output_limit," in data:
        raise RuntimeError("unknown FSR declaration")
    files[path] = data.replace(anchor, lifecycle + anchor)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--sdk",required=True,type=Path)
    args=ap.parse_args()
    root=args.sdk.resolve()
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()!="68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("unexpected SDK revision")
    files={p:(root/p).read_text(encoding="utf-8") for p,_,_ in EDITS}
    normalize_presenter(files)
    def apply():
        for p,old,new in EDITS:
            if files[p].count(new)==1: continue
            if files[p].count(old)!=1: raise RuntimeError(f"{p}: Build68 anchor mismatch: {old[:100]}")
            files[p]=files[p].replace(old,new,1)
    apply()
    first=files.copy()
    apply()
    if first!=files: raise RuntimeError("Build68 reapply mismatch")
    for p,s in files.items(): (root/p).write_text(s,encoding="utf-8")
    print("Wolverine post-submit pacing, float constant fast path, FSR intermediate limit verified")
if __name__=="__main__":
    main()
