"""Use names exported by both user-supplied Android ARM64 libraries as
candidate x86 addresses, not as executable code. The original PE supplies
every instruction. The map is private, hash-pinned and read-only."""
import hashlib,json,time
from pathlib import Path
ID="16CQy8efIzOVSp9cOgdbRbp7tFjN_S48L"
PARENT="15A_cjEye6luQzy8E7j97BzkbcWrNgv0m"
MAP_SHA="175627f1ae2a403ada81bbf4b273d00e157c9c3e88a7680d697391fd5a69e840"
APK_SHA="23838adf587f5934edef0c4eb46decb3fc4d7cc6c43cd7309245bd619854fdac"
EXE_SHA="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"
ROOT_BATCH=256
CLOSURE_BATCH=768

def load(recovery):
    import aot_batch as B
    if not B._SECRET:raise RuntimeError("Private APK index credential unavailable")
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    creds=service_account.Credentials.from_service_account_info(json.loads(B._SECRET),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=creds,cache_discovery=False)
    meta=api.files().get(fileId=ID,fields="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)",supportsAllDrives=True).execute()
    if (meta.get("trashed") or PARENT not in meta.get("parents",[]) or
        not meta.get("permissions") or any(p.get("type")!="user" for p in meta["permissions"]) or
        meta.get("sha256Checksum")!=MAP_SHA or int(meta.get("size",0))!=1555206):
        raise RuntimeError("Private APK map identity/privacy mismatch")
    raw=api.files().get_media(fileId=ID,supportsAllDrives=True).execute(num_retries=3)
    if hashlib.sha256(raw).hexdigest()!=MAP_SHA:raise RuntimeError("APK map download mismatch")
    d=json.loads(raw)
    if d["format"]!="ssss-apk-symbol-hints-v1" or d["apk_sha256"]!=APK_SHA or d["exe_sha256"]!=EXE_SHA:
        raise RuntimeError("APK/PE identity mismatch")
    addresses={int(a,16) for a in d["addresses"]}
    if len(addresses)!=141347:raise RuntimeError("APK symbol census mismatch")
    return addresses

def expand(recovery):
    import integrate as I
    import native_recovery as N
    # A second invocation after Metal recovery must not repeat this pass.
    marker=I.R/"apk-symbol-audit-completed.json"
    if marker.exists():return
    before=set(recovery.known)
    addresses=load(recovery)
    missing=addresses-before
    eligible=[];invalid=0
    for i,a in enumerate(sorted(missing),1):
        code=recovery.code(a)
        ins=next(recovery.lf.md.disasm(code,a,count=1),None) if code and code[0] not in (0,0xcc,0xf4) else None
        if not ins or ins.mnemonic in ("int3","ud2","hlt","int","retf","iret","iretd"):invalid+=1
        else:eligible.append(a)
        if i%4096==0:print(f"APK census {i}/{len(missing)} | {len(eligible)} candidate entries",flush=True)
    # Prioritize evidence near the known crash families. All other candidates
    # remain in the private map; do not equate a named address with a
    # fully verified function. Use a bounded first batch to preserve
    # time for actual battle validation in the same runner.
    focus=(0x00d1bc00,0x00d19e7d,0x00c2bef0,0x00bed750,0x00c77ab0,0x00e79a30)
    eligible.sort(key=lambda a:(a in recovery.attempted,min(abs(a-b) for b in focus),a))
    selected=[a for a in eligible if a not in recovery.attempted][:ROOT_BATCH]
    summary={"apk_named_executable_entries":len(addresses),"already_linked":len(addresses&before),
             "missing_before":len(missing),"invalid_or_trap":invalid,"eligible_missing":len(eligible),
             "selected_roots":len(selected),"closure_budget":CLOSURE_BATCH,
             "original_pe_only":True,"full_coverage_verified":False}
    I.report("apk-symbol-audit.json",summary)
    print("SSSS_APK_CROSSCHECK",json.dumps(summary),flush=True)
    if selected:
        old=N.MAX_CLOSURE
        try:
            N.MAX_CLOSURE=CLOSURE_BATCH
            recovery.recover_many([],selected)
        finally:N.MAX_CLOSURE=old
    summary.update(added_native_entries=len(recovery.known-before),
                   remaining_named_addresses=len(addresses-recovery.known),
                   apk_named_entries_added=len((recovery.known-before)&addresses))
    I.report("apk-symbol-audit.json",summary)
    marker.write_text(json.dumps(summary))
    print("SSSS_APK_EXPANSION_RESULT",json.dumps(summary),flush=True)
