#!/usr/bin/env python3
"""Read-only PE32 import/reference census; not a reachability proof."""
import argparse, hashlib, json, re, struct
from pathlib import Path
SHA='509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac'
REGISTERED={'SteamAPI_SetMiniDumpComment','SteamAPI_WriteMiniDump','SteamAPI_UnregisterCallResult','SteamAPI_RegisterCallResult','SteamAPI_RunCallbacks','SteamAPI_RegisterCallback','SteamAPI_UnregisterCallback','SteamUtils','SteamFriends','SteamRemoteStorage','SteamAPI_Shutdown','SteamUser','SteamUserStats','SteamApps'}
def scan(path):
    b=path.read_bytes(); digest=hashlib.sha256(b).hexdigest()
    if digest!=SHA: raise ValueError('unexpected executable SHA256')
    u16=lambda i:struct.unpack_from('<H',b,i)[0]
    u32=lambda i:struct.unpack_from('<I',b,i)[0]
    pe=u32(0x3c); assert b[pe:pe+4]==b'PE\0\0' and u16(pe+4)==0x14c
    opt=pe+24; assert u16(opt)==0x10b
    base=u32(opt+28); n=u16(pe+6); sh=opt+u16(pe+20)
    sections=[]
    for i in range(n):
        p=sh+40*i; vs,va,sz,off=struct.unpack_from('<4I',b,p+8)
        assert off+sz<=len(b)
        sections.append((va,vs,sz,off,u32(p+36)))
    def off(rva):
        for va,vs,sz,o,flags in sections:
            if va<=rva<va+sz:return o+rva-va
        raise ValueError(f'RVA not backed: {rva:x}')
    def cstr(rva):
        p=off(rva); end=b.index(b'\0',p,min(len(b),p+1024));return b[p:end].decode('ascii')
    p=off(u32(opt+104)); imports=[]
    while True:
        ilt,ts,fw,name,iat=struct.unpack_from('<5I',b,p);p+=20
        if not any((ilt,ts,fw,name,iat)):break
        dll=cstr(name)
        if dll.lower()!='steam_api.dll':continue
        q=off(ilt or iat);i=0
        while (v:=u32(q+4*i)):
            if not v&0x80000000:imports.append((cstr(v+2),base+iat+4*i))
            i+=1
    rows=[]
    for name,iat in imports:
        ptr=struct.pack('<I',iat); direct=[];thunks=[];loads=[]
        for va,vs,sz,o,flags in sections:
            if not flags&0x20000000:continue
            raw=b[o:o+sz]
            for pat,kind in ((b'\xff\x15'+ptr,direct),(b'\xff\x25'+ptr,thunks),(b'\xa1'+ptr,loads)):
                kind.extend(base+va+m.start() for m in re.finditer(re.escape(pat),raw))
            loads.extend(base+va+m.start() for m in re.finditer(rb'\x8b[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]'+re.escape(ptr),raw))
        rows.append(dict(name=name,registered=name in REGISTERED,direct=len(direct),thunks=len(thunks),pointer_loads=len(loads),total_reference_patterns=len(direct)+len(thunks)+len(loads)))
    assert len(rows)==18 and sum(x['registered'] for x in rows)==14
    # Original x86 optional-content loop, observed native return address 0x7dd47d.
    assert dict(imports)['SteamApps']==0x112b818
    expected=bytes.fromhex('ff1518b812018b4cb5cc8b108b521c518bc8ffd284c07406c707010000004683c70483fe0d7cd9')
    p=off(0x7dd477-base)
    assert b[p:p+len(expected)]==expected
    optional_content=dict(accessor='SteamApps',call_va='0x007dd477',return_va='0x007dd47d',
                          vtable_slot=7,stack_words=1,loop_iterations=13,
                          semantics='BIsDlcInstalled; absence means unavailable; no ownership inferred')
    return dict(sha256=digest,imports=rows,optional_content=optional_content,scope='raw executable-section opcode patterns; not execution order or reachability; no authorization state inferred')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('exe',type=Path);a.add_argument('--out',type=Path,required=True);v=a.parse_args()
    result=scan(v.exe);v.out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
