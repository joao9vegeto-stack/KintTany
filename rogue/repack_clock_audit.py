"""Inspect the exact rewritten v0 guest clock routine; never modify guest bytes."""
from pathlib import Path
import hashlib, struct, json
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def audit(patches, out):
    root=Path(patches); data=(root/"main.patched.bin").read_bytes()
    meta=(root/"main.fixups.tsv").read_text(errors="replace")
    headers={f[1]:f[2] for l in meta.splitlines() if len(f:=l.split())>=3 and f[0]=="#"}
    text_end=int(headers["TEXT_END"],16)
    anchor=0xd65800 # documented v0 elapsed-clock observation, not a proven limiter
    if not (anchor+0x300 < text_end <= len(data)): raise RuntimeError("Rogue clock audit: anchor outside guest text")
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    start=anchor-0x400; end=anchor+0x400
    lines=["Rogue v0 ARM64 clock observation region (read-only)", "Main SHA256: "+hashlib.sha256(data).hexdigest(), "Known observation main+0xd65800; not a verified limiter.", "The PC FrameTiming period is a separate reference; no x86 addresses are used.", ""]
    for addr in range(start,end,4):
        ins=next(md.disasm(data[addr:addr+4],addr),None)
        if ins: lines.append(f"{addr:08x} {ins.bytes.hex():8} {ins.mnemonic:9} {ins.op_str}")
    # Candidate periods only; a floating constant is not a proof of timing semantics.
    for label,value in (("1000/64",15.625),("1000/60",1000/60),("1000/120",1000/120),("1000/30",1000/30),("1/64",1/64),("1/60",1/60),("1/120",1/120)):
        hits=[]
        for fmt in ("<f","<d"):
            b=struct.pack(fmt,value); pos=0; count=0
            while True:
                pos=data.find(b,pos)
                if pos<0: break
                if pos%4==0:
                    count+=1
                    if len(hits)<32: hits.append((fmt,hex(pos)))
                pos+=1
            lines.append(f"{label} {fmt}: {count} aligned candidates (not patched)")
        lines.append(str(hits))
    p=Path(out)/"timing-audit.txt";p.write_text("\n".join(lines)+"\n")
    print("Rogue clock audit: original v0 instructions and period candidates recorded; no unverified guest patch",flush=True)
