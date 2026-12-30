"""Discover the MSVC byte-indexed jump-table form across the original PE.
All table operands and case pointers must have PE HIGHLOW relocations.
No runtime code generation and no guessed targets.
"""
import re,struct
FAMILY=(0x00539830,0x00539890,0x005398f0,0x00539960,0x005399b0,0x00539a00)
FAMILY_CASES=(0x0053984e,0x00539855,0x005398ae,0x005398b5,0x0053990e,0x00539915,0x0053997e,0x00539985,0x005399ce,0x005399d5,0x00539a48,0x00539a1e,0x00539a24,0x00539a2d,0x00539a36,0x00539a3f)
RX=re.compile(rb'(?:\x83\xf8(?P<small>.)|\x3d(?P<large>.{4}))(?:\x77(?P<short>.)|\x0f\x87(?P<long>.{4}))\x0f\xb6\x80(?P<idx>.{4})\xff\x24\x85(?P<ptr>.{4})',re.S)
def scan(recovery):
    result={};rel=recovery.lf.reloc_vas
    for lo,raw in recovery.sections:
        end=lo+len(raw)
        for m in RX.finditer(raw):
            n=(m["small"][0] if m["small"] else struct.unpack("<I",m["large"])[0])+1
            idx=struct.unpack("<I",m["idx"])[0];ptr=struct.unpack("<I",m["ptr"])[0]
            jmp=lo+m.end()-7
            if not 1<=n<=4096 or not lo<=idx<=end-n or jmp-4 not in rel or jmp+3 not in rel:continue
            selection=raw[idx-lo:idx-lo+n]
            count=max(selection)+1
            if count>129 or not lo<=ptr<=end-4*count:continue
            if any(ptr+4*k not in rel for k in range(count)):continue
            cases=struct.unpack_from("<"+"I"*count,raw,ptr-lo)
            if not all(lo<=c<end and abs(c-jmp)<65536 and raw[c-lo] not in (0,0xcc,0xf4) for c in cases):continue
            op=next(recovery.lf.md.disasm(recovery.code(jmp),jmp,count=1),None)
            if not op or op.mnemonic!="jmp" or op.size!=7:continue
            if not all(next(recovery.lf.md.disasm(recovery.code(c),c,count=1),None) for c in cases):continue
            result[jmp]=cases
    if result.get(0x00539907)!=(0x0053990e,0x00539915):raise RuntimeError("Original crash jump table not verified")
    if not set(FAMILY_CASES)<=set(c for cases in result.values() for c in cases):raise RuntimeError("Switch family incomplete")
    print("SSSS_GLOBAL_SWITCH_SCAN",len(result),"verified tables",len({c for cases in result.values() for c in cases}),"destinations",flush=True)
    return result
