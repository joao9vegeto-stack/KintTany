"""Compile the exact prepared Metal sampling helper with real Apple SDKs.
No AOT, CPKs, SDL or generated shader runtime required for this ARC/API test.
"""
import pathlib,subprocess,sys,tempfile
p=pathlib.Path(sys.argv[1])/"host/gpu/metal/d3d9_metal.mm"
s=p.read_text()
start=s.index("    id<MTLTexture> ssss_sample_view(Tex&t,bool srgb){")
end=s.index("    id<MTLSamplerState> sampler(const uint32_t *st) {",start)
helper=s[start:end]
assert "if(srgb)t.srgb_sample=view;" in helper and "else t.linear_sample=view;" in helper
assert "id<MTLTexture>&" not in helper
with tempfile.TemporaryDirectory() as d:
    src=pathlib.Path(d)/"sample-view.mm"
    src.write_text("#import <Metal/Metal.h>\n#include <cstdio>\n#include <cstdint>\nstruct Tex { struct {uint32_t format;} desc; id<MTLTexture> texture=nil,linear_sample=nil,srgb_sample=nil; bool cube=false; };\n"+helper)
    for sdk,target in (("macosx","arm64-apple-macos26.0"),("iphoneos","arm64-apple-ios26.0")):
        root=subprocess.check_output(["xcrun","--sdk",sdk,"--show-sdk-path"],text=True).strip()
        subprocess.run(["xcrun","--sdk",sdk,"clang++","-target",target,"-isysroot",root,"-std=c++17","-fobjc-arc","-fsyntax-only",str(src)],check=True)
        print("SSSS_METAL_SAMPLE_VIEW_ARC_OK",sdk,flush=True)
