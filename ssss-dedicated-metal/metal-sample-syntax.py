"""Extract and compile the exact prepared Metal sampling helper.
The portable extraction check runs before expensive Apple work. The Apple
SDK checks still compile the same unmodified helper with ARC on both SDKs.
"""
import argparse,pathlib,re,subprocess,tempfile

def extract_helper(s):
    # Match the helper itself and its class-indented closing brace. Never
    # depend on the next method's signature, parameters or implementation.
    matches=list(re.finditer(
        r"(?ms)^    id<MTLTexture>[ \t]+ssss_sample_view\([^\n]*\)[ \t]*\{.*?^    \}[ \t]*$",
        s))
    if len(matches)!=1:
        raise RuntimeError(f"Expected exactly one complete ssss_sample_view definition, found {len(matches)}")
    helper=matches[0].group(0)+"\n"
    for token in ("if(srgb)t.srgb_sample=view;", "else t.linear_sample=view;",
                  "return view?view:tex;"):
        if token not in helper:
            raise RuntimeError("Sampling helper contract changed: "+token)
    if re.search(r"id\s*<\s*MTLTexture\s*>\s*&",helper):
        raise RuntimeError("Sampling helper contains an unqualified ARC reference")
    return helper

def check_extraction(s):
    helper=extract_helper(s)
    # Exercise the exact helper against both historical sampler signatures
    # and an unrelated following method; the extraction must be identical.
    for tail in ("    id<MTLSamplerState> sampler(const uint32_t *st) {",
                 "    id<MTLSamplerState> sampler(const uint32_t *st,bool comparison=false) {",
                 "    void unrelated_method() {"):
        if extract_helper(helper+tail+"\n        return;\n    }\n")!=helper:
            raise RuntimeError("Sampling helper extraction depends on following method")
    for invalid in ("",helper+helper,helper.replace("else t.linear_sample=view;","else view=nil;")):
        try:extract_helper(invalid)
        except RuntimeError:continue
        raise RuntimeError("Invalid sampling helper accepted")
    print("SSSS_METAL_SAMPLE_EXTRACTION_OK exact prepared helper and 6 regression cases",flush=True)
    return helper

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("kit",type=pathlib.Path)
    ap.add_argument("--extract-only",action="store_true")
    args=ap.parse_args()
    p=args.kit/"host/gpu/metal/d3d9_metal.mm"
    helper=check_extraction(p.read_text())
    if args.extract_only:return
    with tempfile.TemporaryDirectory() as d:
        src=pathlib.Path(d)/"sample-view.mm"
        src.write_text("#import <Metal/Metal.h>\n#include <cstdio>\n#include <cstdint>\nstruct Tex { struct {uint32_t format;} desc; id<MTLTexture> texture=nil,linear_sample=nil,srgb_sample=nil; bool cube=false; };\n"+helper)
        for sdk,target in (("macosx","arm64-apple-macos26.0"),("iphoneos","arm64-apple-ios26.0")):
            root=subprocess.check_output(["xcrun","--sdk",sdk,"--show-sdk-path"],text=True).strip()
            subprocess.run(["xcrun","--sdk",sdk,"clang++","-target",target,"-isysroot",root,"-std=c++17","-fobjc-arc","-fsyntax-only",str(src)],check=True)
            print("SSSS_METAL_SAMPLE_VIEW_ARC_OK",sdk,flush=True)
if __name__=="__main__":main()
