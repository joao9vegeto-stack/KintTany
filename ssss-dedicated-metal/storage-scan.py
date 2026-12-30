"""Check four known x86 call sites; historical SDK layout, not a complete indirect-call graph."""
import hashlib, json, os, struct
from pathlib import Path
import pefile
exe=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"
assert hashlib.sha256(exe.read_bytes()).hexdigest()=="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"
pe=pefile.PE(str(exe));base=pe.OPTIONAL_HEADER.ImageBase
iat=next(i.address for d in pe.DIRECTORY_ENTRY_IMPORT if d.dll.lower()==b"steam_api.dll" for i in d.imports if i.name==b"SteamRemoteStorage")
assert iat==0x112b804
def check(va,h):
    b=bytes.fromhex(h)
    assert pe.get_data(va-base,len(b))==b,hex(va)
check(0x71ebf1,"8b1d04b81201")
check(0x71ec0b,"ffd38b108bc88b423cffd0")
check(0x71ec16,"ffd38b10578bc88b424456ffd0")
check(0x7d8b0b,"ff1504b812018b4b148b108b12518b4d088b095168e84efe018bc8ffd2")
check(0x7d8c67,"ff1504b812018b4b148b108b5204518b4d088b095168e84efe018bc8ffd2")
report={"observed_slots":{"0":"FileWrite","1":"FileRead","15":"GetFileCount","17":"GetQuota"},"quota_output_width":32,"abi":"consistent with RemoteStorage012; exact nominal version unverified","cloud_enabled":False,"provider_authorized":False,"gameplay_verified":False}
Path("build-ssss-host/local-storage-call-sites.json").write_text(json.dumps(report,indent=2))
print("SSSS_LOCAL_STORAGE_CALL_SITES",json.dumps(report),flush=True)
