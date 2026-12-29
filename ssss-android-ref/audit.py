#!/usr/bin/env python3
"""Read-only reference inventory. No binary execution, code copying, or authentication changes."""
import argparse, hashlib, json, re, shutil, struct, subprocess, tempfile, zipfile
from pathlib import Path
import pefile

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def symbols(path, tool, pattern, args):
    p=subprocess.run([tool,*args,str(path)],check=True,text=True,capture_output=True)
    return {int(m.group(1),16) for line in p.stdout.splitlines() if (m:=pattern.search(line))}

def apk_catalog(apk,root):
    results={}
    with zipfile.ZipFile(apk) as z:
        for name in ("libssss.so","libssss_v80.so"):
            path="lib/arm64-v8a/"+name
            if path not in z.namelist():continue
            if z.namelist().count(path)!=1:raise ValueError("duplicate library")
            member=z.getinfo(path)
            if not 0<member.file_size<=512*1024**2:raise ValueError("library size outside audit bound")
            dst=root/name
            with z.open(member) as a,dst.open("wb") as b:shutil.copyfileobj(a,b,1024**2)
            with dst.open("rb") as f:head=f.read(20)
            if head[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",head,18)[0]!=183:
                raise ValueError("not little endian ELF64 AArch64")
            results[name]=symbols(dst,"readelf",re.compile(r"\bsub_([0-9A-Fa-f]{8})$"),["--dyn-syms","--wide"])
            print(f"Reference {name}: {len(results[name]):,} address symbols",flush=True)
            dst.unlink()
    if not results or not all(results.values()):raise ValueError("no usable reference catalog")
    return results

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--apk",type=Path,required=True)
    p.add_argument("--exe",type=Path,required=True)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if sha(a.exe)!="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac":
        raise ValueError("source identity mismatch")
    with pefile.PE(str(a.exe),fast_load=True) as pe:
        base=pe.OPTIONAL_HEADER.ImageBase
        ep=base+pe.OPTIONAL_HEADER.AddressOfEntryPoint
        spans=[(base+s.VirtualAddress,base+s.VirtualAddress+min(s.Misc_VirtualSize or s.SizeOfRawData,s.SizeOfRawData))
               for s in pe.sections if s.Characteristics&0x20000000]
    def within(values):return {x for x in values if any(lo<=x<hi for lo,hi in spans)}
    tool=next((x for x in ["llvm-nm","llvm-nm-18","llvm-nm-19","llvm-nm-17"] if shutil.which(x)),None)
    if not tool:raise RuntimeError("llvm-nm missing")
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        print("[1/3] Analyze ELF reference symbols",flush=True)
        catalogs=apk_catalog(a.apk,root)
        print("[2/3] Reuse private Mach-O archive for symbol reconciliation",flush=True)
        lib=root/"libssss_aot.a"
        with zipfile.ZipFile(a.archive) as z:
            member=z.getinfo("libssss_aot.a")
            if not 0<member.file_size<=3*1024**3:raise ValueError("unexpected archive size")
            with z.open(member) as i,lib.open("wb") as o:shutil.copyfileobj(i,o,8*1024**2)
        ours=symbols(lib,tool,re.compile(r"\b_L_([0-9A-Fa-f]{8})$"),["-g","--defined-only"])
        if len(ours)!=150512 or ep not in ours:raise RuntimeError("unexpected baseline AOT symbols")
        ours=within(ours)
        out={}
        for name,catalog in catalogs.items():
            ref=within(catalog)
            missing=ref-ours
            # Do not publish individual game-derived address lists or compiled code.
            # The counts distinguish catalog differences from executed coverage.
            out[name]={"total_address_symbols":len(catalog),"within_original_pe":len(ref),
                       "also_in_ios_archive":len(ref&ours),"android_only_candidates":len(missing),
                       "ios_only_candidates":len(ours-ref),"entrypoint_matches":ep in ref,
                       "both_vc10_callers_present":{0x89ab90,0x89fa20}<=ref}
        report={"apk_sha256":sha(a.apk),"source_sha256":sha(a.exe),
                "ios_catalog_within_pe":len(ours),"reference_variants":out,
                "identical_reference_catalogs":len({frozenset(x) for x in catalogs.values()})==1,
                "execution_coverage_proven":False,"authentication_verified":False,
                "binary_executed":False,"code_copied":False}
        print("[3/3] Reconciliation report",flush=True)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
