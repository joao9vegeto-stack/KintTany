"""Bounded AOT candidate discovery from PE relocation-backed method tables.
No arbitrary byte pattern is accepted as a callable address.
"""
from collections import Counter
import json,struct
from pathlib import Path

# All are actual targets observed in successful earlier recovery rounds or
# the final unresolved target. Three earlier seeds also remain mandatory.
OBSERVED=(0x004a7f10,0x0043c4e0,0x00416e80,0x00808280,0x00882a40,
          0x00882af0,0x004ee490,0x004ee520,0x004ee8b0,0x004f44c0,0x004e8c40)
MAX_OPTIONAL=1024
MAX_CLOSURE=4096
MAX_ROUNDS=32

def candidate_tables(entries,known,observed,limit=MAX_OPTIONAL):
    """entries: (slot VA, executable target), sorted or unsorted.
    Runs of at least 3 adjacent relocated code pointers with at least
    one independently established callable entry. Prioritize runs containing
    observed targets, then confidence from known entries. No writable data.
    """
    runs=[];run=[]
    for slot,target in sorted(set(entries)):
        if run and slot!=run[-1][0]+4:
            runs.append(run);run=[]
        run.append((slot,target))
    if run:runs.append(run)
    candidates={}
    accepted_tables=0
    for group in runs:
        if len(group)<3:continue
        values={v for _,v in group}
        anchors=values & (known|observed)
        if not anchors:continue
        accepted_tables+=1
        strength=(len(values&observed),len(values&known),len(group))
        for slot,target in group:
            if target in known or target in observed:continue
            score=(*strength,-slot)
            if target not in candidates or score>candidates[target]:
                candidates[target]=score
    ordered=sorted(candidates,key=lambda t:(candidates[t],-t),reverse=True)
    return ordered[:limit],{"relocated_code_pointer_runs":len(runs),
                           "anchored_method_tables":accepted_tables,
                           "candidate_count":len(ordered),
                           "selected_count":min(limit,len(ordered)),
                           "deferred_count":max(0,len(ordered)-limit)}

def discover(recovery,out):
    pe=recovery.pe;base=recovery.base
    if pe.OPTIONAL_HEADER.Magic!=0x10b:raise RuntimeError("Expected PE32")
    read_only=[]
    for s in pe.sections:
        # IMAGE_SCN_MEM_READ, no execute and no write; no mutable pointers.
        if s.Characteristics&0x40000000 and not s.Characteristics&0xa0000000:
            lo=base+s.VirtualAddress
            raw=bytes(s.get_data()[:min(s.SizeOfRawData,s.Misc_VirtualSize or s.SizeOfRawData)])
            read_only.append((lo,raw))
    entries=[]
    for block in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]):
        for reloc in block.entries:
            if reloc.type!=3:continue # IMAGE_REL_BASED_HIGHLOW
            va=base+reloc.rva
            if va&3:continue
            for lo,raw in read_only:
                offset=va-lo
                if not 0<=offset<=len(raw)-4:continue
                target=struct.unpack_from("<I",raw,offset)[0]
                code=recovery.code(target)
                if code and code[0] not in (0x00,0xcc,0xf4):
                    ins=next(recovery.lf.md.disasm(code,target,count=1),None)
                    if ins and ins.mnemonic not in ("int3","ud2","hlt","int","retf","iret","iretd"):
                        entries.append((va,target))
                break
    seeds,report=candidate_tables(entries,recovery.known,set(OBSERVED))
    report.update({"original_sha256_verified":True,"observed_targets":[f"{a:08x}" for a in OBSERVED],
                   "relocated_code_pointer_count":len(entries),
                   "optional_candidates":[f"{a:08x}" for a in seeds],
                   "runtime_jit":False,"candidate_execution_verified":False})
    Path(out).write_text(json.dumps(report,indent=2))
    print("SSSS_AOT_DISCOVERY",json.dumps({k:v for k,v in report.items() if k!="optional_candidates"}),flush=True)
    return seeds
