#!/usr/bin/env python3
"""Conservative AOT argument-register localization, not whole-program FASTARGS."""
import argparse
import re
from pathlib import Path

FUNCTION=re.compile(r"(?m)^DEFINE_REX_FUNC\((sub_[0-9A-Fa-f]{8})\) \{\n(?P<body>.*?)^\}",re.S|re.M)
REG=re.compile(r"\bctx\.(r(?:[3-9]|10))\b")
# Only complete 64-bit integer writes; operands can be pure bitwise/arithmetic
# on the argument registers and integer literals. No memory, flags, calls,
# labels, branches, trap, assembly, hooks, or implicit control-flow effects.
ASSIGN=re.compile(r"^ctx\.(r(?:[3-9]|10))\.(u64|s64) = (?P<rhs>[^;]+);$")
TOKEN=re.compile(r"ctx\.r(?:[3-9]|10)\.(?:u64|s64)|0[xX][0-9A-Fa-f]+(?:[uUlL]+)?|\d+(?:[uUlL]+)?|[ \t()+\-*&|^~<>]")
MARK="// Wolverine leaf argument locals v1"
def convert(m):
    body=m.group("body")
    if MARK in body: return m.group(0)
    code=[l.strip().split("//",1)[0].strip() for l in body.splitlines()]
    code=[l for l in code if l]
    if not code or code[0]!="REX_FUNC_PROLOGUE();":return m.group(0)
    code=code[1:]
    if code and code[-1]=="return;":code=code[:-1]
    if len(code)<3:return m.group(0)
    used=set(); written=set()
    for line in code:
        a=ASSIGN.fullmatch(line)
        if not a:return m.group(0)
        rhs=a.group("rhs")
        if TOKEN.sub("",rhs) or "//" in rhs:return m.group(0)
        used.update(REG.findall(line));written.add(a.group(1))
    if not used or not written:return m.group(0)
    # Preserve prologue and public PPC ABI, including every written volatile
    # register; no assumption about the caller's convention.
    first=body.index("REX_FUNC_PROLOGUE();")+len("REX_FUNC_PROLOGUE();")
    prefix=body[:first]+"\n\t"+MARK+"\n"
    prefix+="".join("\tauto w_"+r+" = ctx."+r+";\n" for r in sorted(used))
    tail=body[first:].lstrip("\n")
    tail=REG.sub(lambda x:"w_"+x.group(1),tail)
    epilogue="".join("\tctx."+r+" = w_"+r+";\n" for r in sorted(written))
    ret=re.search(r"(?m)^[ \t]*return;[ \t]*$",tail)
    if ret:tail=tail[:ret.start()]+epilogue+tail[ret.start():]
    else:tail=tail.rstrip()+"\n"+epilogue
    return m.group(0)[:m.start("body")-m.start()]+prefix+tail+"}"
def selftest():
    s="DEFINE_REX_FUNC(sub_12345678) {\n\tREX_FUNC_PROLOGUE();\n\tctx.r3.u64 = ctx.r4.u64 + 1;\n\tctx.r5.u64 = ctx.r3.u64 ^ 7;\n\tctx.r3.u64 = ctx.r5.u64 + 3;\n\treturn;\n}"
    p=FUNCTION.sub(convert,s)
    assert MARK in p and "ctx.r5 = w_r5;" in p and p.index("ctx.r5 = w_r5;")<p.index("return;")
    assert FUNCTION.sub(convert,p)==p
    assert FUNCTION.sub(convert,s.replace("ctx.r4.u64 + 1","REX_LOAD_U64(ctx.r4.u64)"))==s.replace("ctx.r4.u64 + 1","REX_LOAD_U64(ctx.r4.u64)")
    assert FUNCTION.sub(convert,s.replace("ctx.r3.u64 ^ 7","ctx.r31.u64 ^ 7"))==s.replace("ctx.r3.u64 ^ 7","ctx.r31.u64 ^ 7")
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("sources",nargs="*",type=Path)
    ap.add_argument("--apply",action="store_true")
    args=ap.parse_args()
    selftest()
    eligible=0
    for p in args.sources:
        s=p.read_text(encoding="utf-8")
        n=FUNCTION.sub(convert,s)
        eligible+=n.count(MARK)
        if args.apply and n!=s:p.write_text(n,encoding="utf-8")
    print(f"Wolverine leaf argument registers: eligible={eligible} apply={args.apply}; full FASTARGS ABI not enabled")
if __name__=="__main__":main()
