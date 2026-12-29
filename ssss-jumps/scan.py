#!/usr/bin/env python3
"""Read-only VC10 call-site evidence. No guest execution or platform changes."""
import argparse, hashlib, json, re, struct
from pathlib import Path
import pefile
import capstone
from capstone.x86_const import X86_OP_IMM, X86_OP_MEM
NAMES = {"_setjmp3", "longjmp", "_except_handler3", "_except_handler4_common"}
EXPECTED = "509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"

def scan(sections, slots):
    cs = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    cs.detail = True
    rows = {name: {"iat": addr, "thunks": [], "direct_calls": [], "thunk_calls": []}
            for addr, name in slots.items()}
    def decoded(data, offset, va, opcode, size, target):
        ins = next(cs.disasm(data[offset:offset+15], va+offset, count=1), None)
        if not ins or ins.mnemonic != opcode or ins.size != size or len(ins.operands)!=1:
            return False
        op = ins.operands[0]
        if size == 5:
            return op.type == X86_OP_IMM and (op.imm & 0xffffffff) == target
        return (op.type == X86_OP_MEM and not op.mem.base and not op.mem.index
                and (op.mem.disp & 0xffffffff) == target)
    thunks = {}
    for va, data in sections:
        for target, name in slots.items():
            for prefix, opcode, key in ((b"\xff\x15", "call", "direct_calls"),
                                        (b"\xff\x25", "jmp", "thunks")):
                needle = prefix + struct.pack("<I", target)
                for match in re.finditer(re.escape(needle), data):
                    offset = match.start()
                    if not decoded(data, offset, va, opcode, 6, target):
                        continue
                    site = va+offset
                    row = {"site": site}
                    if opcode == "call":
                        row["fallthrough"] = site+6
                    else:
                        thunks[site] = name
                    rows[name][key].append(row)
    for va, data in sections:
        for match in re.finditer(b"\xe8", data):
            offset = match.start()
            if offset+5>len(data):
                continue
            site = va+offset
            target = (site+5+struct.unpack_from("<i",data,offset+1)[0])&0xffffffff
            if target in thunks and decoded(data,offset,va,"call",5,target):
                rows[thunks[target]]["thunk_calls"].append(
                    {"site":site,"target":target,"fallthrough":site+5})
    return rows

def selftest():
    base, iat, thunk = 0x401000, 0x500000, 0x401020
    raw = bytearray(b"\x90"*64)
    raw[0:5] = b"\xe8"+struct.pack("<i",thunk-(base+5))
    raw[8:14] = b"\xff\x15"+struct.pack("<I",iat)
    raw[32:38] = b"\xff\x25"+struct.pack("<I",iat)
    rows=scan([(base,bytes(raw))],{iat:"_setjmp3"})["_setjmp3"]
    assert rows["thunk_calls"] == [{"site":base,"target":thunk,"fallthrough":base+5}]
    assert rows["direct_calls"] == [{"site":base+8,"fallthrough":base+14}]
    assert rows["thunks"] == [{"site":thunk}]
    assert not scan([(base,b"\xe8\x00")],{iat:"longjmp"})["longjmp"]["thunk_calls"]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    selftest()
    with args.exe.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=EXPECTED: raise SystemExit("Unexpected executable SHA-256")
    with pefile.PE(str(args.exe)) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:raise SystemExit("Expected PE32 x86")
        slots={i.address:i.name.decode("ascii")
               for d in pe.DIRECTORY_ENTRY_IMPORT if d.dll.lower()==b"msvcr100.dll"
               for i in d.imports if i.name and i.name.decode("ascii") in NAMES}
        if set(slots.values())!=NAMES or len(slots)!=4:
            raise SystemExit("VC10 import inventory mismatch")
        sections=[(pe.OPTIONAL_HEADER.ImageBase+s.VirtualAddress,
                   s.get_data()[:min(s.Misc_VirtualSize,s.SizeOfRawData)])
                  for s in pe.sections if s.Characteristics&0x20000000]
        rows=scan(sections,slots)
    # Known evidence for the exact already-recompiled PE, not a runtime trace.
    if {x["site"] for x in rows["_setjmp3"]["thunk_calls"]}!={0x89aba7,0x89fc0a}:
        raise SystemExit("setjmp caller evidence changed")
    report={"source_sha256":digest,"imports":rows,"candidate_only":True,
            "aot_continuations_verified":False,"guest_executed":False,
            "registered_new_imports":0}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
