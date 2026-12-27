"""Bounded test lifter for synthetic x86 register/branch routines only."""
import argparse
import pathlib
import random
import subprocess
from capstone import Cs,CS_ARCH_X86,CS_MODE_32
from capstone.x86 import X86_OP_REG,X86_OP_IMM

REG={"eax","ecx","edx","ebx"}
# ECX countdown sum; zero-input early exit; uint32 wrap.
FIXTURES={
 "sumdown":bytes.fromhex("89 c1 31 c0 85 c9 74 05 01 c8 49 75 fb c3"),
 "mix":bytes.fromhex("05 78 56 34 12 35 ef cd ab 90 2d 01 00 00 00 c3"),
 "select":bytes.fromhex("83 f8 07 75 06 b8 2a 00 00 00 c3 83 e8 01 c3"),
}
def emit(name,code):
    md=Cs(CS_ARCH_X86,CS_MODE_32)
    md.detail=True
    ins=list(md.disasm(code,0))
    if sum(i.size for i in ins)!=len(code) or not ins or ins[-1].mnemonic!="ret":
        raise ValueError("Incomplete decode")
    addresses={i.address for i in ins}
    targets={i.operands[0].imm for i in ins if i.mnemonic in {"jmp","je","jne"}}
    if not targets<=addresses:
        raise ValueError("Invalid branch target")
    def value(o):
        if o.type==X86_OP_IMM:
            return f"0x{o.imm&0xffffffff:08x}u"
        if o.type==X86_OP_REG and md.reg_name(o.reg) in REG:
            return md.reg_name(o.reg)
        raise ValueError("Unsupported operand")
    def dest(o):
        if o.type!=X86_OP_REG:
            raise ValueError("Destination is not a register")
        return value(o)
    lines=[f"u32 {name}(u32 input) {{","  u32 eax=input, ecx=0, edx=0, ebx=0;","  unsigned zf=0;"]
    for i in ins:
        m=i.mnemonic
        op=i.operands
        if i.address in targets:
            lines.append(f"L{i.address:x}: ;")
        if m=="mov":
            lines.append(f"  {dest(op[0])}={value(op[1])};")
        elif m in {"add","sub","xor","and","or"}:
            d=dest(op[0]); v=value(op[1]); sym={"add":"+","sub":"-","xor":"^","and":"&","or":"|"}[m]
            lines.append(f"  {d} {sym}= {v}; zf=({d}==0u);")
        elif m in {"inc","dec"}:
            d=dest(op[0]); sym="+" if m=="inc" else "-"
            lines.append(f"  {d} {sym}=1u; zf=({d}==0u);")
        elif m in {"test","cmp"}:
            sym="&" if m=="test" else "-"
            lines.append(f"  zf=(({value(op[0])} {sym} {value(op[1])})==0u);")
        elif m in {"je","jne","jmp"}:
            guard={"je":"if(zf) ","jne":"if(!zf) ","jmp":""}[m]
            lines.append(f"  {guard}goto L{op[0].imm:x};")
        elif m=="ret" and not op:
            lines.append("  return eax;")
        else:
            raise ValueError("Unsupported instruction: "+m)
    lines.append("}")
    return "\n".join(lines)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--compiler",default="cc")
    p.add_argument("--ios",action="store_true")
    args=p.parse_args()
    root=pathlib.Path("build-ssss")
    root.mkdir(exist_ok=True)
    c=root/"probe.c"
    c.write_text("typedef unsigned int u32;\n_Static_assert(sizeof(u32)==4,\"u32 size\");\n"+"\n".join(emit(k,v) for k,v in FIXTURES.items()),encoding="utf-8")
    print("[1/3] Synthetic x86 decoded and translated to C (no runtime decoding)",flush=True)
    rng=random.Random(348710)
    mask=0xffffffff
    rows=[]
    for n in [0,1,7,8,65535,65536]+[rng.randrange(10000) for _ in range(256)]:
        rows.append(f"{{{n}u,{n*(n+1)//2&mask}u,0u}}")
    for n in [0,1,7,8,mask]+[rng.getrandbits(32) for _ in range(256)]:
        expected=((((n+0x12345678)&mask)^0x90abcdef)-1)&mask
        rows.append(f"{{{n}u,{expected}u,1u}}")
        rows.append(f"{{{n}u,{42 if n==7 else (n-1)&mask}u,2u}}")
    test=root/"test.c"
    test.write_text("#include <stdio.h>\nunsigned sumdown(unsigned),mix(unsigned),select(unsigned);\n"
         "static const unsigned cases[][3]={"+",".join(rows)+"};\n"
         "int main(void){for(unsigned i=0;i<sizeof cases/sizeof cases[0];++i){unsigned n=cases[i][0],which=cases[i][2];"
         "unsigned got=which==0?sumdown(n):which==1?mix(n):select(n);"
         "if(got!=cases[i][1]){fprintf(stderr,\"mismatch %u\\n\",i);return 1;}}"
         "printf(\"AOT_NATIVE_TEST_OK %zu vectors\\n\",sizeof cases/sizeof cases[0]);return 0;}\n",encoding="utf-8")
    binary=root/"probe-test"
    subprocess.run([args.compiler,"-std=c11","-O2",str(c),str(test),"-o",str(binary)],check=True)
    subprocess.run([str(binary.resolve())],check=True)
    print("[2/3] Native compiler and differential fixture results validated",flush=True)
    if args.ios:
        sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
        obj=root/"probe-ios.o"
        subprocess.run(["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=c11","-O2","-c",str(c),"-o",str(obj)],check=True)
        desc=subprocess.check_output(["file",str(obj)],text=True)
        print(desc,flush=True)
        if "arm64" not in desc or "Mach-O" not in desc:
            raise RuntimeError("Unexpected iOS object format")
        subprocess.run(["xcrun","vtool","-show-build",str(obj)],check=True)
        print("[3/3] IOS_ARM64_OBJECT_OK (synthetic probe, not a game executable)",flush=True)
    else:
        print("[3/3] Native test complete; iOS object built in separate job",flush=True)
if __name__=="__main__":
    main()
