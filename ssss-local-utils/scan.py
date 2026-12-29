"""Verify the six direct IAT/vtable call sites in the exact private source."""
import hashlib,json,os,re,struct
from pathlib import Path
import pefile
p=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"
assert hashlib.sha256(p.read_bytes()).hexdigest()=="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"
pe=pefile.PE(str(p))
iat=next(i.address for d in pe.DIRECTORY_ENTRY_IMPORT if d.dll.lower()==b"steam_api.dll" for i in d.imports if i.name==b"SteamUtils")
pattern=re.compile(re.escape(b"\xff\x15"+struct.pack("<I",iat)+b"\x8b\x10\x8b\xc8\x8b\x42")+b"(.)",re.DOTALL)
slots=[]
for s in pe.sections:
    if s.Characteristics&0x20000000:
        for m in pattern.finditer(s.get_data()):
            offset=m.group(1)[0]
            assert offset%4==0
            slots.append(offset//4)
assert sorted(slots)==[4,9,9,10,23,23],slots
report={"direct_calls":len(slots),"vtable_slots":sorted(set(slots)),"abi":"consistent with SteamUtils007; actual historical DLL ABI not independently verified","provider_verified":False}
Path("build-ssss-host/local-utils-call-sites.json").write_text(json.dumps(report,indent=2))
print("SSSS_LOCAL_UTILS_CALL_SITES",json.dumps(report),flush=True)
