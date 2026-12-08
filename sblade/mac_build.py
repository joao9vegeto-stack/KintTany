"""Restore validated Linux handoff and use pinned native iOS builder."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tarfile, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/"config.json").read_text())
def validate():
    h=json.loads((ROOT/"handoff.json").read_text())
    for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id"):
        if h.get(k)!=C[k]: raise RuntimeError("Handoff mismatch: "+k)
    if h.get("linux_stage") not in ("build_shaders","build_mac_host","build_vk_shaders","build_gl_shaders"): raise RuntimeError("Unverified Linux stage")
    for k in ("work","romfs"):
        item=h[k]
        if not item.get("id") or int(item["size"])<=0 or not re.fullmatch(r"[a-f0-9]{64}",item["sha256"]): raise RuntimeError("Invalid Drive asset "+k)
    return h
def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
UPSTREAM_FIX = "6713c1c6102e7a7d71a2e41766097168b82a2d1e"
def patch_first_device_build(engine):
    subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],UPSTREAM_FIX],check=True)
    paths=["dm/gfx/tools/dmsh_xlate_bin/dmsh_xlate","dm/gfx/tools/dmsh_chain.lock",
           "dm/third_party/ryujinx/src/Ryujinx.Graphics.Shader/Instructions/InstEmitAmpereMem.cs"]
    subprocess.run(["git","-C",str(engine),"checkout",UPSTREAM_FIX,"--",*paths],check=True)
    def replace(path, old, new):
        p=engine/path
        s=p.read_text()
        if s.count(old)!=1: raise RuntimeError("Unexpected upstream anchor: "+path)
        s=s.replace(old,new,1)
        if p.suffix==".py": compile(s,str(p),"exec")
        p.write_text(s)
    replace("dm/host/hle_svc.c","    g_as = reserve_guest_as(stack_offset, base_stack, base_alias, padding, expand_stack, expand_alias, &stack, &alias);","    // SBlade2iOS: test actual virtual address space, not RAM entitlement.\n#if TARGET_OS_IPHONE\n    g_as = MAP_FAILED;\n    if (!(getenv(\"DM_ALIAS_SIZE\") && *getenv(\"DM_ALIAS_SIZE\")) && base_alias < UINT64_C(0xfa0000000)) {\n        const size_t candidate = UINT64_C(0xfa0000000);\n        const size_t headroom = UINT64_C(0x20000000);\n        size_t need = stack_offset + base_stack + candidate + padding;\n        uint8_t *probe = mmap(NULL, need + headroom, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);\n        if (probe != MAP_FAILED) {\n            if (munmap(probe + need, headroom)) die(\"SBlade VA probe trim (errno %d)\", errno);\n            g_as = probe; stack = base_stack; alias = candidate;\n            LOG(\"[mem] SBlade2iOS: 62.5 GiB alias probe passed, physical memory not committed\");\n        } else {\n            LOG(\"[RED] [mem] SBlade2iOS: 62.5 GiB alias probe failed (errno %d); falling back to normal layout; full engine reservation may fail\", errno);\n        }\n    }\n    if (g_as == MAP_FAILED)\n#endif\n    g_as = reserve_guest_as(stack_offset, base_stack, base_alias, padding, expand_stack, expand_alias, &stack, &alias);")
    replace("dm/gfx/tools/dmsh_build.py","try: RT_PLAN = dmsh_rt_build.make_job(dmsh_rt_compile.package_record(key, rec_of(key)[1]) for key in sorted(RT_KEYS)) if RT_KEYS else None","if RT_KEYS: print(\"[RED] SBlade2iOS diagnostic raster/compute build: native RT runtime unsupported; omitted keys:\", \" \".join(sorted(RT_KEYS)), flush=True)\ntry: RT_PLAN = None  # intentionally omit only unsupported universal RT library")
    print("[SBlade2iOS] Diagnostic build: raster/compute only, guarded 62.5 GiB iOS VA probe",flush=True)

def prepare_verified_profile(work):
    profile=work/"profile"/C["title_id"]/"game.tsv"
    rows=profile.read_text().splitlines()
    rows=[r for r in rows if not r.startswith("depth_mode\t")]
    rows.append("depth_mode\tzero")
    profile.write_text("\n".join(rows)+"\n")
    return profile

def main():
    p=argparse.ArgumentParser();p.add_argument("--validate-only",action="store_true");a=p.parse_args()
    h=validate()
    if a.validate_only: return
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from drive_chunks import download_drive_file
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    temp=Path(os.environ["RUNNER_TEMP"]);work=temp/"sblade-work";out=temp/"sblade-output";engine=temp/"sblade-engine"
    work.mkdir();out.mkdir()
    free=shutil.disk_usage(temp).free
    required=int(h["romfs"]["size"])+int(h["work"]["size"])+30*2**30
    print(f"[SBlade2iOS] Storage after cleanup: {free/2**30:.2f} GiB free; {required/2**30:.2f} GiB required (30 GiB build headroom)",flush=True)
    if free < required: raise RuntimeError(f"Insufficient Mac disk: {free/2**30:.2f} GiB free; {required/2**30:.2f} GiB required")
    for key,dest in (("work",temp/"sblade-work.tar"),("romfs",temp/"RomFS.img")):
        item=h[key]
        meta=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents",supportsAllDrives=True).execute()
        if C["drive_folder_id"] not in meta.get("parents",[]): raise RuntimeError("Asset outside project folder")
        download_drive_file(api,{**meta,**item},dest,credentials=cred)
        if digest(dest)!=item["sha256"]: raise RuntimeError("SHA-256 mismatch")
        if key=="work":
            with tarfile.open(dest) as t: t.extractall(work,filter="data")
            dest.unlink()
            print("[SBlade2iOS] Workspace restored; temporary tar removed before RomFS download.",flush=True)
    (temp/"RomFS.img").rename(work/"extract/v0/RomFS.img")
    subprocess.run(["git","init",str(engine)],check=True)
    subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
    subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
    assert subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==C["engine_pin"]
    from engine_patch import apply
    apply(engine)
    patch_first_device_build(engine)
    prepare_verified_profile(work)
    icon=work/"extract/v0/icon.jpg"
    icon_args=["--icon",str(icon)] if icon.is_file() else []
    if not icon_args: print("[RED] Original NUP icon absent; diagnostic IPA uses upstream default icon",flush=True)
    ipa=out/"SBlade2iOS.ipa"
    subprocess.run([sys.executable,str(engine/"scripts/build_ipa_from_nsp.py"),str(work),"--title-id",C["title_id"],"--package","v0","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","Stellar Blade",*icon_args,"--no-heap-check","--work-dir",str(work),"--profile-out",str(work/"profile"),"--out",str(ipa),"--progress","lines"],check=True)
    with zipfile.ZipFile(ipa) as z:
        if z.testzip() is not None: raise RuntimeError("IPA CRC failure")
        names=z.namelist()
        if not any(n.startswith("Payload/") and n.endswith("/Info.plist") for n in names): raise RuntimeError("Invalid IPA")
        if any(n.lower().endswith("/romfs.img") for n in names): raise RuntimeError("Bundled RomFS is not thin")
    (out/"build-report.json").write_text(json.dumps({**{k:C[k] for k in ("project","title_id","package_version","engine_pin","patch_id")},"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(ipa),"ipa_size":ipa.stat().st_size,"romfs_sha256":h["romfs"]["sha256"],"diagnostic_build":True,"rt_library":"omitted: upstream unsupported native RT stack requirement","memory_probe":"62.5 GiB alias, guarded; fallback normal layout","original_icon":bool(icon_args),"signed_sured_backport":UPSTREAM_FIX},indent=2))
if __name__=="__main__": main()
