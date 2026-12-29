"""Report direct platform references of the unchanged private executable.
Raw opcode pattern census, not a complete indirect-call graph."""
import hashlib,json,os,re,struct
from pathlib import Path
import pefile
p=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"
if hashlib.sha256(p.read_bytes()).hexdigest()!="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac":
    raise RuntimeError("original image mismatch")
pe=pefile.PE(str(p))
rows=[]
for dll in pe.DIRECTORY_ENTRY_IMPORT:
    if dll.dll.lower()!=b"steam_api.dll":continue
    for i in dll.imports:
        if not i.name:continue
        ptr=struct.pack("<I",i.address)
        row={"name":i.name.decode(),"direct_call_patterns":0,"jump_thunk_patterns":0}
        for s in pe.sections:
            if not s.Characteristics&0x20000000:continue
            raw=s.get_data()
            row["direct_call_patterns"]+=raw.count(b"\xff\x15"+ptr)
            row["jump_thunk_patterns"]+=raw.count(b"\xff\x25"+ptr)
        rows.append(row)
assert len(rows)==18
friends=next(r for r in rows if r["name"]=="SteamFriends")
assert friends["direct_call_patterns"]==15 and friends["jump_thunk_patterns"]==1
report={"imports":rows,"social_abi":"historical Friends014, observed slots 0,7,20,23,27",
        "abi_source":"SteamRE/open-steamworks ISteamFriends014.h; original DLL interface version not independently verified",
        "authorized_platform_provider":False,"complete_indirect_call_graph":False}
Path("build-ssss-host/platform-call-census.json").write_text(json.dumps(report,indent=2))
print("SSSS_PLATFORM_CALL_CENSUS",json.dumps(report),flush=True)
