"""Build-specific native Unity render-size patch, verified against the Linux handoff."""
import hashlib,json,struct,os
from pathlib import Path
from contextlib import contextmanager
BUILD="d02cd50295124a48968488416e7e692b"
ORIGINAL_SHA="cb4fa1b252bae7287c567ae6cabbd177cd27aab6ab973166cd7201dee58a6b47"
REWRITTEN_SHA="ede5b2c7ee598f30f4db329a50dcd28556676b714954319b24b59d79710b1489"
FIXUPS_SHA="2f4dd52ca60791cf219eb2ec237e5ec7b1dc29f5d1befde565ac3018f2d48a06"
KEY_PAGE=0x3b38000
PATCHES=[
    # Native display query, constructor, setter, 1080p clamp.
    (0x193d440, "f70f1cf8f65701a9f44f02a9fd7b03a9fdc30091", "c80f01f009294429090000b92a0000b9c0035fd6"),
    (0x1652b1c, "09a080520a5a8052", "292701d029294429"),
    (0x1652e50, "f403022af503012a", "282701d015514429"),
    (0x1652f10, "a8b2881a", "e803152a"),
    (0x1652f20, "88b2881a", "e803142a"),
    # Color/depth builders BEFORE storage allocation and at initialization.
    (0x193d5fc, "14878052e10f1932e203142a", "c90f01f021514429e203142a"),
    (0x193d69c, "e10f1932e203142a", "c90f01f021094429"),
    (0x193d82c, "e10f193202878052", "c90f01f021094429"),
    (0x193d960, "03878052e20f1932", "c90f01f0220d4429"),
]
def sha(data):return hashlib.sha256(data).hexdigest()

def patch_bytes(original):
    if sha(original)!=REWRITTEN_SHA:raise RuntimeError("Unreviewed rewritten main; native patch refused")
    if original[KEY_PAGE:KEY_PAGE+0x4000]!=bytes(0x4000):raise RuntimeError("Reserved key page not empty")
    out=bytearray(original)
    for off,old,new in PATCHES:
        old,new=bytes.fromhex(old),bytes.fromhex(new)
        if len(old)!=len(new) or out[off:off+len(old)]!=old:
            raise RuntimeError("Native resolution instruction mismatch at "+hex(off))
        out[off:off+len(new)]=new
    return out

@contextmanager
def native_resolution(work,env):
    work=Path(work).resolve()
    patched=Path(env["PATCHED"]).resolve()
    if not patched.is_relative_to(work) or patched.name!="patched_v655360":
        raise RuntimeError("Unexpected active rewrite directory: "+str(patched))
    main=patched/"main.patched.bin";fix=patched/"main.fixups.tsv"
    if sha((work/"extract/v655360/ExeFS/main").read_bytes())!=ORIGINAL_SHA or sha(fix.read_bytes())!=FIXUPS_SHA:
        raise RuntimeError("Original module identity mismatch")
    original=main.read_bytes();changed=patch_bytes(original)
    report={"build_id":BUILD,"original_sha256":ORIGINAL_SHA,"rewrite_sha256":REWRITTEN_SHA,
            "patched_sha256":sha(changed),"patches":[{"offset":hex(o),"before":a,"after":b} for o,a,b in PATCHES],
            "key_page":hex(KEY_PAGE),"data_slot":32,"device_validated":False}
    log=work/"logs/native-resolution-patch.json";log.parent.mkdir(parents=True,exist_ok=True)
    log.write_text(json.dumps(report,indent=2))
    tmp=main.with_suffix(".resolution-tmp")
    try:
        tmp.write_bytes(changed);os.replace(tmp,main)
        print("CH2iOS: verified native Unity resolution patch (9 sites); color/depth sizes before allocation",flush=True)
        yield
    finally:
        tmp.write_bytes(original);os.replace(tmp,main)
        if sha(main.read_bytes())!=REWRITTEN_SHA:raise RuntimeError("Original rewrite cache restoration failed")

def verify_macho(data):
    if len(data)<32 or struct.unpack_from("<I",data)[0]!=0xfeedfacf:raise RuntimeError("Expected thin 64-bit Mach-O")
    n=struct.unpack_from("<I",data,16)[0];at=32;found=[]
    for _ in range(n):
        if at+8>len(data):raise RuntimeError("Truncated Mach-O command")
        cmd,size=struct.unpack_from("<II",data,at)
        if size<8 or at+size>len(data):raise RuntimeError("Invalid Mach-O command")
        if cmd==0x19:
            if size<72:raise RuntimeError("Invalid segment")
            count=struct.unpack_from("<I",data,at+64)[0]
            if 72+80*count>size:raise RuntimeError("Invalid section table")
            for i in range(count):
                s=at+72+80*i
                if data[s:s+16].split(b"\0")[0]==b"__dmmainx0":
                    length,offset=struct.unpack_from("<QI",data,s+40);found.append((offset,length))
        at+=size
    if len(found)!=1:raise RuntimeError("Missing unique embedded native main text")
    base,length=found[0]
    for off,_,new in PATCHES:
        b=bytes.fromhex(new)
        if off+len(b)>length or data[base+off:base+off+len(b)]!=b:
            raise RuntimeError("IPA native resolution instruction missing at "+hex(off))
    print("CH2iOS: all nine ARM64 resolution patches verified in packaged Mach-O",flush=True)

def selftest():
    assert len(PATCHES)==9
    seen=set()
    for off,old,new in PATCHES:
        a,b=bytes.fromhex(old),bytes.fromhex(new)
        assert off%4==0 and len(a)==len(b) and len(a)%4==0
        for i in range(off,off+len(a)):
            assert i not in seen;seen.add(i)
        words=struct.unpack("<"+"I"*(len(b)//4),b)
        if words[0]&0x9f000000!=0x90000000:continue
        w=words[0];imm=((w>>5)&0x7ffff)*4+((w>>29)&3)
        if imm&0x100000:imm-=0x200000
        assert (off&~0xfff)+(imm<<12)==KEY_PAGE
        assert words[1]&0xffc00000==0x29400000
        assert ((words[1]>>15)&0x7f)*4==32
        assert ((words[1]>>5)&31)==(w&31)
    try:patch_bytes(b"wrong")
    except RuntimeError:pass
    else:raise AssertionError("unreviewed input accepted")
    print("Native resolution patch manifest verified")
if __name__=="__main__":selftest()
