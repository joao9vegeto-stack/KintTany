#!/usr/bin/env python3
"""Bounded static dependency analysis from real build 13 startup addresses.
No execution, no indirect target guessing, no game data in reports.
"""
import os,pathlib,json,collections,struct
import pefile,capstone
from capstone.x86_const import X86_OP_IMM,X86_OP_MEM
O=pathlib.Path("build-ssss-host")
pe=pefile.PE(str(pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/SSSS.exe"))
base=pe.OPTIONAL_HEADER.ImageBase
sections=[(base+s.VirtualAddress,s.get_data()) for s in pe.sections if s.Characteristics&0x20000000]
slots={i.address:(d.dll.decode("ascii").lower(),i.name.decode("ascii") if i.name else "ord"+str(i.ordinal)) for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports}
inventory={(x["dll"],x["name"]):x["status"] for x in json.loads((O/"import-inventory.json").read_text())}
cs=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32);cs.detail=True
# Start from the last observed constructor and the real entrypoint, including
# previously reached initializer range. This is deliberately not a coverage claim.
seeds=[0x00f2a060,0x004012a1,0x00f29fd0,0x00f2a000,base+pe.OPTIONAL_HEADER.AddressOfEntryPoint]
# Recover complete observed C++ initializer pointer array rather than only
# the previous crash point. Require the exact 3 known consecutive addresses.
sig=struct.pack("<III",0x00e6c2af,0x01129595,0x00f28cb0)
def codeptr(a):
    return any(va<=a<va+len(data) for va,data in sections)
for sec in pe.sections:
    if sec.Characteristics&0x20000000:continue
    raw=sec.get_data()
    at=raw.find(sig)
    if at<0:continue
    for off in range(at,min(len(raw)-3,at+32768),4):
        a=struct.unpack_from("<I",raw,off)[0]
        if not a:break
        if not codeptr(a):break
        seeds.append(a)
seeds.extend([0x00f2bd20,0x00f2bd00,0x00f2bcc0])
seeds=list(dict.fromkeys(seeds))
queue=collections.deque(seeds);seen=set();found=collections.defaultdict(set);unresolved=0
def insn(addr):
    for va,data in sections:
        if va<=addr<va+len(data):
            return next(cs.disasm(data[addr-va:addr-va+15],addr,count=1),None)
limit=250000
while queue and len(seen)<limit:
    addr=queue.popleft()
    if addr in seen:continue
    seen.add(addr);i=insn(addr)
    if i is None:continue
    if i.group(capstone.CS_GRP_RET) or i.mnemonic in ("int3","ud2","hlt","int"):continue
    if i.group(capstone.CS_GRP_CALL) or i.group(capstone.CS_GRP_JUMP):
        op=i.operands[0] if i.operands else None
        if op and op.type==X86_OP_IMM:queue.append(op.imm&0xffffffff)
        elif op and op.type==X86_OP_MEM and not op.mem.base and not op.mem.index and (op.mem.disp&0xffffffff) in slots:
            found[slots[op.mem.disp&0xffffffff]].add(i.address)
        else:unresolved+=1
        if i.mnemonic in ("jmp","ljmp"):continue
    queue.append(addr+i.size)
    if len(seen)%10000==0:print(f"Frontier scan {len(seen)}/{limit} instruction budget | pending {len(queue)}",flush=True)
rows=[{"dll":k[0],"name":k[1],"status":inventory.get(k,"unknown"),"static_call_sites":len(v),"sample_addresses":[f"{a:08x}" for a in sorted(v)[:5]]} for k,v in found.items()]
rows.sort(key=lambda x:(x["status"] in ("registered","data"),-x["static_call_sites"],x["name"]))
report={"method":"bounded direct CFG and IAT references, not execution","seeds":[f"{s:08x}" for s in seeds],"visited":len(seen),"budget":limit,"unresolved_indirect_edges":unresolved,"budget_exhausted":bool(queue),"dependencies":rows}
(O/"startup-frontier.json").write_text(json.dumps(report,indent=2))
print("SSSS_STARTUP_FRONTIER",json.dumps({k:v for k,v in report.items() if k!="dependencies"}),flush=True)
for row in rows:
    if row["status"] not in ("registered","data"):print("FRONTIER_MISSING",row["dll"],row["name"],row["static_call_sites"],flush=True)
