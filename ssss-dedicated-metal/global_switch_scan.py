"""Whole-PE relocated byte-indexed switch census, all x86 GP index registers.
Retain the earlier EAX family and audit the ECX table observed on-device.
Only relocated code pointers and decoded indirect branches are accepted.
"""
import re,struct
FAMILY=(0x00539830,0x00539890,0x005398f0,0x00539960,0x005399b0,0x00539a00)
BATTLE_CASES=(0x00c2bfdc,0x00c2c0dd,0x00c2bfc1,0x00c2bf62,0x00c2c242)
FAMILY_CASES=(0x0053984e,0x00539855,0x005398ae,0x005398b5,0x0053990e,0x00539915,0x0053997e,0x00539985,0x005399ce,0x005399d5,0x00539a48,0x00539a1e,0x00539a24,0x00539a2d,0x00539a36,0x00539a3f)+BATTLE_CASES
REGS=("eax","ecx","edx","ebx","esp","ebp","esi","edi")
RX=re.compile(rb'\x0f\xb6([\x80-\xbf])(.{4})\xff\x24([\x85-\xbd])(.{4})',re.S)
def scan(recovery):
    result={};rel=recovery.lf.reloc_vas
    for lo,raw in recovery.sections:
        end=lo+len(raw)
        for m in RX.finditer(raw):
            mod=m[1][0];sib=m[3][0];src=mod&7;dst=(mod>>3)&7;index=(sib>>3)&7
            if src==4 or dst!=index or sib&0xc7!=0x85:continue
            idx,ptr=struct.unpack("<II",m[2]+m[4]);jmp=lo+m.start()+7
            if not lo<=idx<end or not lo<=ptr<end or jmp-4 not in rel or jmp+3 not in rel:continue
            # MSVC can put a short branch and a register reload between the
            # dominating unsigned range check and the table lookup.
            pre=raw[max(0,m.start()-40):m.start()]
            pat=(rb'(?:\x83'+bytes([0xf8+src])+rb'(.)|\x81'+bytes([0xf8+src])+rb'(.{4})'+
                 (rb'|\x3d(.{4})' if src==0 else b'')+rb')(?:\x77.|\x0f\x87.{4})')
            matches=list(re.finditer(pat,pre,re.S))
            if not matches:continue
            n=int.from_bytes(next(v for v in matches[-1].groups() if v is not None),"little")+1
            if not 1<=n<=4096 or idx+n>end:continue
            count=max(raw[idx-lo:idx-lo+n])+1
            if count>129 or ptr+4*count>end or any(ptr+4*k not in rel for k in range(count)):continue
            cases=struct.unpack_from("<"+"I"*count,raw,ptr-lo)
            if not all(lo<=c<end and abs(c-jmp)<65536 and raw[c-lo] not in (0,0xcc,0xf4) for c in cases):continue
            op=next(recovery.lf.md.disasm(recovery.code(jmp),jmp,count=1),None)
            mov=next(recovery.lf.md.disasm(recovery.code(jmp-7),jmp-7,count=1),None)
            if not op or op.mnemonic!="jmp" or op.size!=7 or not mov or mov.mnemonic!="movzx" or mov.size!=7:continue
            if len(op.operands)!=1 or op.reg_name(op.operands[0].mem.index)!=REGS[dst]:continue
            if op.operands[0].mem.scale!=4 or op.operands[0].mem.base!=0:continue
            if not all(next(recovery.lf.md.disasm(recovery.code(c),c,count=1),None) for c in cases):continue
            result[jmp]=(REGS[dst],cases)
    if result.get(0x00539907)!=("eax",(0x0053990e,0x00539915)):raise RuntimeError("Original EAX crash table not verified")
    if result.get(0x00c2bf5b)!=("ecx",BATTLE_CASES):raise RuntimeError("Build24 ECX collision table not verified")
    if not set(FAMILY_CASES)<=set(c for _,cases in result.values() for c in cases):raise RuntimeError("Switch family incomplete")
    print("SSSS_GLOBAL_SWITCH_SCAN",len(result),"verified tables",len({c for _,cases in result.values() for c in cases}),"destinations",flush=True)
    return result
