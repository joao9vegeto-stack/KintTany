"""Streaming ARH2/ARD replacement for the user's extracted XCXDE RomFS.
Format reference: https://github.com/Nenkai/XbxDeTool (public README).
No Switch executable hooks or external archive extraction required.
"""
import hashlib, struct, ctypes, ctypes.util
from pathlib import PurePosixPath

HEAD=struct.Struct("<4sIII")
ENTRY=struct.Struct("<QII")

def path_hash(path):
    data=("/"+path.lstrip("/").replace("\\","/").lower()).encode("ascii")
    try:
        import xxhash
        return xxhash.xxh64_intdigest(data)
    except ImportError:
        lib=ctypes.CDLL(ctypes.util.find_library("xxhash") or "libxxhash.so.0")
        fn=lib.XXH64
        fn.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_uint64]
        fn.restype=ctypes.c_uint64
        return fn(data,len(data),0)

def aligned(n,a):
    return (n+a-1)&-a

def read_exact(inp,n):
    b=inp.read(n)
    if len(b)!=n: raise ValueError("Truncated ARH2/ARD")
    return b

def parse_header(raw,ard_size):
    if len(raw)<HEAD.size: raise ValueError("Truncated ARH2 header")
    magic,count,align,reserved=HEAD.unpack_from(raw)
    if magic!=b"arh2" or not count or not align or align&(align-1) or align>1<<20 or HEAD.size+count*ENTRY.size>len(raw):
        raise ValueError("Invalid ARH2 header")
    entries=[]; offset=0; seen=set()
    for i in range(count):
        h,n,expanded=ENTRY.unpack_from(raw,HEAD.size+i*ENTRY.size)
        if h in seen or offset+n>ard_size: raise ValueError("Invalid ARH2 entry bounds or duplicate hash")
        seen.add(h)
        entries.append((h,n,expanded,offset))
        offset+=aligned(n,align)
    if offset>aligned(ard_size,align): raise ValueError("Invalid ARD alignment")
    return align,entries

def make_plans(image,index,mods):
    """Map all matching archive copies; a patch archive may override a base archive."""
    targets={}
    for path in mods:
        if path.lower().startswith(("skyline/","exefs/")): continue
        h=path_hash(path)
        if h in targets: raise ValueError("Translation hash collision: "+path)
        targets[h]=path
    plans={}; found=set()
    names={k.lower():k for k,v in index.items() if not v[0]}
    with open(image,"rb") as inp:
        for header in names.values():
            if not header.lower().endswith((".arh",".arh2")): continue
            stem=header.rsplit(".",1)[0].lower()
            data=names.get(stem+".ard") or names.get(stem+".ard2")
            if not data: continue
            _,off,size=index[header]
            inp.seek(off); raw=read_exact(inp,size)
            if raw[:4]!=b"arh2": continue
            _,dataoff,datasize=index[data]
            align,entries=parse_header(raw,datasize)
            selected={h:targets[h] for h,_,_,_ in entries if h in targets}
            if not selected: continue
            if data in plans or header in plans: raise ValueError("Ambiguous ARH2 pair")
            found.update(selected.values())
            new_header=bytearray(raw)
            for i,(h,n,expanded,offset) in enumerate(entries):
                if h in selected:
                    newsize=mods[selected[h]].file_size
                    if newsize<=0 or newsize>=1<<32: raise ValueError("Invalid replacement size")
                    ENTRY.pack_into(new_header,HEAD.size+i*ENTRY.size,h,newsize,0)
            plan={"header":header,"data":data,"header_bytes":bytes(new_header),"align":align,"entries":entries,"selected":selected,"dataoff":dataoff,"datasize":datasize}
            plans[header]=plan; plans[data]=plan
            print("PT-BR archive:",header,data,len(selected),"replacements",flush=True)
    return plans,found

def stream_data(plan,inp,out,z,mods):
    start=out.tell(); align=plan["align"]; selected=plan["selected"]
    for h,n,expanded,offset in plan["entries"]:
        if h in selected:
            path=selected[h]; member=mods[path]
            with z.open(member) as src:
                payload=src.read()
            if len(payload)!=member.file_size: raise ValueError("Truncated translation payload")
            out.write(payload)
            out.write(b"\0"*(aligned(len(payload),align)-len(payload)))
        else:
            # Preserve original compressed bytes and original inter-entry padding.
            inp.seek(plan["dataoff"]+offset)
            count=min(aligned(n,align),plan["datasize"]-offset)
            left=count
            while left:
                b=read_exact(inp,min(left,8<<20)); out.write(b); left-=len(b)
            if count<aligned(n,align): out.write(b"\0"*(aligned(n,align)-count))
    return out.tell()-start

def verify_plans(image,index,plans,z,mods):
    records={}
    with open(image,"rb") as inp:
        for key,p in plans.items():
            if key!=p["header"]: continue
            _,off,size=index[key]
            inp.seek(off); raw=read_exact(inp,size)
            if raw!=p["header_bytes"]: raise ValueError("Repacked ARH2 header mismatch")
            _,base,ds=index[p["data"]]
            _,entries=parse_header(raw,ds)
            for h,n,expanded,offset in entries:
                if h not in p["selected"]: continue
                path=p["selected"][h]
                expected=z.read(mods[path]); inp.seek(base+offset)
                actual=read_exact(inp,n)
                if expanded or actual!=expected: raise ValueError("Repacked ARD payload mismatch: "+path)
                records.setdefault(path,[]).append({"archive":p["data"],"bytes":n,"sha256":hashlib.sha256(actual).hexdigest()})
    return records
