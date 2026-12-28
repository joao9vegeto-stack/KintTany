#!/usr/bin/env python3
"""Match the actual PE's 502 slots to audit output without confusing ordinal names."""
import json,os,pathlib,collections,hashlib
import pefile
root=pathlib.Path("build-ssss-host")
exe=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"
sha=hashlib.file_digest(exe.open("rb"),"sha256").hexdigest()
pe=pefile.PE(str(exe))
rows=json.loads((root/"import-inventory.json").read_text())
slots=[(d.dll.decode("ascii").lower(),i) for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports]
if len(slots)!=len(rows) or len(rows)!=502:raise RuntimeError("Incomplete direct PE inventory")
counts=collections.Counter()
for row,(dll,i) in zip(rows,slots):
    display=i.name.decode("ascii") if i.name else "ord"+str(i.ordinal)
    if row["dll"]!=dll or row["name"]!=display:raise RuntimeError("IAT report does not match executable")
    row["iat_va"]=f"{i.address:08x}"
    row["ordinal"]=i.ordinal if i.import_by_ordinal else None
    row["loader_symbol"]="ord"+str(i.ordinal) if i.import_by_ordinal else display
    if dll=="steam_api.dll":
        row["validation"]="external_module_unverified"
    elif dll=="ws2_32.dll" and display in ("socket","bind","connect","listen","accept","send","recv","sendto","recvfrom","select","shutdown","closesocket","ioctlsocket","getsockopt","setsockopt","getpeername","getsockname","gethostbyname"):
        row["validation"]="offline_error_only" if row["status"]=="registered" else "unimplemented"
    else:
        row["validation"]="registered_not_end_to_end_verified" if row["status"] in ("registered","data") else "unimplemented"
    counts[row["validation"]]+=1
delayed=[{"dll":d.dll.decode("ascii","replace"),"count":len(d.imports)} for d in getattr(pe,"DIRECTORY_ENTRY_DELAY_IMPORT",[])]
coverage=json.loads((root/"import-coverage.json").read_text())["coverage"]
report={"source_sha256":sha,"direct_slots":len(rows),"counts":dict(counts),"registered_counts":coverage,"delay_imports":delayed,"dynamic_loading_requires_runtime_trace":True,"external_dlls_transitive_inventory":"blocked: steam_api.dll download refused by provider as malware/spam; not executed or bypassed","gameplay_verified":False,"ipa_publication_allowed":False,"slots":rows}
(root/"full-dependency-ledger.json").write_text(json.dumps(report,indent=2))
print("SSSS_FULL_DEPENDENCY_LEDGER",json.dumps({k:v for k,v in report.items() if k!="slots"}),flush=True)
for row in rows:
    if row["validation"]!="registered_not_end_to_end_verified":print("DEPENDENCY",row["dll"],row["loader_symbol"],row["validation"],flush=True)
if coverage.get("registered",0)<364 or coverage.get("missing",0)>114:raise RuntimeError("Regression from build 18")
