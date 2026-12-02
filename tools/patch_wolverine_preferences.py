#!/usr/bin/env python3
"""Fix the phone launcher's saved preferences vs synthetic CLI defaults."""
import argparse
from pathlib import Path
import subprocess

EDITS = [
    ("src/core/cvar.cpp", "void ApplyCommandLineOverrides() {\n  for (const auto& [name, value] : GetCommandLineOverrides()) {\n    SetFlagByName(name, value);\n  }\n}", "// Wolverine launcher preferences must win over synthetic iOS defaults.\nbool WolverineLauncherPreference(std::string_view name) {\n#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\n  return name == \"present_effect\" ||\n         name == \"resolution_scale\" ||\n         name == \"draw_resolution_scale_x\" ||\n         name == \"draw_resolution_scale_y\" ||\n         name == \"vsync\" ||\n         name == \"audio_device_sample_frames\" ||\n         name == \"vulkan_reuse_transient_texture_descriptors\" ||\n         name == \"vulkan_reuse_unchanged_draw_bindings\" ||\n         name == \"vulkan_skip_inert_no_pixel_draws\" ||\n         name == \"vulkan_allow_present_mode_fifo_relaxed\" ||\n         name == \"vulkan_allow_present_mode_immediate\" ||\n         name == \"vulkan_allow_present_mode_mailbox\";\n#else\n  (void)name;\n  return false;\n#endif\n}\n\nvoid ApplyCommandLineOverrides(const toml::table& config) {\n  for (const auto& [name, value] : GetCommandLineOverrides()) {\n    if (WolverineLauncherPreference(name)) {\n      const auto* node = config.get(name);\n      if (node) {\n        std::string saved;\n        bool supported = true;\n        if (node->is_string()) saved = node->as_string()->get();\n        else if (node->is_boolean()) saved = node->as_boolean()->get() ? \"true\" : \"false\";\n        else if (node->is_integer()) saved = std::to_string(node->as_integer()->get());\n        else if (node->is_floating_point()) saved = std::to_string(node->as_floating_point()->get());\n        else supported = false;\n        // Do not skip a valid fallback for malformed saved preferences.\n        if (supported && SetFlagByName(name, saved)) {\n          if (saved != value)\n            REXLOG_INFO(\"Wolverine preference precedence: {} saved={} synthetic_default={}\", name, saved, value);\n          continue;\n        }\n      }\n    }\n    SetFlagByName(name, value);\n  }\n}"),
    ("src/core/cvar.cpp", "    ApplyCommandLineOverrides();", "    ApplyCommandLineOverrides(config);"),
    ("src/core/cvar.cpp", "        if (entry.getter() == entry.default_value) {\n          config.erase(entry.name);\n          continue;\n        }\n        WriteConfigValue(config, entry, entry.getter());", "        // Preserve an explicit launcher choice even if it equals the SDK\n        // default (e.g. bilinear), which may differ from the phone default.\n        if (entry.getter() == entry.default_value &&\n            !WolverineLauncherPreference(entry.name)) {\n          config.erase(entry.name);\n          continue;\n        }\n        WriteConfigValue(config, entry, entry.getter());"),
    ("src/ui/presenter.cpp", "  config.SetEffect(parsed_effect);", "  config.SetEffect(parsed_effect);\n#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\n  REXLOG_INFO(\"Wolverine presenter initialized: present_effect={} effective_effect={}\",\n              REXCVAR_GET(present_effect), static_cast<int>(parsed_effect));\n#endif"),
]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--sdk",required=True,type=Path)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    if subprocess.check_output(["git","-C",str(a.sdk),"rev-parse","HEAD"],text=True).strip()!="68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("unexpected SDK revision")
    files={path:(a.sdk/path).read_text(encoding="utf-8") for path,_,_ in EDITS}
    def apply():
        for path,old,new in EDITS:
            if new in files[path]:continue
            if files[path].count(old)!=1:
                raise RuntimeError(f"{path}: preference anchor mismatch: {old[:100]}")
            files[path]=files[path].replace(old,new,1)
    apply()
    first=files.copy()
    apply()
    if first!=files:raise RuntimeError("non-idempotent launcher preferences patch")
    if not a.check_only:
        for path,source in files.items():
            (a.sdk/path).write_text(source,encoding="utf-8")
    print("Wolverine saved launcher preference precedence: anchors and idempotence verified")

if __name__=="__main__":
    main()
