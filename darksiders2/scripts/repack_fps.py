#!/usr/bin/env python3
"""Binary-only repack of the tested D2DE2iOS IPA. No game data or compiler."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

TITLE = "010071800BA98000"
SOURCE_RUN = 47605272118
SOURCE_SHA = "08f80f1c8fe2fa478810e07b801ac5d3d1d495bf"
BAD = b"173e2edea9e5d9408b125f2cb34364223\0"
GOOD = b"173e2edea9e5d9408b125f2cb3436422\0\0"
FRAMEWORK = "DmGame" + TITLE + ".framework"

def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def run(*args, cwd=None):
    print("+", *map(str,args), flush=True)
    subprocess.run(list(map(str,args)), cwd=cwd, check=True)

def sections(data):
    require(len(data) >= 32 and data[:4] == b"\xcf\xfa\xed\xfe", "expected thin Mach-O 64")
    require(struct.unpack_from("<I", data, 4)[0] == 0x0100000c, "expected ARM64")
    n, size = struct.unpack_from("<II", data, 16)
    require(32+size <= len(data), "truncated load commands")
    pos = 32
    for _ in range(n):
        cmd, length = struct.unpack_from("<II", data, pos)
        require(length >= 8 and pos+length <= 32+size, "bad load command")
        if cmd == 0x19:
            require(length >= 72, "bad segment")
            count = struct.unpack_from("<I", data, pos+64)[0]
            require(72+80*count <= length, "bad sections")
            for j in range(count):
                q = pos+72+80*j
                name, seg = struct.unpack_from("<16s16s", data, q)
                sz, offset = struct.unpack_from("<QI", data, q+40)
                yield seg.rstrip(b"\0"), name.rstrip(b"\0"), offset, sz
        pos += length

def patch_binary(data):
    matches = []
    for seg,name,off,sz in sections(data):
        if (seg,name) != (b"__TEXT",b"__cstring"):
            continue
        require(off+sz <= len(data), "bad cstring bounds")
        cursor = off
        while True:
            at = data.find(BAD,cursor,off+sz)
            if at < 0:
                break
            require(at == off or data[at-1] == 0, "not a standalone Build ID")
            matches.append(at)
            cursor = at+len(BAD)
    require(1 <= len(matches) <= 3, f"expected merged or individual C string(s), got {len(matches)}")
    for at in matches:
        data[at:at+len(BAD)] = GOOD
    require(all(data[at:at+len(GOOD)] == GOOD for at in matches), "BID patch failed")
    print("BID: corrected 33 -> 32 hex characters; offsets:", [hex(x) for x in matches], flush=True)
    return matches

def selftest():
    # Minimal synthetic Mach-O with the exact invalid C string.
    h=bytearray(256)
    struct.pack_into("<IIIIIIII",h,0,0xfeedfacf,0x0100000c,0,6,1,152,0,0)
    struct.pack_into("<II16sQQQQIIII",h,32,0x19,152,b"__TEXT",0,256,0,256,7,5,1,0)
    struct.pack_into("<16s16sQQIIIIIIII",h,104,b"__cstring",b"__TEXT",0,64,192,0,0,0,0,0,0,0)
    h[192:192+len(BAD)]=BAD
    before=bytes(h)
    assert patch_binary(h)==[192]
    assert len(h)==len(before) and h[192:192+len(GOOD)]==GOOD
    assert sum(x!=y for x,y in zip(before,h))==1
    try:
        patch_binary(h)
    except RuntimeError:
        pass
    else:
        raise AssertionError("must reject already patched binary")
    print("Mach-O repack self-test passed",flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--selftest",action="store_true")
    a=p.parse_args()
    if a.selftest:
        selftest()
        return
    require(a.source and a.output,"missing source/output")
    source,output=a.source.resolve(),a.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    report=json.loads((source/"build-report.json").read_text())
    for k,v in {"project":"D2DE2iOS","title_id":TITLE,"package_version":"v0","github_sha":SOURCE_SHA,"shader_chain":"0724088d3779","framework":FRAMEWORK,"graphics":"nvn"}.items():
        require(report.get(k)==v,f"source report mismatch: {k}")
    ipa=source/report["ipa"]
    require(ipa.stat().st_size==report["ipa_size_bytes"] and digest(ipa)==report["ipa_sha256"],"source IPA checksum mismatch")
    out=output/"D2DE2iOS-DarksidersII.ipa"
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        run("/usr/bin/unzip","-q",ipa,"-d",root)
        apps=list((root/"Payload").glob("*.app"))
        require(len(apps)==1,"wrong app count")
        app=apps[0]
        fw=app/"Frameworks"/FRAMEWORK
        manifest=json.loads((fw/"game.manifest.json").read_text())
        require(manifest["title_id"].upper()==TITLE and manifest["framework"]==FRAMEWORK,"framework identity")
        fix=(fw/"dm/main.fixups.tsv").read_text()
        bid=re.search(r"^#\s*BUILD_ID\s+([a-fA-F0-9]+)",fix,re.M)
        require(bid and bid.group(1)[:32].lower().encode()==GOOD[:32],"real main BID does not match patch")
        exe=fw/manifest["framework_executable"]
        require(exe.is_file(),"missing framework executable")
        shaders=fw/"msl/b-0724088d3779.img"
        require(digest(shaders)==report["shader_payload"]["sha256"],"source shaders mismatch")
        profile=fw/"profile.tsv"
        profile_before=profile.read_bytes()
        launcher=fw/"dm/launcher.json"
        launcher_before=launcher.read_bytes()
        settings=json.loads(launcher_before)["settings"]
        require(any(r.get("env")=="DM_FPS_TARGET" and {str(x[0]) for x in r["options"]}=={"30","60"} for r in settings),"FPS menu missing")
        # Preserve the original signature's entitlements before modifying bytes.
        ent=output/"source-entitlements.plist"
        result=subprocess.run(["/usr/bin/codesign","-d","--entitlements",":-",str(app)],capture_output=True,check=True)
        require(b"com.apple.developer.kernel.increased-memory-limit" in result.stdout,"source entitlements missing")
        ent.write_bytes(result.stdout)
        before=digest(exe)
        data=bytearray(exe.read_bytes())
        offsets=patch_binary(data)
        exe.write_bytes(data)
        # No profile override: the engine must recognize the corrected Build ID,
        # not merely force presentation. Existing 30/60 selection stays intact.
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none",fw)
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
        run("/usr/bin/codesign","--verify","--deep","--strict",app)
        ent.unlink()
        require(profile.read_bytes()==profile_before and launcher.read_bytes()==launcher_before,"launcher/profile changed")
        require(digest(shaders)==report["shader_payload"]["sha256"],"shader image changed")
        if out.exists():out.unlink()
        run("/usr/bin/zip","-qry",out,".",cwd=root)
        # Verify all non-signature resources against the original archive, not just Metal.
        with zipfile.ZipFile(ipa) as z0, zipfile.ZipFile(out) as z1:
            prefix=f"Payload/{app.name}/"
            allowed={prefix+str(exe.relative_to(app)),prefix+app.name.removesuffix(".app")}
            def protected(z):
                return {n:(z.getinfo(n).file_size,z.getinfo(n).CRC) for n in z.namelist() if not n.endswith("/") and n not in allowed and "/_CodeSignature/" not in n}
            require(protected(z0)==protected(z1),"unexpected changed resources")
            require(z1.testzip() is None,"repack CRC failure")
        report.update({"source_run":SOURCE_RUN,"source_commit":SOURCE_SHA,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa":out.name,"ipa_size_bytes":out.stat().st_size,"ipa_sha256":digest(out),"repack":True,"recompiled_game_framework":False,"recompiled_shaders":False,"restored_romfs":False,"fps_build_id_correction":{"old":BAD[:-1].decode(),"new":GOOD[:-2].decode(),"file_offsets":offsets,"source_framework_sha256":before,"runtime_validation":"pending device test"}})
        report["frame_rate_choice"]["native_interval_patch"]=GOOD[:-2].decode()
        report["frame_rate_choice"]["game_engine_60fps_unlock_verified"]=False
        (output/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print("REPACK COMPLETE:",out,report["ipa_sha256"],flush=True)
if __name__=="__main__":
    main()
