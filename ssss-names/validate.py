import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text());b=json.loads((p/"import-coverage.json").read_text());s=b["coverage"]
if a["failures"] or s.get("registered",0)<473 or s.get("data",0)<10 or s.get("missing",0)>6 or s.get("authentication_required",0)!=13:
    raise SystemExit("RTTI name closure gate failed")
print("SSSS_RTTI_NAMES_GATE_OK",a["checks"],s,flush=True)


# Independent, read-only PE dependency evidence. Never load a DLL into the host,
# never accept a replacement based on a filename, never infer platform rights.
import argparse, collections, hashlib, os, re, struct
import pefile, capstone
from capstone.x86_const import X86_OP_MEM, X86_OP_IMM

def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()

def imp_name(i):
    return i.name.decode("ascii") if i.name is not None else "ord"+str(i.ordinal)

def import_rows(pe):
    out=[]
    for attr,kind in (("DIRECTORY_ENTRY_IMPORT","direct"),("DIRECTORY_ENTRY_DELAY_IMPORT","delay")):
        for d in getattr(pe,attr,[]):
            out.extend(dict(dll=d.dll.decode("ascii").lower(),symbol=imp_name(i),
                            ordinal=i.ordinal if i.name is None else None,kind=kind,
                            va=int(i.address)) for i in d.imports)
    return out

def export_rows(pe):
    return [dict(name=e.name.decode("ascii") if e.name is not None else None,
                 ordinal=int(e.ordinal),forwarder=e.forwarder.decode("ascii") if e.forwarder else None)
            for e in getattr(getattr(pe,"DIRECTORY_ENTRY_EXPORT",None),"symbols",[])]

def match_export(row, exports):
    matches=[e for e in exports if (e["ordinal"]==row["ordinal"] if row["ordinal"] is not None
                                   else e["name"]==row["symbol"])]
    if len(matches)!=1:
        return {"status":"absent_or_ambiguous","forwarder":None}
    e=matches[0]
    return {"status":"forwarded_unverified" if e["forwarder"] else "export_present_not_executed",
            "forwarder":e["forwarder"]}

def references(data, va, target, cs):
    # Find literal IAT operands and decode possible instruction starts.
    # The real start may still be unreachable or inside another instruction.
    # Report candidates, never present them as runtime observations.
    needle=struct.pack("<I",target)
    result={}
    pos=-1
    while True:
        pos=data.find(needle,pos+1)
        if pos<0:break
        for start in range(max(0,pos-11),pos):
            ins=next(cs.disasm(data[start:start+15],va+start,count=1),None)
            if ins is None or ins.size+start<pos+4:continue
            if getattr(ins,"disp_size",0)!=4 or start+ins.disp_offset!=pos:continue
            if not any(op.type==X86_OP_MEM and not op.mem.base and not op.mem.index
                       and (op.mem.disp&0xffffffff)==target for op in ins.operands):continue
            key=(ins.address,ins.size)
            result[key]={"va":f"{ins.address:08x}","mnemonic":ins.mnemonic,
                         "kind":"direct_call" if ins.mnemonic=="call" else
                                "direct_jump" if ins.mnemonic=="jmp" else "memory_reference"}
    return list(result.values())

def selftest(cs):
    addr=0x12345678
    raw=b"\x90\xff\x15"+struct.pack("<I",addr)+b"\xc3"
    assert any(x["va"]=="00401001" and x["kind"]=="direct_call"
               for x in references(raw,0x401000,addr,cs))
    assert not references(raw,0x401000,0x87654321,cs)
    # An ordinal and a name resembling an ordinal are distinct PE exports.
    ex=[{"name":"ord7","ordinal":3,"forwarder":"other.Func"},
        {"name":None,"ordinal":7,"forwarder":None}]
    assert match_export({"symbol":"ord7","ordinal":None},ex)["status"]=="forwarded_unverified"
    assert match_export({"symbol":"ord7","ordinal":7},ex)["status"]=="export_present_not_executed"
    assert match_export({"symbol":"missing","ordinal":None},ex)["status"]=="absent_or_ambiguous"

def audit_dependencies(exe, inventory, manifest_path=None):
    cs=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32);cs.detail=True
    selftest(cs)
    with pefile.PE(str(exe)) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:raise RuntimeError("Expected x86 PE")
        direct=import_rows(pe)
        direct_only=[r for r in direct if r["kind"]=="direct"]
        if len(direct_only)!=502 or len(inventory)!=502:raise RuntimeError("Incomplete IAT inventory")
        for r,i in zip(direct_only,inventory):
            if (r["dll"],r["symbol"])!=(i["dll"],i["name"]):
                raise RuntimeError("IAT inventory order mismatch")
            r["registration"]=i["status"]
        pending=[r for r in direct_only if r["registration"] not in ("registered","data")]
        sections=[(pe.OPTIONAL_HEADER.ImageBase+s.VirtualAddress,s.get_data())
                  for s in pe.sections if s.Characteristics&0x20000000]
        for n,row in enumerate(pending,1):
            matches=[]
            for va,data in sections:
                matches.extend(references(data,va,row["va"],cs))
            matches.sort(key=lambda x:(x["va"],x["kind"]))
            row["candidate_reference_count"]=len(matches)
            row["candidate_references"]=matches
            print(f"[{n}/{len(pending)}] {row['dll']}!{row['symbol']}: {len(matches)} static candidates",flush=True)
    # A user-provided manifest is a trust boundary, not an automatic download.
    # Format: {"dlls":{"steam_api.dll":{"path":"original/steam_api.dll","sha256":"..."}}}
    # Paths must remain under the manifest directory, and hashes must match.
    modules={}
    manifest={}
    if manifest_path is not None:
        manifest=json.loads(manifest_path.read_text())["dlls"]
        if not isinstance(manifest,dict):raise ValueError("dlls manifest must be a mapping")
    for dll in sorted({r["dll"] for r in pending}|set(manifest)):
        if dll not in manifest:
            modules[dll]={"status":"original_binary_not_available"}
            continue
        entry=manifest[dll];root=manifest_path.resolve().parent
        if not re.fullmatch(r"[a-z0-9_.-]+\.dll",dll):raise ValueError("Invalid module name")
        binary=(root/entry["path"]).resolve()
        if not binary.is_relative_to(root) or binary.name.lower()!=dll:
            raise ValueError("DLL path must remain within supplied directory")
        expected=entry["sha256"].lower()
        if not re.fullmatch(r"[a-f0-9]{64}",expected):raise ValueError("Invalid expected SHA-256")
        if not binary.is_file() or binary.stat().st_size>128*1024*1024:
            raise ValueError("DLL absent or exceeds static parser limit")
        actual=digest(binary)
        if actual!=expected:raise ValueError("DLL SHA-256 mismatch")
        with pefile.PE(str(binary)) as dep:
            if dep.FILE_HEADER.Machine!=0x14c or not dep.FILE_HEADER.Characteristics&0x2000:
                raise ValueError("Not an x86 Windows DLL")
            exports=export_rows(dep)
            dependencies=import_rows(dep)
            modules[dll]={"status":"hash_matched_static_only","sha256":actual,
                          "imports":dependencies,"export_count":len(exports),
                          "forwarders":[e for e in exports if e["forwarder"]],
                          "required_exports":[dict(symbol=r["symbol"],ordinal=r["ordinal"],
                                                   **match_export(r,exports))
                                              for r in direct if r["dll"]==dll]}
    return {"source_sha256":digest(exe),"pending_count":len(pending),"pending":pending,
            "modules":modules,"candidate_sites_not_runtime_trace":True,
            "dlls_executed":False,"platform_authorization_verified":False,
            "selftest_passed":True}

parser=argparse.ArgumentParser()
parser.add_argument("--trusted-dll-manifest",type=Path)
args=parser.parse_args()
exe=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"
inventory=json.loads((p/"import-inventory.json").read_text())
evidence=audit_dependencies(exe,inventory,args.trusted_dll_manifest)
(p/"remaining-native-dependencies.json").write_text(json.dumps(evidence,indent=2))
print("SSSS_REMAINING_EVIDENCE_OK",evidence["pending_count"],
      {name:entry["status"] for name,entry in evidence["modules"].items()},flush=True)
