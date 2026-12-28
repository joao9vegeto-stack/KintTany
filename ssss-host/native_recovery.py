"""Incremental AOT recovery on CI only. Never generate code on iOS."""
import collections,hashlib,os,pathlib,re,subprocess,sys,time
import capstone,pefile
from capstone.x86_const import X86_OP_IMM
import integrate as I

class Recovery:
    def __init__(self):
        sys.path.insert(0,str(pathlib.Path(os.environ["RUNNER_TEMP"])/"pcrecomp"))
        from tools.lift import lift32_cpu
        self.pe=pefile.PE(str(I.EXE))
        if hashlib.sha256(I.EXE.read_bytes()).hexdigest()!=I.prior.EXE[2]:raise RuntimeError("Source identity changed")
        self.base=self.pe.OPTIONAL_HEADER.ImageBase
        self.sections=[(self.base+s.VirtualAddress,bytes(s.get_data()[:min(s.SizeOfRawData,s.Misc_VirtualSize or s.SizeOfRawData)])) for s in self.pe.sections if s.Characteristics&0x20000000]
        lift32_cpu.IMAGE_BASE=self.base
        self.lf=lift32_cpu.Lifter(str(I.EXE),self.pe.OPTIONAL_HEADER.SizeOfImage,lambda a,n:self.pe.get_data(a-self.base,n))
        self.lf.reloc_vas={self.base+e.rva for b in getattr(self.pe,"DIRECTORY_ENTRY_BASERELOC",[]) for e in b.entries if e.type==3}
        self.lib=I.R/"libssss_aot.a";self.known=set(I.native_addresses(self.lib));self.initial=len(self.known)
        self.attempted=set();self.rounds=[];self.rejected={};self.traps=collections.Counter()
        sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
        self.flags=["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=gnu11","-O1","-Werror=implicit-function-declaration","-I",str(I.R)]
    def code(self,a):
        for va,raw in self.sections:
            if va<=a<va+len(raw):return raw[a-va:a-va+15]
        return b""
    def body(self,entry):
        terminal={"int3","ud2","hlt","int","syscall","sysenter","iret","iretd","retf","std"}
        q=collections.deque([entry]);ins={};deps=set();occupied={}
        while q:
            a=q.popleft()
            if a in ins:continue
            if len(ins)>=4096:deps.add(a);continue
            raw=self.code(a)
            i=next(self.lf.md.disasm(raw,a,count=1),None) if raw else None
            if i is None:continue
            if any(p in occupied and occupied[p]!=a for p in range(a,a+i.size)):raise ValueError("overlapping instructions")
            for p in range(a,a+i.size):occupied[p]=a
            ins[a]=i;m=i.mnemonic;nxt=a+i.size
            if m in terminal or i.group(capstone.CS_GRP_RET):continue
            if i.group(capstone.CS_GRP_CALL):
                if i.operands and i.operands[0].type==X86_OP_IMM:
                    t=i.operands[0].imm&0xffffffff
                    if t!=nxt and self.code(t):deps.add(t)
                q.append(nxt);continue
            if i.group(capstone.CS_GRP_JUMP) or m.startswith("loop"):
                if i.operands and i.operands[0].type==X86_OP_IMM:
                    t=i.operands[0].imm&0xffffffff
                    if self.code(t):q.append(t)
                if m not in ("jmp","ljmp"):q.append(nxt)
                continue
            q.append(nxt)
        if entry not in ins or ins[entry].mnemonic in terminal:raise ValueError("invalid/unsupported entry")
        self.lf.func_start=entry;self.lf.func_end=max(a+i.size for a,i in ins.items());self.lf.jumptables={}
        labels=set(ins);out=[f"void L_{entry:08X}(CPU*c){{",f"goto L_{entry:08X};"]
        for a,i in sorted(ins.items()):
            out.append(f"L_{a:08X}: ;")
            try:statements=self.lf.translate(i,labels) if i.mnemonic not in terminal else ["RECOMP_TODO("]
            except Exception:statements=["RECOMP_TODO("]
            if any("RECOMP_TODO(" in s for s in statements):
                m=re.sub("[^a-zA-Z0-9_ .]","",i.mnemonic)[:48];self.traps[m]+=1
                out.append(f'fprintf(stderr,"AOT_UNSUPPORTED_INSTRUCTION {a:08x} {m}\\n");fflush(stderr);abort();')
                continue
            out.extend(statements);nxt=a+i.size
            if i.group(capstone.CS_GRP_RET) or i.mnemonic in ("jmp","ljmp"):continue
            if nxt in labels:out.append(f"goto L_{nxt:08X};")
            elif self.code(nxt):deps.add(nxt);out.append(f"dispatch(c,0x{nxt:08X}u);return;")
            else:out.append(f'fprintf(stderr,"AOT_INVALID_FALLTHROUGH {nxt:08x}\\n");abort();')
        out.append("}");body="\n".join(out)
        for t in re.findall(r'dispatch\(c,\s*0x([0-9a-fA-F]+)u?\)',body):
            v=int(t,16)
            if self.code(v) and v not in labels:deps.add(v)
        return body,deps
    def recover(self,seed):
        if seed in self.known or seed in self.attempted or not self.code(seed):raise RuntimeError(f"Cannot recover target {seed:08x}")
        start=time.monotonic();q=collections.deque([seed]);pending=[];seen={seed}
        while q:
            a=q.popleft()
            if a in self.known or a in self.attempted:continue
            self.attempted.add(a)
            try:
                body,deps=self.body(a);pending.append((a,body))
                for d in sorted(deps):
                    if d not in seen and d not in self.known and len(seen)<256:seen.add(d);q.append(d)
            except Exception as e:self.rejected[f"{a:08x}"]=str(e)[:120]
            if len(self.attempted)%16==0:print(f"AOT recovery {len(seen)-len(q)}/{len(seen)} candidates | {len(pending)} lifted | {time.monotonic()-start:.1f}s",flush=True)
        objects=[];accepted=set()
        def compile_batch(batch,tag):
            if not batch:return
            src=I.R/f"repair-{len(self.rounds)}-{tag}.c";obj=src.with_suffix(".o")
            src.write_text('#include "cpu.h"\n#include <stdio.h>\n#include <stdlib.h>\nvoid dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'+"\n".join(s for _,s in batch))
            try:
                p=subprocess.run(self.flags+["-c",str(src),"-o",str(obj)],capture_output=True,text=True,timeout=180)
                ok=p.returncode==0
            except subprocess.TimeoutExpired:ok=False
            finally:src.unlink(missing_ok=True)
            if ok:objects.append(obj);accepted.update(a for a,_ in batch)
            elif len(batch)>1:
                mid=len(batch)//2;compile_batch(batch[:mid],tag+"a");compile_batch(batch[mid:],tag+"b")
            else:self.rejected[f"{batch[0][0]:08x}"]="native compiler rejected generated function"
        for i in range(0,len(pending),16):compile_batch(pending[i:i+16],str(i//16))
        self.rounds.append({"seed":f"{seed:08x}","compiled":len(accepted),"elapsed_s":round(time.monotonic()-start,2)})
        if seed not in accepted:self.report();raise RuntimeError(f"Observed target {seed:08x} could not be compiled")
        newlib=I.R/"libssss_aot_repair.a"
        filelist=I.R/"repair-objects.list";filelist.write_text("\n".join(str(x) for x in [self.lib,*objects])+"\n")
        I.run(["xcrun","libtool","-static","-o",str(newlib),"-filelist",str(filelist)])
        actual=set(I.native_addresses(newlib))
        if actual!=(self.known|accepted):raise RuntimeError("Incremental symbol inventory mismatch")
        os.replace(newlib,self.lib);self.known=actual;I.write_registry(actual);self.report()
        print(f"AOT_RECOVERY_OK seed={seed:08x} added={len(accepted)} total={len(actual)}",flush=True)
    def report(self):
        I.report("native-recovery.json",{"base_entries":self.initial,"native_entries":len(self.known),"rounds":self.rounds,"rejected":self.rejected,"unsupported_instruction_sites":dict(self.traps),"runtime_jit":False})
