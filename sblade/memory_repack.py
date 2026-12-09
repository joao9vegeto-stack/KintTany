"""Memory-fix native relink using the verified run #2 IPA's existing Metal library."""
import hashlib, json, os, re, shutil, subprocess, sys, tarfile, zipfile
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from drive_chunks import download_drive_file
from mac_build import C, validate, digest, patch_first_device_build, prepare_verified_profile
from engine_patch import apply
BASE={"id":"1s0C6fsj6vBqYtab-YdHdNkJvFIXgyjJr","name":"SBlade2iOS-2-4c6d3854.ipa","size":4742034932,"sha256":"795310659907684ca85e492bb34bbd6a830c40ea5648251a3795cf55fc573cee","md5":"01a7684780a9257f6de3208f0478bde2"}
BUILD="7dd1a600b0d3d1a623d1f77c44eb8f2500000000000000000000000000000000"
CHAIN="23dc076cb453"
ROOT=Path(__file__).resolve().parent
def run(cmd, **kw):
    subprocess.run([str(x) for x in cmd],check=True,**kw)
def change(path,old,new):
    s=path.read_text()
    if s.count(old)!=1: raise RuntimeError("Unexpected source anchor: "+str(path))
    s=s.replace(old,new,1)
    if path.suffix==".py": compile(s,str(path),"exec")
    path.write_text(s)
def main():
    h=validate()
    assert h.get("mode")=="memory-repack-v1"
    temp=Path(os.environ["RUNNER_TEMP"])
    work=temp/"sblade-work"; engine=temp/"sblade-engine"; out=temp/"sblade-output"
    for d in (work,engine,out,work/"logs"): d.mkdir(parents=True,exist_ok=True)
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    def fetch(item,dest):
        meta=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents",supportsAllDrives=True).execute()
        assert C["drive_folder_id"] in meta["parents"]
        assert int(meta["size"])==int(item["size"]) and meta["md5Checksum"]==item["md5"]
        download_drive_file(api,{**meta,**item},dest,credentials=cred)
        assert digest(dest)==item["sha256"],"SHA-256 mismatch"
    archive=temp/"sblade-work.tar"
    base=temp/"base.ipa"
    fetch(h["work"],archive)
    # Only the modules and profile are needed; do not restore the decoded or split shaders.
    with tarfile.open(archive) as t:
        members=[m for m in t.getmembers() if m.name.lstrip("./").split("/")[0] in ("profile","patched_v0","nro_v0") or m.name.lstrip("./").startswith("extract/v0/ExeFS/") or m.name.lstrip("./") in ("extract/v0/icon.jpg","extract/v0/control.nacp")]
        t.extractall(work,members=members,filter="data")
    archive.unlink()
    fetch(BASE,base)
    profile=prepare_verified_profile(work).parent
    libroot=work/"shader/ios";libroot.mkdir(parents=True)
    def one(z,suffix):
        names=[n for n in z.namelist() if n.startswith("Payload/") and n.endswith(suffix)]
        if len(names)!=1: raise RuntimeError("Expected one IPA member "+suffix+" got "+str(names))
        return names[0]
    with zipfile.ZipFile(base) as z:
        member=one(z,"/msl/b-"+CHAIN+".img")
        library=libroot/("b-"+CHAIN+".img")
        with z.open(member) as a,library.open("wb") as b: shutil.copyfileobj(a,b,64*1024**2)
        for filename in ("shader_map.tsv","shader_pairs.tsv","pso_pairs.tsv","c1_full.tsv","cb_extent.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            names=[n for n in z.namelist() if n.startswith("Payload/") and n.endswith("/dm/"+filename)]
            if len(names)>1: raise RuntimeError("Ambiguous table "+filename)
            if names: (profile/filename).write_bytes(z.read(names[0]))
            elif filename in ("shader_map.tsv","c1_full.tsv","cb_extent.tsv"): raise RuntimeError("Missing table "+filename)
        romid=z.read(one(z,"/romfs.id"))
    library_hash=digest(library)
    print("[SBlade2iOS] Reused Metal image SHA-256:",library_hash,flush=True)
    base.unlink()
    run(["git","init","-q",engine])
    run(["git","-C",engine,"fetch","--depth","1",C["engine_repo"],C["engine_pin"]])
    run(["git","-C",engine,"checkout","--detach","FETCH_HEAD"])
    apply(engine);patch_first_device_build(engine)
    # Revert the unsuccessful 62.5 GiB probe; retain upstream iOS alias expansion.
    run(["git","-C",engine,"checkout",C["engine_pin"],"--","dm/host/hle_svc.c"])
    svc=engine/"dm/host/hle_svc.c"
    change(svc,"    uint64_t cap = alias_room();\n    if (!cap || r[param] <= cap) return;","    uint64_t cap = alias_room();\n#if TARGET_OS_IPHONE\n    if (cap > UINT64_C(0x300000000)) cap = UINT64_C(0x300000000); // leave VA for later allocations\n#endif\n    if (!cap || r[param] <= cap) return;")
    region=engine/"dm/tools/ue_region.py"
    change(region,"    if img.find(OPTION, ro_off, data_off) < 0: return None, None, None, None, 'no engine region option'","""    # Stellar Blade has the normal reservation sequence, but omits the option string.
    if img.find(OPTION, ro_off, data_off) < 0:
        if img[0x87cb244:0x87cb258] != bytes.fromhex('e81361b229cd74920101899a413504f91bf4fa94'):
            return None, None, None, None, 'no engine region option'
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM); md.detail = True
        if 0xc6882c0 not in plt_stubs(img, text_end, ALLOCATE):
            raise RuntimeError('Stellar Blade reservation import changed')
        got, why = size_store(img, 0x87cb254, 0x87cb22c, md)
        if got != (0x87cb250, 1, None):
            raise RuntimeError('Stellar Blade reservation store mismatch: '+str((got,why)))
        return (*got, 0x87cb254, 'Stellar Blade verified region store at 0x87cb250; size in x1')""")
    allocator=engine/"dm/tools/ue_malloc.py"
    change(allocator,"        if not any((word(q) & 0xFFFFFC1F) == 0xF9000000 | d for q in range(a + 4, min(text_end, a + 48), 4)): continue   # str xD, [xM]","""        if vt == 0xd779bb8 and a == 0x87ed62c:
            from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
            from capstone.arm64 import ARM64_OP_REG, ARM64_OP_MEM
            md = Cs(CS_ARCH_ARM64, CS_MODE_ARM); md.detail = True
            store = None
            for ins in md.disasm(img[a+4:a+256], a+4):
                ops = ins.operands
                # The vtable must be written to the object (x0 or its saved x19).
                if ins.mnemonic in ('str','stp') and ops and ops[0].type == ARM64_OP_REG and ins.reg_name(ops[0].reg) == f'x{d}':
                    mem = ops[-1]
                    if mem.type == ARM64_OP_MEM and ins.reg_name(mem.mem.base) in ('x0','x19') and mem.mem.disp == 0 and not ins.writeback:
                        store = ins.address; break
                if ins.mnemonic in ('bl','blr','b','br','ret','retab') or any(ins.reg_name(r) in (f'x{d}',f'w{d}') for r in ins.regs_access()[1]): break
            if store is None: raise RuntimeError('Stellar Blade vtable store not proved')
            print(f'SBlade2iOS verified Binned3 vtable store {store:#x}', flush=True)
        elif not any((word(q) & 0xFFFFFC1F) == 0xF9000000 | d for q in range(a + 4, min(text_end, a + 48), 4)): continue""")
    change(allocator,"        start = max((t for t in list(bl) + list(b) + list(dtors) if t <= a), default=None)","""        if vt == 0xd779bb8 and a == 0x87ed62c:
            entries = [t for t in bl if a-128 <= t <= a and word(t) in (0xd503237f,0xd503233f)]
            if len(entries) != 1: raise RuntimeError('Stellar Blade constructor entry ambiguous: '+str(entries))
            start = entries[0]
        else:
            start = max((t for t in list(bl) + list(b) + list(dtors) if t <= a), default=None)""")
    sys.path.insert(0,str(engine/"dm/tools"))
    import nso, ue_region, ue_malloc
    source=work/"extract/v0/ExeFS/main"
    m=nso.read(source)
    assert m.build_id.hex()==BUILD,"Wrong main build"
    img=bytes(m.image)
    reg=ue_region.find(img,m.text_end,m.segments[1][0],m.segments[2][0])
    assert reg[:4]==(0x87cb250,1,None,0x87cb254),reg
    alloc=ue_malloc.find(img,m.text_end,m.segments[1][0],m.segments[2][0],len(img)+m.bss)
    assert alloc[0] and alloc[1]==0xd779bb8 and alloc[2] in ue_malloc.LAYOUTS,alloc
    print("[SBlade2iOS] Reservation:",reg[-1],"\n[SBlade2iOS] Allocator:",alloc[-1],flush=True)
    del img,m
    env=dict(os.environ,DM_GAME=C["title_id"],GAME=C["title_id"],DM_GAMES_DIR=str(profile.parent),DM_GAMES_FIRST="1",DM_REWRITE_J=str(min(4,max(2,os.cpu_count() or 2))),PYTHONUNBUFFERED="1")
    # Re-run only the guest main with the new gates; SDK and subsdk2 remain untouched.
    new=work/"main-memory-rewrite";new.mkdir()
    env["SBLADE_REWRITER"]=str(engine/"dm/tools/patch_nso.py")
    p=subprocess.Popen([sys.executable,"-u",str(ROOT/"colab/prepare_linux.py"),str(source),str(new),"main"],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)
    with (work/"logs/rewrite-main-memory.log").open("w") as f:
        for line in p.stdout:
            f.write(line);f.flush()
            if "SBlade2iOS main" in line or "[RED]" in line or "FMallocBinned3" in line or "Stellar Blade" in line: print(line,end="",flush=True)
    if p.wait(): raise RuntimeError("Main rewrite failed; see logs")
    patched=work/"patched_v0"
    fixes=(new/"main.fixups.tsv").read_text()
    assert "# UE_REGION_RET\t0x87cb258" in fixes and "# UE_MALLOC_VT\t" in fixes and "# UE_MALLOC_SLOT\t" in fixes
    for suffix in ("patched.bin","fixups.tsv","gates.tsv","cuts.tsv","obs.tsv","sites.tsv","changed.tsv"):
        f=new/("main."+suffix);assert f.is_file(),suffix
        shutil.copy2(f,patched/f.name)
    print("[SBlade2iOS] Main rewrite verified with both memory gates; shader compiler not invoked.",flush=True)
    # Restore original ROMFS solely for identity/marker checks, never embed it.
    rom=work/"extract/v0/RomFS.img"
    fetch(h["romfs"],rom)
    env.pop("SBLADE_REWRITER",None)
    env.update(W=str(work/"ipa"),PATCHED=str(patched),ROMFS=str(rom),MSL_IOS=str(libroot),GFXAPI="nvn",AOC="",DM_PYTHON=sys.executable,DM_COPY_ROMFS="NO",DM_DISPLAY_NAME="Stellar Blade",DM_APP_VERSION="1.0",DM_BUNDLE_ID="org.nxnative.0400341027e14000",DM_LANG="pt-BR",DM_SHOW_FPS="1",DM_PSO_GPUS="none",DM_ICON=str(rom.parent/"icon.jpg"),DM_XCODE_DERIVED_DATA=str(work/"xcode-derived-data"))
    got=subprocess.check_output([sys.executable,str(engine/"dm/gfx/tools/dmsh_chain.py"),"--header"],env=env,text=True).strip()
    assert got==CHAIN,("Shader chain mismatch",got,CHAIN)
    ipa=out/"SBlade2iOS.ipa"
    run(["bash",engine/"dm/ios/tools/build_ipa.sh",ipa],env=env)
    # The repack must have the same shader image and RomFS identity.
    with zipfile.ZipFile(ipa) as z:
        assert z.read(one(z,"/romfs.id"))==romid
        assert not any(n.lower().endswith("/romfs.img") for n in z.namelist())
        with z.open(one(z,"/msl/b-"+CHAIN+".img")) as f:
            assert hashlib.file_digest(f,"sha256").hexdigest()==library_hash
    report={**{k:C[k] for k in ("project","title_id","package_version","engine_pin","patch_id")},"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(ipa),"ipa_size":ipa.stat().st_size,"romfs_sha256":h["romfs"]["sha256"],"repack_base_sha256":BASE["sha256"],"shader_chain":CHAIN,"shader_image_sha256":library_hash,"shader_recompiled":0,"memory_fix":"verified region and Binned3 gates; dynamic cap 12 GiB","device_tested":False}
    (out/"build-report.json").write_text(json.dumps(report,indent=2))
    print("[SBlade2iOS] IPA VERIFIED, 0 shaders recompiled.",flush=True)
if __name__=="__main__":main()
