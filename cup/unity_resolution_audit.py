"""Read-only analysis of original Cuphead Unity screen calls."""
import json,re,sys
from pathlib import Path
EXPECTED="d02cd50295124a48968488416e7e692b"

def audit(engine,work):
    engine,work=Path(engine),Path(work)
    out=work/"logs/unity-resolution-audit.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    report={"build_id_expected":EXPECTED,"status":"unresolved","patch_applied":False}
    try:
        sys.path.insert(0,str(engine/"dm/tools"))
        import nso,unity_fps
        from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
        main=work/"extract/v655360/ExeFS/main"
        m=nso.read(main)
        bid=m.build_id[:16].hex()
        report["build_id"]=bid
        if bid!=EXPECTED:raise ValueError("unexpected game build")
        image=bytes(m.image); ro=m.segments[1][0]; data=m.segments[2][0]
        names=sorted({x.decode("ascii") for x in re.findall(rb'UnityEngine\.(?:Screen|Display|PlayerSettings)::[A-Za-z0-9_.$:(), &\[\]<>]{1,160}(?=\x00)',image[ro:data]) if any(y in x.lower() for y in (b"resolution",b"width",b"height",b"fullscreen",b"activate"))})
        rel=unity_fps.relocated(image)
        calls=unity_fps.icall_table(image,rel,ro,data)
        calls.update(unity_fps.icall_offset_table(image,rel,m.text_end,ro,data,names))
        calls.update(unity_fps.icall_code(image,rel,m.text_end,ro,data,names))
        report["names"]=names
        cs=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
        def block(offset,limit=48):
            return [{"offset":hex(i.address),"op":i.mnemonic,"args":i.op_str} for i in cs.disasm(image[offset:min(m.text_end,offset+4*limit)],offset)]
        functions=[]
        for name in names:
            off=calls.get(name)
            if off is None or not 0<=off<m.text_end:continue
            resolved=unity_fps.follow(image,off,m.text_end)
            if resolved is None:continue
            ins=block(resolved)
            for j,x in enumerate(ins):
                if x["op"]=="ret":
                    ins=ins[:j+1];break
            targets=[]
            for x in ins:
                if x["op"] in ("bl","b") and x["args"].startswith("#0x"):
                    target=int(x["args"][1:],16)
                    if 0<=target<m.text_end and target not in targets:targets.append(target)
            functions.append({"name":name,"registration":hex(off),"resolved":hex(resolved),"instructions":ins,"direct_targets":[{"offset":hex(t),"instructions":block(t,32)} for t in targets[:8]]})
        report["functions"]=functions
        report["status"]="located; review engine call semantics before mutation" if functions else "no verified registration found"
    except Exception as ex:
        report["error"]=type(ex).__name__+": "+str(ex)
    out.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("CH2iOS Unity resolution audit:",report["status"],";",len(report.get("functions",[])),"verified call registrations; no guest patch",flush=True)
    return report
