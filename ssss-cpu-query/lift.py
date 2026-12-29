"""Re-lift exactly the three disassembled, padding-bounded CPU query routines."""
import hashlib,json,sys
from pathlib import Path
import pefile
SHA="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"
SPECS=[(0x4fc960,0x4fc9ec,0x4fc99d),(0x9cdc90,0x9cdceb,0x9cdcab),(0x9e9ac0,0x9e9ae3,0x9e9ac7)]
def main():
    exe,vendor,out,report=map(Path,sys.argv[1:])
    if hashlib.sha256(exe.read_bytes()).hexdigest()!=SHA:raise RuntimeError("source changed")
    sys.path.insert(0,str(vendor))
    from tools.lift import lift32_cpu as l
    pe=pefile.PE(str(exe));base=pe.OPTIONAL_HEADER.ImageBase;l.IMAGE_BASE=base
    read=lambda a,n:pe.get_data(a-base,n)
    lf=l.Lifter(str(exe),pe.OPTIONAL_HEADER.SizeOfImage,read)
    lf.reloc_vas={base+e.rva for b in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]) for e in b.entries if e.type==3}
    original=lf.translate
    def translate(i,labels):
        if i.mnemonic=="cpuid":return ["ssss_cpuid(c);"]
        if i.mnemonic=="rdtsc":return ["ssss_rdtsc(c);"]
        if i.mnemonic in ("pusha","pushal","pushad"):return ["ssss_pushad(c);"]
        if i.mnemonic in ("popa","popal","popad"):return ["ssss_popad(c);"]
        return original(i,labels)
    lf.translate=translate
    bodies=[];rows=[]
    for start,end,site in SPECS:
        code=read(start,end-start);ins=list(lf.md.disasm(code,start))
        assert read(start-1,1)==b"\xcc" and read(end,1)==b"\xcc"
        assert ins and ins[-1].address+ins[-1].size==end and ins[-1].mnemonic=="ret"
        assert [i.address for i in ins if i.mnemonic=="cpuid"]==[site]
        assert read(site,2)==b"\x0f\xa2"
        body=lf.lift_function(code,start)
        if "RECOMP_TODO(" in body or "extent ends mid-function" in body:raise RuntimeError("Unsupported bounded candidate "+hex(start))
        a=f"void L_{start:08X}(CPU *c)"
        assert body.count(a)==1
        body=body.replace(a,f"static void SSSS_cpu_{start:08X}(CPU *c)")
        bodies.append(body)
        rows.append({"entry":hex(start),"end_exclusive":hex(end),"cpuid":hex(site),"rdtsc":[hex(i.address) for i in ins if i.mnemonic=="rdtsc"],"instructions":len(ins)})
    out.write_text('#include "ssss_cpu_query.h"\n'+"\n\n".join(bodies)+"\n")
    report.write_text(json.dumps({"source_sha256":SHA,"routines":rows,"original_archive_changed":False,"virtual_cpu_features":"conservative; no optional extensions"},indent=2))
    print("SSSS_CPU_QUERY_LIFT_OK",json.dumps(rows),flush=True)
if __name__=="__main__":main()
